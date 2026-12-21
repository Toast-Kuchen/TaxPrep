import pytest

from taxdocs import db


@pytest.fixture
def conn(tmp_path):
    c = db.open_database(tmp_path / "test.db")
    yield c
    c.close()
