import pytest

from atlassify import BasicTokenAuth


@pytest.mark.parametrize("site", [None, "invalid.example.com", "a/b", "foo@site.atlassian.net"])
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
