import pytest

from atlassify import BasicTokenAuth
from atlassify.core.auth import site_origin


@pytest.mark.parametrize(
    "site", [None, "invalid.example.com", "a/b", "foo@site.atlassian.net"]
)
def test_basic_auth_rejects_non_site_hosts(site: str | None) -> None:
    auth = BasicTokenAuth("a", "b")
    with pytest.raises(ValueError, match="site name"):
        auth.base_url("jira", site)


@pytest.mark.parametrize(
    "site", ["example", "example.atlassian.net", "https://example.atlassian.net/"]
)
def test_site_url_normalization(site: str) -> None:
    auth = BasicTokenAuth("a", "b")
    assert auth.base_url("confluence", site) == "https://example.atlassian.net"


def test_scoped_token_uses_the_gateway() -> None:
    auth = BasicTokenAuth("a", "b", cloud_id="abc/1")
    assert (
        auth.base_url("confluence", None)
        == "https://api.atlassian.com/ex/confluence/abc%2F1"
    )
    with pytest.raises(ValueError, match="cloud_id"):
        BasicTokenAuth("a", "b", cloud_id="..").base_url("jira", None)


@pytest.mark.parametrize(
    ("site", "origin"),
    [
        ("example", "https://example.atlassian.net"),
        ("example.atlassian.net/", "https://example.atlassian.net"),
        ("https://jira.example.com/wiki", "https://jira.example.com"),
        ("http://example.atlassian.net", None),
        ("", None),
        (None, None),
    ],
)
def test_site_origin(site: str | None, origin: str | None) -> None:
    assert site_origin(site) == origin
