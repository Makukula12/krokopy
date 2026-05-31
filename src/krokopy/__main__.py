import argparse
import asyncio
import contextlib
import logging

import uvicorn

from .api import app
from .api.dependencies import set_controller
from .controller import KrokoController


def _config_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="krokopy", description="Krokopy CLI")
    parser.add_argument("--skip-long-init", action="store_true", help="Skip the initial controller routine")
    return parser


async def main() -> None:
    """Start Kroko controller and API server."""
    parser = _config_parser()

    kroko = KrokoController()
    await kroko.startup(skip_long_init=parser.parse_args().skip_long_init)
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
