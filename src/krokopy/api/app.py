from fastapi import FastAPI

from .routers.images import router as image_router
from .routers.music import router as music_router
from .routers.system import router as system_router

app = FastAPI(
    title="Kroko API",
    version="0.1.0",
)
prefix = "/api"

app.include_router(system_router, prefix=prefix)
app.include_router(image_router, prefix=prefix)
app.include_router(music_router, prefix=prefix)
