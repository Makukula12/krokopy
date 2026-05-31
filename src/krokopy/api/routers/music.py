from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from krokopy.api.dependencies import get_controller
from krokopy.api.models import Song
from krokopy.controller import KrokoController

router = APIRouter(prefix="/music", tags=["music"])


@router.get("/list")
async def list_music(controller: Annotated[KrokoController, Depends(get_controller)]) -> dict[str, Any]:
    """Test API functionality."""
    return {
        "status": "ok",
        "images": [
            {
                "filename": song.name,
                "url": f"/api/music/play?song={song.stem}",
            }
            for song in controller.music_list[:-1]
        ],
    }


@router.post("/play")
async def play_music(
    controller: Annotated[KrokoController, Depends(get_controller)],
    song: Song,
) -> dict[str, str]:
    """Start a song."""
    try:
        await controller.api_play_song(song.song, song.message)
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=400,
            detail=f"Song '{song.song}' not found",
        ) from e
    return {"status": "ok", "message": song.message}


@router.get("/stop")
async def stop_music(controller: Annotated[KrokoController, Depends(get_controller)]) -> dict[str, str]:
    """Stop playing song."""
    if controller.music_playing:
        await controller.stop_song()
    return {"status": "ok"}
