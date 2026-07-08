import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Each test session gets its own database file (shared across TestClient threads).
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["NETX_DATABASE_URL"] = f"sqlite:///{_tmp.name}"

from fastapi.testclient import TestClient  # noqa: E402

from netx.database import Base, engine, init_db  # noqa: E402
from netx.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    init_db()
    with TestClient(app) as test_client:
        yield test_client
