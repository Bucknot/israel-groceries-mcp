"""Structured JSONL observability & trace logging for groceries-mcp.

Writes redacted, UTF-8 JSONL traces to `<state_dir>/logs/groceries-mcp.jsonl` with
strict 0600/0700 permissions and automatic size rotation so future debugging of
product matching, basket resolution, SuperMCP RPCs, and cart fills is effortless
without ever leaking credentials, cookies, or session tokens.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SENSITIVE_KEY_PARTS = (
    "cookie",
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "authorization",
    "csrf",
    "wrtoken",
    "bearer",
    "credential",
    "private_key",
)

_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}")


def new_trace_id() -> str:
    """Generate a short correlation trace ID for a tool invocation."""
    return f"tr_{uuid.uuid4().hex[:12]}"


def _is_sensitive_key(key: str) -> bool:
    low = key.lower()
    return any(part in low for part in _SENSITIVE_KEY_PARTS)


def redact_secrets(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact sensitive keys/tokens and bound payload sizes for safe logging."""
    if _depth > 8:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        redacted = _JWT_RE.sub("<redacted-jwt>", value)
        redacted = _BEARER_RE.sub("Bearer <redacted>", redacted)
        if len(redacted) > 1000:
            return redacted[:980] + "...<truncated>"
        return redacted
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            ks = str(k)
            if _is_sensitive_key(ks):
                out[ks] = "<redacted>" if v else None
            else:
                out[ks] = redact_secrets(v, _depth=_depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        items = [redact_secrets(v, _depth=_depth + 1) for v in value[:50]]
        if len(value) > 50:
            items.append(f"...<{len(value) - 50} more>")
        return items
    return redact_secrets(str(value), _depth=_depth + 1)


class TraceLogger:
    """Append-only rotating JSONL trace logger with 0600 file permissions."""

    def __init__(
        self,
        log_dir: Path,
        *,
        filename: str = "groceries-mcp.jsonl",
        max_bytes: int = 5 * 1024 * 1024,
        backups: int = 3,
    ) -> None:
        self.log_dir = log_dir
        self.log_path = log_dir / filename
        self.max_bytes = max_bytes
        self.backups = backups
        self._lock = threading.Lock()
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(self.log_dir, 0o700)
        except OSError:
            pass

    def _rotate_if_needed(self) -> None:
        try:
            if not self.log_path.exists():
                return
            if self.log_path.stat().st_size < self.max_bytes:
                return
            for idx in range(self.backups, 0, -1):
                src = self.log_path.with_name(f"{self.log_path.name}.{idx}") if idx > 1 else self.log_path
                dst = self.log_path.with_name(f"{self.log_path.name}.{idx}")
                if idx == self.backups and dst.exists():
                    dst.unlink(missing_ok=True)
                prev = self.log_path if idx == 1 else self.log_path.with_name(f"{self.log_path.name}.{idx - 1}")
                if prev.exists():
                    prev.replace(dst)
        except OSError:
            pass

    def log(
        self,
        event: str,
        *,
        trace_id: str | None = None,
        duration_ms: float | None = None,
        **fields: Any,
    ) -> None:
        """Emit a single redacted JSONL event. Never raises into caller."""
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event": event,
        }
        if trace_id:
            record["trace_id"] = trace_id
        if duration_ms is not None:
            record["duration_ms"] = round(duration_ms, 1)
        if fields:
            record.update(redact_secrets(fields))

        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            try:
                self.log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                self._rotate_if_needed()
                fd = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                try:
                    os.write(fd, line.encode("utf-8"))
                finally:
                    os.close(fd)
                os.chmod(self.log_path, 0o600)
            except OSError:
                pass

    def read_recent(
        self,
        *,
        limit: int = 30,
        trace_id: str | None = None,
        event_prefix: str | None = None,
    ) -> list[dict[str, Any]]:
        """Read the most recent matching JSONL events (newest last)."""
        limit = min(max(limit, 1), 200)
        if not self.log_path.exists():
            return []
        try:
            with self.log_path.open("r", encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError:
            return []

        matched: list[dict[str, Any]] = []
        for raw in reversed(lines):
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if trace_id and obj.get("trace_id") != trace_id:
                continue
            if event_prefix and not str(obj.get("event", "")).startswith(event_prefix):
                continue
            matched.append(obj)
            if len(matched) >= limit:
                break
        matched.reverse()
        return matched


class SpanTimer:
    """Lightweight monotonic timer for measuring operation durations in milliseconds."""

    def __init__(self) -> None:
        self._start = time.perf_counter()

    @property
    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._start) * 1000.0
