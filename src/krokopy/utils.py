from pathlib import Path


def get_all_images() -> list[Path]:
    """Get a list of all captured images, sorted from newest to oldest."""
    image_folder = Path("/home") / "techo" / "images"
    return sorted(
        image_folder.glob("*.jpg"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def get_latest_image() -> Path:
    """Get the path of the latest image."""
    all_images = get_all_images()
    if not all_images:
        raise FileNotFoundError
    return all_images[0]
