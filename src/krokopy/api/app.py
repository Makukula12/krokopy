import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI

from krokopy.controller import KrokoController

from .dependencies import set_controller
from .routers.images import router as image_router
from .routers.music import router as music_router
from .routers.system import router as system_router

prefix = "/api"


def create_app(skip_long_init: bool) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        kroko = KrokoController()

        await kroko.startup(skip_long_init=skip_long_init)
        set_controller(kroko)

        task = asyncio.create_task(kroko.run())

        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await kroko.shutdown()

    app = FastAPI(title="Kroko API", version="0.1.0", lifespan=lifespan)

    app.include_router(system_router, prefix=prefix)
    app.include_router(image_router, prefix=prefix)
    app.include_router(music_router, prefix=prefix)

    return app
