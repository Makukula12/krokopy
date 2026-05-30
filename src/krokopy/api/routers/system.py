from typing import Annotated

from fastapi import APIRouter, Depends

from krokopy.api.dependencies import get_controller
from krokopy.controller import KrokoController

router = APIRouter(prefix="/system", tags=["system"])


@router.post("/test")
async def test_api(controller: Annotated[KrokoController, Depends(get_controller)]) -> dict[str, str]:
    """Test API functionality."""
    await controller.test_api()

    return {
        "status": "ok",
        "message": "request handled",
    }
