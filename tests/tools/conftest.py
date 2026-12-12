from pathlib import Path

import pytest

from atlassify import Atlassian
from atlassify.tools import DirectoryUploads, Toolkit


@pytest.fixture
def files(tmp_path: Path) -> Path:
    (tmp_path / "shot.png").write_bytes(b"\x89PNG")
    (tmp_path / "run.mp4").write_bytes(b"video")
    return tmp_path


@pytest.fixture
async def kit(atl: Atlassian, files: Path) -> Toolkit:
    return Toolkit(jira=atl.jira, confluence=atl.confluence, uploads=DirectoryUploads(files))
