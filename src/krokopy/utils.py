import random
from pathlib import Path


def get_image_folder_path() -> Path:
    """Get the folder path of saved images."""
    return Path("/home") / "techo" / "images"


def get_all_images() -> list[Path]:
    """Get a list of all captured images, sorted from newest to oldest."""
    return sorted(
        get_image_folder_path().glob("*.jpg"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def get_latest_image() -> Path | None:
    """Get the path of the latest image, or None if no file is found."""
    all_images = get_all_images()
    if not all_images:
        return None
    return all_images[0]


def get_random_image() -> Path | None:
    """Get the path of a random image, or None if no file is found."""
    all_images = get_all_images()
    if not all_images:
        return None
    return random.choice(all_images)  # noqa: S311
