from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response

import krokopy.utils as kroko_utils
from krokopy.api.dependencies import get_controller
from krokopy.controller import KrokoController

router = APIRouter(prefix="/images", tags=["images"])


@router.get("/list")
async def list_images() -> dict[str, Any]:
    """Get all available images."""
    images = kroko_utils.get_all_images()
    return {
        "count": len(images),
        "images": [
            {
                "filename": image.name,
                "url": f"/api/images/single?filename={image.stem}",
            }
            for image in images
        ],
    }


@router.get("/single", response_class=FileResponse)
async def get_single_image(filename: str) -> Response:
    """Get a single, specific image."""
    imagepath = (kroko_utils.get_image_folder_path() / filename).with_suffix(".jpg")
    if not imagepath.exists():
        raise HTTPException(status_code=404, detail="No image found")
    return FileResponse(imagepath, media_type="image/jpeg")


@router.get("/latest", response_class=FileResponse)
async def get_latest_image() -> Response:
    """Get the latest image."""
    imagepath = kroko_utils.get_latest_image()
    if imagepath is None:
        raise HTTPException(status_code=404, detail="No image found")
    return FileResponse(imagepath, media_type="image/jpeg")


@router.get("/random", response_class=FileResponse)
async def get_random_image() -> Response:
    """Get the latest image."""
    imagepath = kroko_utils.get_random_image()
    if imagepath is None:
        raise HTTPException(status_code=404, detail="No image found")
    return FileResponse(imagepath, media_type="image/jpeg")


@router.get("/take-picture")
async def take_picture(controller: Annotated[KrokoController, Depends(get_controller)]) -> dict[str, str]:
    """Take an image and save to SD."""
    await controller.take_picture()
    return {"status": "ok"}
