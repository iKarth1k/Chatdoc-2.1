"""Single composition root wiring configuration, repositories, adapters, and services."""

from __future__ import annotations

from backend.app.adapters.embedder import SentenceTransformerEmbedder
from backend.app.adapters.llm_generator import TransformersLLMGenerator
from backend.app.adapters.parsers.dispatcher import MultiFormatParser
from backend.app.core.config import Settings
from backend.app.domain.prompt_security import PromptSecurityScanner, SecurityPolicy
from backend.app.repositories.file_store import LocalFileStore
from backend.app.repositories.qdrant_store import QdrantVectorStore
from backend.app.repositories.sqlite_store import SqliteMetadataStore
from backend.app.services.chat_service import ChatService
from backend.app.services.conflict_service import ConflictService
from backend.app.services.document_service import DocumentService
from backend.app.services.ingestion_service import IngestionService


class AppContainer:
    """Holds singleton infrastructure adapters and wired use-case services."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        settings.ensure_directories()

        self.metadata_store = SqliteMetadataStore(settings.metadata_db_path)
        self.vector_store = QdrantVectorStore(
            url=settings.qdrant_url,
            collection_name=settings.qdrant_collection,
            api_key=settings.qdrant_api_key,
        )
        self.file_store = LocalFileStore(settings.uploads_dir)
        self.parser = MultiFormatParser()

        # Lazy singletons: models do NOT consume RAM/VRAM until first use.
        self.embedder = SentenceTransformerEmbedder(
            model_name=settings.embedding_model_name,
            device=settings.embedding_device,
            batch_size=settings.embedding_batch_size,
        )
        self.llm_generator = TransformersLLMGenerator(
            model_name=settings.llm_model_name,
            device_mode=settings.llm_device_mode,
            max_new_tokens=settings.llm_max_new_tokens,
            max_input_tokens=settings.llm_max_input_tokens,
            temperature=settings.llm_temperature,
        )

        self.security_policy = SecurityPolicy(
            enabled=settings.security_enabled,
            user_block_threshold=settings.security_user_block_threshold,
            user_flag_threshold=settings.security_user_flag_threshold,
            doc_high_threshold=settings.security_doc_high_threshold,
            doc_flag_threshold=settings.security_doc_flag_threshold,
            obfuscation_check_enabled=settings.security_obfuscation_check_enabled,
            output_validation_enabled=settings.security_output_validation_enabled,
            max_scan_chars=settings.security_max_scan_chars,
            max_cache_entries=settings.security_cache_max_entries,
            user_refusal_message=settings.security_refusal_message,
            output_leak_refusal_message=settings.security_output_leak_refusal_message,
        )
        self.security_scanner = PromptSecurityScanner(self.security_policy)

        self.conflict_service = ConflictService(metadata_store=self.metadata_store)
        self.ingestion_service = IngestionService(
            parser=self.parser,
            embedder=self.embedder,
            vector_store=self.vector_store,
            metadata_store=self.metadata_store,
            conflict_service=self.conflict_service,
            chunk_max_chars=settings.chunk_max_chars,
            chunk_overlap_chars=settings.chunk_overlap_chars,
            security_scanner=self.security_scanner,
        )
        self.document_service = DocumentService(
            metadata_store=self.metadata_store,
            vector_store=self.vector_store,
            file_store=self.file_store,
            ingestion_service=self.ingestion_service,
            max_upload_size_bytes=settings.max_upload_size_bytes,
        )
        self.chat_service = ChatService(
            embedder=self.embedder,
            vector_store=self.vector_store,
            metadata_store=self.metadata_store,
            llm_generator=self.llm_generator,
            conflict_service=self.conflict_service,
            top_k=settings.retrieval_top_k,
            min_score=settings.retrieval_min_score,
            min_lexical_overlap=settings.retrieval_min_lexical_overlap,
            min_keyword_matches=settings.retrieval_min_keyword_matches,
            refusal_message=settings.refusal_message,
            security_scanner=self.security_scanner,
        )

    def close(self) -> None:
        self.vector_store.close()
        self.metadata_store.close()
