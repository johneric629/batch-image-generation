"""Loading and validating local reference images for image edits."""

from __future__ import annotations

from pathlib import Path

from app.models import MAX_REFERENCE_IMAGES
from app.validate import RequestError

MAX_IMAGE_BYTES = 20 * 1024 * 1024
IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def image_files_in_folder(folder: Path) -> list[Path]:
    if not folder.exists() or not folder.is_dir():
        raise RequestError(f"Image folder does not exist or is not a folder: {folder}")
    return sorted(
        (
            path
            for path in folder.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_MIME_TYPES
        ),
        key=lambda path: str(path.relative_to(folder)).casefold(),
    )


def read_reference_images(paths: list[Path]) -> list[tuple[str, bytes, str]]:
    if len(paths) > MAX_REFERENCE_IMAGES:
        raise RequestError(f"The edit endpoint accepts at most {MAX_REFERENCE_IMAGES} source images.")
    images: list[tuple[str, bytes, str]] = []
    for path in paths:
        mime_type = IMAGE_MIME_TYPES.get(path.suffix.lower())
        if mime_type is None:
            raise RequestError(f"{path.name} must be a PNG, JPEG, or WebP image.")
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise RequestError(f"Could not read {path}: {exc}") from exc
        images.append(validate_reference_image(path.name, data))
    return images


def validate_reference_image(filename: str, data: bytes) -> tuple[str, bytes, str]:
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    mime_type = IMAGE_MIME_TYPES.get(Path(name).suffix.lower())
    if mime_type is None:
        raise RequestError(f"{name} must be a PNG, JPEG, or WebP image.")
    if not data:
        raise RequestError(f"{name} is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise RequestError(f"{name} is larger than 20 MB.")
    return name, data, mime_type


def load_images_from_folder(folder: Path) -> list[tuple[str, bytes, str]]:
    paths = image_files_in_folder(folder)
    if not paths:
        raise RequestError(f"No PNG, JPEG, or WebP images found in {folder}.")
    return read_reference_images(paths)
