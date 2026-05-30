from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

import krokopy.utils as kroko_utils

router = APIRouter(prefix="/images", tags=["images"])


@router.get("/latest", response_class=FileResponse)
async def get_latest_image() -> Response:
    """Get the latest image."""
    image_path = kroko_utils.get_latest_image()
    if image_path is None:
        raise HTTPException(status_code=404, detail="No image found")
    return FileResponse(image_path, media_type="image/jpeg")


@router.get("/random", response_class=FileResponse)
async def get_random_image() -> Response:
    """Get the latest image."""
    image_path = kroko_utils.get_random_image()
    if image_path is None:
        raise HTTPException(status_code=404, detail="No image found")
    return FileResponse(image_path, media_type="image/jpeg")
