from fastapi import FastAPI

from .routers.system import router as system_router

app = FastAPI(
    title="Kroko API",
    version="0.1.0",
)

app.include_router(system_router, prefix="/api")
