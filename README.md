# ChatDoc 2.1 — Local AI-Powered RAG Knowledge Assistant

**ChatDoc 2.1** is a locally hosted, clean-architecture RAG Knowledge Assistant built for the **BrandStory Digital** technical take-home assessment. It lets users upload company documents (`.pdf`, `.docx`, `.md`, `.txt`), ask natural-language questions, receive concise answers grounded strictly in retrieved passages with collapsible source citations, refuse cleanly when evidence is missing, replace documents without leaving stale vectors, and **deterministically detect conflicting pricing across document versions**.

> **Scope note:** Only **ChatDoc 2.1** (RAG Knowledge Assistant) is included in this repository.

---

## Key Features

- **100% Local Inference (Zero Paid APIs / No Ollama / No Streamlit):**
  - Local LLM: `Qwen/Qwen2.5-1.5B-Instruct` via Hugging Face Transformers (`bitsandbytes` 4-bit NF4 with `float16` compute on CUDA, automatic CPU fallback).
  - Local Embeddings: `sentence-transformers/all-MiniLM-L6-v2` (384-dim, CPU default, offline-first cache load).
  - Vector Store: **Qdrant in Docker** (`docker compose -f backend/docker-compose.yml up -d qdrant`, persistent volume `./data/qdrant_docker`, visual Web Dashboard at `http://localhost:6333/dashboard`).
  - Metadata & History Store: Embedded **SQLite** (`data/metadata/chatdoc.db`, WAL mode, zero external DB setup).
- **Structure-Aware Document Ingestion:** Preserves PDF page numbers, heading hierarchies (character-weighted font-mode detection), PDF/DOCX tables, and Markdown/TXT sections. Uses LangChain `RecursiveCharacterTextSplitter` only when a section exceeds `CHUNK_MAX_CHARS`.
- **Fail-Closed Grounded Refusal:** Multi-signal evidence gate (cosine similarity + topic-specific lexical overlap + minimum keyword matches) refuses uncovered queries *before* calling the LLM.
- **Safe Document Replacement & Re-Indexing:** Preserves immutable original files per version (`data/uploads/<doc_id>/<version_id>_<filename>`), upserts new version vectors **before** removing obsolete vectors, and retains historical pricing records in SQLite.
- **Deterministic Pricing Conflict Detection:** Extracts structured `PricingFact` records via regex/table rules (never LLM guessing) and resolves authority strictly by metadata precedence:
  1. Explicit `is_authoritative` flag disagreement.
  2. Explicit ISO `effective_date` (later date wins).
  3. Parsed semantic `version_label` (e.g. `2.0 > 1.0`) when dates match or are absent.
  4. Otherwise flags **`needs_review`** for human review — **never** assumes latest upload time is authoritative.
- **Defense-in-Depth Security:**
  - **Prompt Injection & Output Security** (`backend/app/domain/prompt_security.py`): Scans user prompts and retrieved chunks (with separate sanitized LLM context), blocks prompt overrides, redacts leaked secrets/system prompts in outputs, and logs structured security events (`backend/app/core/security_logging.py`).
  - **API Rate Limiting** (`backend/app/core/rate_limit.py`): Pure ASGI process-local rolling-window limiter returning HTTP `429` with `Retry-After` and `X-RateLimit-*` headers (separate quotas for `general`, `chat`, and `upload`; trusted-proxy IP resolution).
  - **HTTP Request-Size Limits** (`backend/app/core/request_size_limit.py`): Pure ASGI middleware enforcing `Content-Length` validation (incl. malformed/negative/conflicting/oversized-digit headers) and zero-buffering streaming byte counting, returning HTTP `413`/`400` before parsing multipart/JSON bodies.
- **Modern Next.js 16 Interface:** Dashboard (with live refresh feedback & Qdrant console link), Chat Assistant (with collapsible **Sources** dropdown accordion, refusal cards, inline conflict alerts, and slide-over Retrieved Context Drawer), Document Management (upload, replace, re-index, version history, delete), Conflict Monitor, and Context Inspector (`/retrieval`).

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Node.js 20+ (tested on `v24.11.1`), Next.js `16.5.3` (App Router, Turbopack), React `19`, TypeScript `5`, Tailwind CSS `4`, Lucide React |
| **Backend** | Python `3.12`, FastAPI `0.168+`, Uvicorn `0.58+`, Pydantic v2, `pydantic-settings` |
| **Local AI / RAG** | PyTorch (`cu126` or CPU), Hugging Face `transformers` `5.x`, `accelerate`, `bitsandbytes`, `sentence-transformers` `6.x`, `langchain-core`, `langchain-text-splitters` |
| **Storage** | Qdrant (Docker, `qdrant-client` `1.x`), SQLite (`sqlite3`, WAL mode), local filesystem |
| **Parsing & PDFs** | PyMuPDF (`pymupdf`), `python-docx`, ReportLab |
| **Testing** | `pytest`, `pytest-asyncio`, `httpx` |

---

## System Architecture

```mermaid
flowchart TD
    subgraph FE["Frontend — Next.js 16 (localhost:3000)"]
        Pages["app/ (Dashboard, Chat, Documents, Conflicts, Retrieval)"]
        Hooks["hooks/ (useSystemHealth, useChatSession)"]
        Api["services/ (apiClient.ts, chatdocApi.ts)"]
        Comp["components/ (AppShell, SourcesAccordion, RetrievedContextDrawer, UploadModal)"]
        Pages --> Hooks --> Api
        Pages --> Comp
    end

    Api -- "REST / JSON" --> CORS

    subgraph MW["Pure ASGI Middleware Pipeline"]
        CORS["CORSMiddleware (Outermost)"]
        RL["RateLimitMiddleware (429)"]
        Size["RequestSizeLimitMiddleware (413 / 400)"]
        CORS --> RL --> Size
    end

    Size --> API

    subgraph BE["Backend — FastAPI Clean Layers"]
        API["api/ + schemas/ (HTTP Routers & Pydantic DTOs)"]
        Svc["services/ (Document, Ingestion, Conflict, Chat)"]
        Dom["domain/ (Pure Models, Ports, Rules & Prompt Security)"]
        Infra["repositories/ + adapters/ (Qdrant, SQLite, Files, Parsers, HF ML)"]
        Root["core/ (Config, Container, Exceptions, Logging)"]
    end

    API --> Svc --> Dom
    Infra -. "implements Protocols" .-> Dom
    Root --> API & Svc & Infra
```

- **Frontend responsibilities:** Presentation, session chat history, document upload/replace forms, conflict diff rendering, collapsible **Sources** dropdown, retrieved-context drawer, friendly `413`/`429` handling, and client-side usability checks (never replacing backend enforcement).
- **Backend responsibilities:** Validation (magic bytes, sizes, schemas), structure-aware parsing & chunking, local embeddings & LLM inference, Docker Qdrant & SQLite persistence, deterministic conflict detection, prompt security, rate limiting, request-size enforcement, and uniform error envelopes.

---

## RAG Workflow

1. **Ingestion:** Validate upload (extension, magic bytes, `<= 20 MB` file, `<= 25 MB` HTTP body) → SHA-256 duplicate check → save immutable original → parse headings/tables/pages → build section-aware chunks → embed locally (`all-MiniLM-L6-v2`) → upsert **new** chunks into Docker Qdrant → delete **old** chunks on replace → extract deterministic `PricingFact`s → detect cross-version conflicts → persist metadata in SQLite.
2. **Question Answering:** Security-scan user prompt → embed query → retrieve top-`k` active chunks from Docker Qdrant → run multi-signal evidence gate → persist `RetrievalSnapshot` in SQLite → refuse immediately if unsupported (LLM skipped) → security-scan retrieved chunks into separate prompt copies → attach item-specific conflicts → build grounded prompt with trust boundaries → generate concise response (`Qwen2.5-1.5B-Instruct`, thread-locked) → validate/redact LLM output → return answer + verifiable citations.

---

## Project Structure

```text
ChatDoc-2.1/
├── backend/
│   ├── __init__.py
│   ├── .env.example               # Backend environment template (copy to backend/.env)
│   ├── .gitignore
│   ├── docker-compose.yml         # Docker Qdrant service (ports 6333 / 6334)
│   ├── requirements.txt           # Python backend dependencies
│   └── app/
│       ├── main.py                # FastAPI factory, middleware ordering, exception handlers
│       ├── api/                   # health, documents, chat, conflicts, retrieval, router
│       ├── core/                  # config, container, exceptions, logging, security_logging,
│       │                          #   rate_limit, request_size_limit
│       ├── schemas/               # Pydantic request/response DTOs
│       ├── domain/                # models, ports, chunking, evidence_gate, pricing_extractor,
│       │                          #   conflict_resolver, prompt_builder, prompt_security
│       ├── services/              # document, ingestion, conflict, chat services
│       ├── repositories/          # qdrant_store, sqlite_store, file_store
│       ├── adapters/              # embedder, llm_generator, parsers/ (pdf, docx, text)
│       └── utils/                 # hashing, text, validation
├── frontend/
│   ├── app/                       # /, /chat, /documents, /conflicts, /retrieval
│   ├── components/                # AppShell, SourcesAccordion, RetrievedContextDrawer,
│   │                              #   DocumentUploadModal, StatusBadge
│   ├── hooks/                     # useSystemHealth, useChatSession
│   ├── services/                  # apiClient, chatdocApi
│   ├── types/                     # TypeScript DTOs mirroring backend schemas
│   ├── .env.local.example
│   ├── .gitignore
│   ├── package.json
│   └── next.config.ts
├── documents/                     # Sample PDF/DOCX/MD/TXT docs (incl. Pricing V2 for Demo 3)
├── tests/                         # 86 automated tests (domain, demos, security, rate & size limits)
├── pyproject.toml                 # pytest configuration
└── .gitignore                     # Ignores .env, .venv/, data/, node_modules/, .next/, etc.
```

> `data/` (`qdrant_docker/`, `metadata/`, `uploads/`) is gitignored and auto-created at runtime by Docker Compose and FastAPI.

---

## Prerequisites

- **Python** `3.12` (with `venv` and `pip`)
- **Node.js** `20+` and **npm** `10+`
- **Docker Desktop** (for Qdrant vector database)
- **Hardware:** Runs locally on CPU fallback or NVIDIA GPU (benchmarked on Windows 11 · Ryzen 5 4600H · 8 GB RAM · GTX 1650 Ti 4 GB VRAM)

---

## Installation & Setup (Run From Project Root)

> All Python commands below assume your terminal is at the **project root** (where `backend/`, `tests/`, and `pyproject.toml` live).

### 1. Create Virtual Environment & Install Backend Dependencies

Windows PowerShell:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install PyTorch first (CUDA 12.6 build for NVIDIA GPUs):
pip install torch --index-url https://download.pytorch.org/whl/cu126
# CPU-only alternative:
# pip install torch --index-url https://download.pytorch.org/whl/cpu

# Install remaining backend dependencies:
pip install -r backend/requirements.txt
```

macOS / Linux:
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu  # or CUDA wheel
pip install -r backend/requirements.txt
```

### 2. Configure Environment Variables

Copy `backend/.env.example` to `backend/.env` (never commit `backend/.env`). For frontend overrides, copy `frontend/.env.local.example` to `frontend/.env.local`.

```powershell
Copy-Item backend/.env.example backend/.env
# Optional (frontend overrides):
# Copy-Item frontend/.env.local.example frontend/.env.local
```

Key environment variables (all have safe local defaults in `backend/app/core/config.py`):

| Variable | Default | Required? | Purpose |
| :--- | :--- | :--- | :--- |
| `QDRANT_URL` | `http://localhost:6333` | Required for Docker Qdrant | Qdrant server endpoint |
| `QDRANT_API_KEY` | *(empty)* | Optional | Only for secured/cloud Qdrant |
| `QDRANT_COLLECTION` | `chatdoc_chunks` | Optional | Collection name |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Optional | Allowed frontend origins |
| `MAX_UPLOAD_SIZE_MB` | `20` | Optional | Max extracted uploaded file size |
| `EMBEDDING_MODEL_NAME` / `EMBEDDING_DEVICE` | `sentence-transformers/all-MiniLM-L6-v2` / `cpu` | Optional | Local embedding model |
| `LLM_MODEL_NAME` / `LLM_DEVICE_MODE` | `Qwen/Qwen2.5-1.5B-Instruct` / `4bit` | Optional | Local LLM (`auto \| 4bit \| fp16 \| cpu`) |
| `RETRIEVAL_TOP_K` / `MIN_SCORE` / `MIN_LEXICAL_OVERLAP` / `MIN_KEYWORD_MATCHES` | `5` / `0.45` / `0.35` / `2` | Optional | Retrieval & refusal gate thresholds |
| `RATE_LIMIT_ENABLED` / `GENERAL` / `UPLOAD` / `CHAT` / `WINDOW_SECONDS` | `true` / `60` / `10` / `20` / `60` | Optional | Rolling-window API rate limits |
| `RATE_LIMIT_TRUSTED_PROXIES` | *(empty)* | Optional | Comma-separated proxy IPs/CIDRs |
| `REQUEST_SIZE_LIMIT_ENABLED` / `UPLOAD_MB` / `CHAT_MB` / `GENERAL_MB` / `OTHER_MB` | `true` / `25` / `1` / `2` / `2` | Optional | Early ASGI HTTP body-size limits |
| `SECURITY_ENABLED` / thresholds / `OBFUSCATION_CHECK_ENABLED` / `OUTPUT_VALIDATION_ENABLED` | `true` / `0.65` / `0.35` / `true` / `true` | Optional | Prompt injection & output guard |
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8000` | Optional (`frontend/.env.local`) | Backend API base URL |
| `NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB` | `20` | Optional (`frontend/.env.local`) | Client-side upload hint (matches backend) |

For CPU-only machines, set `LLM_DEVICE_MODE=cpu` in `.env`. Never place server-side secrets in `NEXT_PUBLIC_*` variables.

### 3. Start Docker Qdrant & Upload Sample Documents

Start **Docker Desktop**, then run:

```powershell
docker compose -f backend/docker-compose.yml up -d qdrant
```

Once the backend and frontend are running, upload documents (including the sample files in `documents/`) directly from **Documents** (`http://localhost:3000/documents`) or via `POST /api/documents/upload`. `documents/pricing/brandstory_pricing_v2.pdf` demonstrates **Demo 3** (conflicting pricing detection) when uploaded after `brandstory_pricing_v1.pdf`.

---

## Running the Application (Startup Order)

1. **Docker Qdrant:** `docker compose -f backend/docker-compose.yml up -d qdrant` → `http://localhost:6333/dashboard`
2. **Backend API (Terminal 1, from project root):**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
   ```
   - Backend URL: `http://127.0.0.1:8000`
   - Health check: `http://127.0.0.1:8000/api/health`
   - Swagger API Docs: `http://127.0.0.1:8000/docs`
3. **Frontend UI (Terminal 2):**
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
   - Frontend URL: `http://localhost:3000`

*(First supported chat takes ~15–30s while Hugging Face models lazy-load; subsequent responses are much faster.)*

---

## Using the Application

- **Upload & Process a Document:** Go to **Documents** (`/documents`) → **Upload Document** → select a `.pdf`, `.docx`, `.md`, or `.txt` file (`<= 20 MB`). Header metadata (`Document ID`, `Version`, `Effective Date`, `Authoritative`) is auto-detected if present or can be supplied manually. Use **Replace** for safe version updates (removes obsolete vectors while keeping historical pricing facts).
- **Ask Questions:** Go to **Chat** (`/chat`), enter a question, and send. Supported answers return grounded prose with inline conflict warnings (when applicable) and grounded refusals when evidence is missing.
- **Inspect Source Citations:** Click the collapsible **`Sources (N)`** dropdown beneath any answer to expand document names, section titles, real page numbers (PDFs only — never fabricated for DOCX/MD/TXT), version labels, similarity scores, and excerpts. Click any source row to open the full **Retrieved Context Drawer** (or open `/retrieval?id=<request_id>`).
- **Review Pricing Conflicts:** Upload `documents/pricing/brandstory_pricing_v2.pdf` (category: `pricing`) on `/documents`, then inspect side-by-side diffs and metadata resolution reasons on **Conflicts** (`/conflicts`).

---

## REST API Endpoints

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | System health, doc/chunk/conflict counts, Qdrant status + dashboard link, lazy ML states, recent activity |
| `POST` | `/api/documents/upload` | Validate, preserve original, chunk, embed, index, extract pricing & check conflicts (`201`) |
| `POST` | `/api/documents/{document_id}/replace` | Safe versioned replacement (upsert new → delete stale vectors → retain history) |
| `POST` | `/api/documents/{document_id}/reindex` | Re-parse & re-index preserved source file |
| `GET` | `/api/documents` | List documents and indexing status |
| `GET` | `/api/documents/{document_id}` | Full document detail, version history & extracted pricing facts |
| `DELETE` | `/api/documents/{document_id}` | Remove vectors, preserved files, DB rows & related conflicts |
| `POST` | `/api/chat` | Security scan → retrieve → evidence gate → conflict attach → grounded LLM answer |
| `GET` | `/api/conflicts` | List all detected pricing conflicts with resolution summary |
| `GET` | `/api/conflicts/{conflict_id}` | Fetch detailed conflict record |
| `GET` | `/api/retrieval/{request_id}` | Inspect persisted retrieval snapshot & evidence-gate metrics |

All errors share one JSON envelope: `{ "error": { "code", "message", "details", "request_id" } }`.

---

## Automated Tests & Checks

Latest verified status: **`86/86` pytest tests passing**, `compileall` clean, `tsc --noEmit` clean, and Next.js `16.5.3` Turbopack production build passing.

```powershell
# Backend test suite (from project root)
.\.venv\Scripts\python.exe -m pytest -v

# Backend syntax check
.\.venv\Scripts\python.exe -m compileall -q backend

# Frontend TypeScript check & production build
cd frontend
npm run typecheck
npm run build
```

---

## Troubleshooting

| Issue | Cause & Fix |
| :--- | :--- |
| `Cannot reach Docker Qdrant at http://localhost:6333` | Start Docker Desktop and run `docker compose -f backend/docker-compose.yml up -d qdrant`. |
| `.\.venv\Scripts\Activate.ps1 : not recognized` inside `backend\` | `.venv` lives at the **project root**; run `cd ..` first and start Uvicorn from the root. |
| `ENOENT ... frontend\frontend\package.json` | Don't pass `--prefix frontend` when already inside `frontend\`; just run `npm run dev`. |
| `Qdrant client version 1.21.0 is incompatible with server version 1.16.3` | Non-blocking warning with older cached image; run `docker compose -f backend/docker-compose.yml pull qdrant; docker compose -f backend/docker-compose.yml up -d qdrant` to align. |
| `ModuleNotFoundError: No module named 'triton'` | Already handled in `llm_generator.py` via `use_kernels=False` for Windows compatibility. |
| HTTP `413` on upload | File exceeds `MAX_UPLOAD_SIZE_MB` (`20 MB`) or total multipart body exceeds `REQUEST_SIZE_LIMIT_UPLOAD_MB` (`25 MB`). |
| HTTP `429` on chat/upload | Rolling-window rate limit hit; wait `Retry-After` seconds or adjust `RATE_LIMIT_*` in `.env`. |
| Slow first answer | Models load lazily on first supported chat (~13s GPU LLM load); subsequent answers reuse cached weights. |

---

## Known Limitations & Production Notes

- Single-node Docker Qdrant without API-key auth/TLS (enable auth, TLS, and backups in production).
- Process-local in-memory rate limiter (move counters to shared Redis for multi-worker/distributed deployments).
- App-level request-size guard should be paired with reverse-proxy edge limits (`client_max_body_size 25m`) and timeouts.
- Digital text PDFs only (add PaddleOCR/Tesseract worker queue for scanned PDFs).
- `Qwen2.5-1.5B-Instruct` fits easily in 4 GB VRAM (`1.1 GB` allocated, `2.1 GB` free headroom) for concise factual synthesis; swap in a stronger model via `LLM_MODEL_NAME` when more hardware is available.
- No user authentication, RBAC, or multi-tenancy (outside current assessment scope).
- When packaging source code for email submission, **exclude** `backend/.env`, `frontend/.env*.local`, `.venv/`, `frontend/node_modules/`, `frontend/.next/`, `data/`, `__pycache__/`, `.pytest_cache/`, `frontend/tsconfig.tsbuildinfo`, and `.git/`.
