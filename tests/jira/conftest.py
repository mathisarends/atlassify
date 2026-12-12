import pytest

from atlassify import adf
from atlassify.jira import IssueCreate


@pytest.fixture
def ticket() -> IssueCreate:
    return IssueCreate(
        project="SHOP",
        issue_type="Bug",
        summary="Coupon",
        description=adf.doc(adf.p("Checkout")),
        assignee_account_id="abc",
        parent="SHOP-1",
        priority="Highest",
        labels=["ux"],
        custom_fields={"Severity": "High", "Areas": ["Cart", "Login"]},
    )
