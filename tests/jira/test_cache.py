import pytest

from atlassify.jira import cache


def test_expiry_boundary_and_eviction(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 0.0
    monkeypatch.setattr(cache, "monotonic", lambda: now)
    items = cache.Cache[str, int](ttl=10, limit=2)
    items.put("one", 1)
    items.put("two", 2)
    now = 2.0
    items.put("one", 10)
    items.put("three", 3)
    assert items.get("two") is None
    now = 10.0
    assert items.get("one") == 10
    now = 12.0
    assert items.get("one") is None
    assert items.get("three") is None
