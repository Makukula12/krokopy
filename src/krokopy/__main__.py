import asyncio
import contextlib
import logging

import uvicorn

from krokopy.api import app
from krokopy.api.dependencies import set_controller
from krokopy.controller import KrokoController


async def main():
    kroko = KrokoController()
    await kroko.startup(skip_long_init=True)
    set_controller(kroko)
    controller_task = asyncio.create_task(kroko.run())
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info"))
    api_task = asyncio.create_task(server.serve())

    try:
        await asyncio.gather(controller_task, api_task)
    finally:
        controller_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await controller_task
        await kroko.shutdown()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    asyncio.run(main())
