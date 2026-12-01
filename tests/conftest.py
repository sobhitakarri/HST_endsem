import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from htd.dataset import load_dataset  # noqa: E402


@pytest.fixture(scope="session")
def dataset():
    return load_dataset("paper")
