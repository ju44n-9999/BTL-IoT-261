"""Run Alembic upgrades. Imported by the process entrypoint and init_db.py."""

import time

from alembic import command
from alembic.config import Config


def upgrade() -> None:
    cfg = Config("alembic.ini")
    last_error: Exception | None = None
    for _ in range(30):
        try:
            command.upgrade(cfg, "head")
            return
        except Exception as exc:
            last_error = exc
            time.sleep(2)
    assert last_error is not None
    raise last_error
