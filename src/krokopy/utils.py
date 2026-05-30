import random
from pathlib import Path


def get_all_images() -> list[Path]:
    """Get a list of all captured images, sorted from newest to oldest."""
    image_folder = Path("/home") / "techo" / "images"
    return sorted(
        image_folder.glob("*.jpg"),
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
