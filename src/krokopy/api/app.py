from fastapi import FastAPI

from krokopy.api.routers import (
    # camera,
    # music,
    # servo,
    system,
)

app = FastAPI(
    title="Kroko API",
    version="1.0.0",
)

app.include_router(system.router)
# app.include_router(camera.router)
# app.include_router(servo.router)
# app.include_router(music.router)
