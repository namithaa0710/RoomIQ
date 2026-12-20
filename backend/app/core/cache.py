"""SHA-256 content-addressed cache for perception, reasoning, and TTS artifacts."""

import hashlib
import json
import os
import tempfile
import time
from threading import RLock
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ARTIFACT_LOCK=RLock()
cache_owner: ContextVar[str | None] = ContextVar("cache_owner", default=None)


def atomic_text_write(path: Path, text: str) -> None:
    """Replace an artifact only after the complete document has been written."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".write-", delete=False) as stream:
            tmp=Path(stream.name)
            stream.write(text)
        with ARTIFACT_LOCK:
            for attempt in range(4):
                try:
                    os.replace(tmp,path)
                    break
                except PermissionError:
                    if attempt==3:raise
                    time.sleep(.025*(attempt+1))
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def compute_sha256(data: bytes) -> str:
    """Return hex-encoded SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


class LocalArtifactCache:
    """Disk-backed JSON cache keyed by namespace and SHA-256 content hash.

    Designed with a clean interface so an S3-backed implementation can drop in
    during Phase 6 without changing callers.
    """

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._hits = 0
        self._misses = 0

    def _entry_path(self, namespace: str, key: str) -> Path:
        safe_ns = "".join(c for c in namespace if c.isalnum() or c in ("-", "_"))
        safe_key = "".join(c for c in key if c.isalnum() or c in ("-", "_"))
        owner = cache_owner.get()
        root = self.base_dir / 'private' / compute_sha256(owner.encode()) if owner else self.base_dir
        ns_dir = root / safe_ns
        ns_dir.mkdir(parents=True, exist_ok=True)
        return ns_dir / f"{safe_key}.json"

    def get(self, namespace: str, key: str) -> dict[str, Any] | None:
        """Retrieve cached payload if present; returns None on cache miss."""
        path = self._entry_path(namespace, key)
        try:
            if cache_owner.get() and datetime.now(timezone.utc).timestamp()-path.stat().st_mtime>86400:
                path.unlink(missing_ok=True)
                self._misses+=1
                return None
            with ARTIFACT_LOCK:
                raw = json.loads(path.read_text(encoding="utf-8"))
            self._hits += 1
            payload=raw.get("payload") if isinstance(raw,dict) else None
            return payload if isinstance(payload,dict) else None
        except (json.JSONDecodeError, OSError):
            self._misses += 1
            return None

    def set(self, namespace: str, key: str, payload: dict[str, Any]) -> Path:
        """Persist payload under namespace/key with UTC timestamp metadata."""
        path = self._entry_path(namespace, key)
        envelope = {
            "cached_at": datetime.now(timezone.utc).isoformat(),
            "namespace": namespace,
            "key": key,
            "payload": payload,
        }
        atomic_text_write(path,json.dumps(envelope,ensure_ascii=False))
        return path

    def purge_expired_private(self):
        cutoff=datetime.now(timezone.utc).timestamp()-86400
        for path in (self.base_dir/"private").rglob("*.json"):
            try:
                if path.stat().st_mtime<cutoff:path.unlink(missing_ok=True)
            except OSError:
                pass

    def delete(self,namespace,key):
        self._entry_path(namespace,key).unlink(missing_ok=True)

    def stats(self) -> dict[str, Any]:
        """Return cache hit/miss counters and total stored entries."""
        entry_count = sum(1 for _ in self.base_dir.rglob("*.json"))
        return {
            "cache_dir": str(self.base_dir),
            "entries": entry_count,
            "hits": self._hits,
            "misses": self._misses,
        }
