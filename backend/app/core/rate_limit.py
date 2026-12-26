"""Process-local rolling-window API rate limiting for ChatDoc 2.1.

Storage model:
    Counters are stored in memory inside an LRU-bounded OrderedDict protected by
    a threading.Lock. This fits ChatDoc 2.1's current single-instance local
    deployment (see ``backend/app/main.py``). Counters are **process-local** and
    reset when the server restarts.

Future distributed deployments:
    When running multiple API workers or replicas, replace the in-memory store
    with a shared Redis-backed rolling window (e.g. a sorted set per
    ``(client_id, category)`` updated atomically via a Lua script performing
    ``ZREMRANGEBYSCORE``, ``ZCARD``, ``ZADD``, and ``EXPIRE``).
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import math
import re
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.core.exceptions import RateLimitExceededError
from backend.app.core.logging import request_id_var

logger = logging.getLogger(__name__)

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

_REPLACE_ROUTE_RE = re.compile(r"^/api/documents/[^/]+/replace$")
_MAX_FORWARDED_HEADER_LEN = 1024
_MAX_FORWARDED_HOPS = 32


@dataclass(frozen=True)
class RateLimitPolicy:
    """Rate-limit quota for a single endpoint category."""

    category: str
    limit: int
    window_seconds: int


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of checking a single incoming request against its policy."""

    allowed: bool
    category: str
    limit: int
    remaining: int
    reset_epoch: int
    retry_after: int | None = None

    def to_headers(self) -> dict[str, str]:
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(self.remaining),
            "X-RateLimit-Reset": str(self.reset_epoch),
        }
        if not self.allowed and self.retry_after is not None:
            headers["Retry-After"] = str(self.retry_after)
        return headers


def _parse_ip(raw: str | None) -> IPAddress | None:
    """Parse and normalize a single IP literal, unwrapping IPv4-mapped IPv6."""
    if not raw:
        return None
    candidate = raw.strip()
    if not candidate:
        return None
    # Reject bracketed hosts with ports or unexpected delimiters cleanly.
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def parse_trusted_proxies(raw: str) -> tuple[IPNetwork, ...]:
    """Parse a comma-separated list of trusted proxy IPs or CIDR ranges.

    Invalid entries are ignored with a warning rather than failing open or
    crashing startup.
    """
    networks: list[IPNetwork] = []
    for entry in raw.split(","):
        item = entry.strip()
        if not item:
            continue
        try:
            net = ipaddress.ip_network(item, strict=False)
        except ValueError:
            logger.warning("Ignoring invalid RATE_LIMIT_TRUSTED_PROXIES entry.")
            continue
        networks.append(net)
    return tuple(networks)


def _is_trusted_proxy(ip: IPAddress, trusted_proxies: tuple[IPNetwork, ...]) -> bool:
    for net in trusted_proxies:
        if ip.version == net.version and ip in net:
            return True
        # Handle IPv4-mapped IPv6 proxy networks if explicitly configured.
        if (
            isinstance(ip, ipaddress.IPv4Address)
            and isinstance(net, ipaddress.IPv6Network)
            and net.network_address.ipv4_mapped is not None
        ):
            mapped_ip = ipaddress.IPv6Address(f"::ffff:{ip}")
            if mapped_ip in net:
                return True
    return False


def resolve_client_ip(
    peer_host: str | None,
    x_forwarded_for: str | None,
    x_real_ip: str | None,
    trusted_proxies: tuple[IPNetwork, ...],
) -> str:
    """Resolve the client identifier safely using trusted-proxy hop walking.

    - Forwarded headers are ignored completely unless the immediate peer IP is
      inside ``trusted_proxies``.
    - ``X-Forwarded-For`` is walked right-to-left, skipping trusted proxy hops,
      and stops immediately on malformed entries so spoofed leftmost values
      cannot bypass rate limiting.
    - Returns ``"unknown"`` when the peer IP cannot be determined.
    """
    peer_ip = _parse_ip(peer_host)
    if peer_ip is None:
        return "unknown"

    if not trusted_proxies or not _is_trusted_proxy(peer_ip, trusted_proxies):
        return str(peer_ip)

    if x_forwarded_for is not None:
        if len(x_forwarded_for) > _MAX_FORWARDED_HEADER_LEN:
            logger.warning("Ignoring oversized X-Forwarded-For header from trusted proxy.")
            return str(peer_ip)
        parts = [part.strip() for part in x_forwarded_for.split(",") if part.strip()]
        if not parts:
            return str(peer_ip)
        if len(parts) > _MAX_FORWARDED_HOPS:
            parts = parts[-_MAX_FORWARDED_HOPS:]

        last_valid: IPAddress | None = None
        for hop in reversed(parts):
            hop_ip = _parse_ip(hop)
            if hop_ip is None:
                # Malformed hop breaks the trust chain; never walk further left.
                return str(last_valid or peer_ip)
            if not _is_trusted_proxy(hop_ip, trusted_proxies):
                return str(hop_ip)
            last_valid = hop_ip
        return str(last_valid or peer_ip)

    real_ip = _parse_ip(x_real_ip)
    if real_ip is not None:
        return str(real_ip)

    return str(peer_ip)


def _client_log_tag(client_id: str) -> str:
    """Return a short non-reversible hash prefix for privacy-safe log correlation."""
    return hashlib.sha256(client_id.encode("utf-8")).hexdigest()[:12]


def classify_request(method: str, path: str) -> str | None:
    """Map an HTTP request to a rate-limit category, or ``None`` if exempt."""
    upper_method = method.upper()
    if upper_method == "OPTIONS":
        return None

    normalized = path.rstrip("/") or "/"
    if normalized != "/api" and not normalized.startswith("/api/"):
        return None

    # Exact match only: /api/health/foo or /api/healthcheck remain rate-limited.
    if normalized == "/api/health" and upper_method in ("GET", "HEAD"):
        return None

    if upper_method == "POST":
        if normalized == "/api/chat" or normalized.startswith("/api/chat/"):
            return "chat"
        if normalized == "/api/documents/upload" or _REPLACE_ROUTE_RE.match(normalized):
            return "upload"

    return "general"


class RollingWindowRateLimiter:
    """Thread-safe, in-memory rolling-window rate limiter with bounded storage."""

    def __init__(
        self,
        policies: dict[str, RateLimitPolicy],
        *,
        max_buckets: int = 10_000,
        cleanup_interval_seconds: float | None = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        wall_time_fn: Callable[[], float] = time.time,
    ) -> None:
        if "general" not in policies:
            raise ValueError("Rate limiter policies must include a 'general' policy.")
        self._policies = dict(policies)
        self._max_buckets = max(1, max_buckets)
        max_window = max(p.window_seconds for p in policies.values())
        self._cleanup_interval = (
            float(cleanup_interval_seconds)
            if cleanup_interval_seconds is not None
            else float(max(max_window, 60))
        )
        self._monotonic = monotonic_fn
        self._wall_time = wall_time_fn
        self._lock = threading.Lock()
        self._buckets: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._last_cleanup = self._monotonic()

    @property
    def active_bucket_count(self) -> int:
        with self._lock:
            return len(self._buckets)

    def policy_for(self, category: str) -> RateLimitPolicy:
        return self._policies.get(category, self._policies["general"])

    def _cleanup_expired_locked(self, now_mono: float) -> None:
        expired_keys: list[tuple[str, str]] = []
        for key, timestamps in self._buckets.items():
            policy = self.policy_for(key[1])
            cutoff = now_mono - policy.window_seconds
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if not timestamps:
                expired_keys.append(key)
        for key in expired_keys:
            del self._buckets[key]
        self._last_cleanup = now_mono

    def check(self, client_id: str, category: str) -> RateLimitDecision:
        """Atomically evaluate and record a request in the rolling window."""
        policy = self.policy_for(category)
        key = (client_id, policy.category)
        window = float(policy.window_seconds)

        with self._lock:
            now_mono = self._monotonic()
            now_wall = self._wall_time()

            if (
                now_mono - self._last_cleanup >= self._cleanup_interval
                or len(self._buckets) >= self._max_buckets
            ):
                self._cleanup_expired_locked(now_mono)

            timestamps = self._buckets.get(key)
            if timestamps is not None:
                cutoff = now_mono - window
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()
                if not timestamps:
                    del self._buckets[key]
                    timestamps = None

            if timestamps is not None and len(timestamps) >= policy.limit:
                self._buckets.move_to_end(key)
                retry_after = max(1, int(math.ceil(window - (now_mono - timestamps[0]))))
                reset_epoch = int(math.ceil(now_wall + retry_after))
                return RateLimitDecision(
                    allowed=False,
                    category=policy.category,
                    limit=policy.limit,
                    remaining=0,
                    reset_epoch=reset_epoch,
                    retry_after=retry_after,
                )

            if timestamps is None:
                while len(self._buckets) >= self._max_buckets:
                    self._buckets.popitem(last=False)
                timestamps = deque()
                self._buckets[key] = timestamps
            else:
                self._buckets.move_to_end(key)

            timestamps.append(now_mono)
            remaining = max(0, policy.limit - len(timestamps))
            reset_in = max(0.0, window - (now_mono - timestamps[0]))
            reset_epoch = int(math.ceil(now_wall + reset_in))
            return RateLimitDecision(
                allowed=True,
                category=policy.category,
                limit=policy.limit,
                remaining=remaining,
                reset_epoch=reset_epoch,
                retry_after=None,
            )


class RateLimitMiddleware:
    """Pure ASGI middleware enforcing per-client rolling-window API rate limits."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limiter: RollingWindowRateLimiter,
        enabled: bool = True,
        trusted_proxies: tuple[IPNetwork, ...] = (),
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.enabled = enabled
        self.trusted_proxies = trusted_proxies

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method: str = scope.get("method", "")
        path: str = scope.get("path", "")
        category = classify_request(method, path)
        if category is None:
            await self.app(scope, receive, send)
            return

        peer_info = scope.get("client")
        peer_host = peer_info[0] if isinstance(peer_info, (tuple, list)) and peer_info else None

        forwarded_values: list[str] = []
        real_ip: str | None = None
        for raw_name, raw_value in scope.get("headers", ()):
            name = raw_name.lower()
            if name == b"x-forwarded-for":
                forwarded_values.append(raw_value.decode("latin-1"))
            elif name == b"x-real-ip" and real_ip is None:
                real_ip = raw_value.decode("latin-1")

        x_forwarded_for = ", ".join(forwarded_values) if forwarded_values else None
        client_id = resolve_client_ip(peer_host, x_forwarded_for, real_ip, self.trusted_proxies)

        decision = self.limiter.check(client_id, category)
        rl_headers = decision.to_headers()

        if not decision.allowed:
            retry_after = decision.retry_after or 1
            logger.warning(
                "Rate limit exceeded: category=%s limit=%d retry_after=%ds method=%s path=%s client_hash=%s",
                decision.category,
                decision.limit,
                retry_after,
                method,
                path,
                _client_log_tag(client_id),
            )
            unit = "second" if retry_after == 1 else "seconds"
            exc = RateLimitExceededError(
                f"Too many requests. Please wait {retry_after} {unit} before trying again.",
                details={
                    "category": decision.category,
                    "limit": decision.limit,
                    "retry_after_seconds": retry_after,
                },
            )
            response = JSONResponse(
                status_code=exc.status_code,
                headers=rl_headers,
                content={
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "details": exc.details,
                        "request_id": request_id_var.get(),
                    }
                },
            )
            await response(scope, receive, send)
            return

        encoded_headers = [
            (name.lower().encode("latin-1"), value.encode("latin-1"))
            for name, value in rl_headers.items()
        ]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", ()))
                headers.extend(encoded_headers)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def build_rate_limit_policies(
    *,
    general: int,
    upload: int,
    chat: int,
    window_seconds: int,
) -> dict[str, RateLimitPolicy]:
    """Construct the default policy mapping for ChatDoc 2.1 endpoint categories."""
    return {
        "general": RateLimitPolicy(category="general", limit=general, window_seconds=window_seconds),
        "upload": RateLimitPolicy(category="upload", limit=upload, window_seconds=window_seconds),
        "chat": RateLimitPolicy(category="chat", limit=chat, window_seconds=window_seconds),
    }


def build_rate_limit_state(settings: Any) -> tuple[RollingWindowRateLimiter, tuple[IPNetwork, ...]]:
    """Create an isolated rate limiter and parsed proxy allowlist from Settings."""
    policies = build_rate_limit_policies(
        general=settings.rate_limit_general,
        upload=settings.rate_limit_upload,
        chat=settings.rate_limit_chat,
        window_seconds=settings.rate_limit_window_seconds,
    )
    trusted_proxies = parse_trusted_proxies(settings.rate_limit_trusted_proxies)
    return RollingWindowRateLimiter(policies), trusted_proxies
