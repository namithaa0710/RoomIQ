"""Unit tests for SHA-256 content-addressed artifact cache."""

from pathlib import Path

from app.core.cache import LocalArtifactCache, compute_sha256


def test_sha256_deterministic() -> None:
    data = b"sample-room-image-bytes"
    assert compute_sha256(data) == compute_sha256(data)
    assert len(compute_sha256(data)) == 64


def test_cache_set_get_and_stats(tmp_path: Path) -> None:
    cache = LocalArtifactCache(tmp_path / "cache")
    key = compute_sha256(b"room-photo-1")

    assert cache.get("perception", key) is None
    cache.set("perception", key, {"surfaces": ["wall", "floor"]})

    hit = cache.get("perception", key)
    assert hit == {"surfaces": ["wall", "floor"]}

    stats = cache.stats()
    assert stats["entries"] == 1
    assert stats["hits"] == 1
    assert stats["misses"] == 1
