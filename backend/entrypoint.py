"""Apply migrations, optionally seed demo data, then serve the API."""

import asyncio
import os

from app.core.migrate_cli import upgrade


def main() -> None:
    upgrade()
    from app.services.seed import seed_demo

    asyncio.run(seed_demo(include_demo=os.getenv("SEED_DEMO", "false").lower() == "true"))
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
