from typing import Annotated

from fastapi import APIRouter, Depends

from krokopy.api.dependencies import get_controller
from krokopy.controller import KrokoController

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/test-get")
async def test_get_request(controller: Annotated[KrokoController, Depends(get_controller)]) -> dict[str, str]:
    """Test API functionality."""
    await controller.test_api()
    return {"status": "ok", "message": "request handled"}


@router.post("/test-post")
async def test_post_request(controller: Annotated[KrokoController, Depends(get_controller)]) -> dict[str, str]:
    """Test API functionality."""
    await controller.test_api()
    return {"status": "ok", "message": "request handled"}
