"""Run every scheduled job once, now (the worker does this on a timer).

uv run python -m scripts.run_jobs
"""

import asyncio

from app.core.queue import close_queue
from app.db.session import engine
from app.services import jobs


async def main() -> None:
    print(await jobs.run_all())
    await close_queue()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
