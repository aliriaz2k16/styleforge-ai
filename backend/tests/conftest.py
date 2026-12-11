"""
Shared pytest setup.

* Every test session uses its OWN temporary SQLite file - never styleforge.db.
* Tables are emptied before each test, so tests do not depend on each other.
* No test needs an LLM key: tests that run the graph use tests/fakes.py.
"""
import os
import tempfile

# Must run BEFORE anything imports app.config / app.database.
_TMP_DB = os.path.join(tempfile.mkdtemp(prefix="styleforge-test-"), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["CHECKPOINTER"] = "memory"
os.environ["SERVICE_API_KEY"] = ""
os.environ["LANGSMITH_TRACING"] = "false"

import pytest  # noqa: E402


@pytest.fixture
def settings():
    from app.config import Settings
    return Settings(_env_file=None, database_url=os.environ["DATABASE_URL"], checkpointer="memory",
                    service_api_key="", openai_api_key="sk-test")


@pytest.fixture(autouse=True)
def clean_db():
    from app.database import Base, engine, init_db
    init_db()
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    yield
