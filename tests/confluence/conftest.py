import pytest

from atlassify import adf


@pytest.fixture
def body() -> adf.Doc:
    return adf.doc(adf.p("Checkout"))
