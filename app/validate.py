"""Request checks that match the Images API size and batch limits."""

from __future__ import annotations

from app.models import (
    API_MAX_N,
    BACKGROUNDS,
    BATCH_MAX_IMAGES,
    EXPERIMENTAL_EDGE,
    EXTENDED_QUALITIES,
    FORMATS,
    MAX_EDGE,
    MAX_PIXELS,
    MAX_PROMPT_CHARS,
    MAX_REFERENCE_IMAGES,
    MIN_PIXELS,
    MODEL_BY_ID,
    PRESET_SIZES,
    QUALITIES,
)


class RequestError(ValueError):
    pass


def chunks_for(total: int, limit: int = API_MAX_N) -> list[int]:
    """Split a requested image count into API calls of at most `limit`."""
    if total < 1:
        raise RequestError("Image count must be at least 1.")
    remaining = total
    chunks: list[int] = []
    while remaining:
        take = min(limit, remaining)
        chunks.append(take)
        remaining -= take
    return chunks


def parse_prompts(raw: str, one_per_line: bool) -> list[str]:
    text = (raw or "").strip()
    if not text:
        raise RequestError("Enter an image prompt.")
    if one_per_line:
        prompts = [line.strip() for line in text.splitlines() if line.strip()]
    else:
        prompts = [text]
    if not prompts:
        raise RequestError("Enter an image prompt.")
    for prompt in prompts:
        if len(prompt) > MAX_PROMPT_CHARS:
            raise RequestError(f"Each prompt must be {MAX_PROMPT_CHARS} characters or fewer.")
    return prompts


def resolve_size(model_id: str, size: str, width: int | None, height: int | None) -> tuple[str, str | None]:
    """Return the size string sent to the API and an optional warning."""
    model = MODEL_BY_ID.get(model_id)
    if model is None:
        raise RequestError("Choose a supported image model.")

    chosen = (size or "auto").strip().lower()
    if chosen == "custom":
        if not model["custom_size"]:
            raise RequestError(f"{model['label']} only supports auto, 1024x1024, 1536x1024, and 1024x1536.")
        if width is None or height is None:
            raise RequestError("Custom resolution needs both width and height.")
        return _custom_size(model_id, width, height)

    if chosen not in PRESET_SIZES:
        raise RequestError("Size must be auto, a standard size, or a custom resolution.")
    return chosen, None


def _custom_size(model_id: str, width: int, height: int) -> tuple[str, str | None]:
    if width < 16 or height < 16:
        raise RequestError("Width and height must be at least 16 pixels.")
    if width % 16 or height % 16:
        raise RequestError("Width and height must both be divisible by 16.")
    if width > MAX_EDGE or height > MAX_EDGE:
        raise RequestError(f"Neither edge can be larger than {MAX_EDGE} pixels.")

    ratio = width / height
    if ratio < 1 / 3 or ratio > 3:
        raise RequestError("Aspect ratio must be between 1:3 and 3:1.")

    pixels = width * height
    if pixels < MIN_PIXELS or pixels > MAX_PIXELS:
        raise RequestError(
            f"Total pixels must be between {MIN_PIXELS:,} and {MAX_PIXELS:,}. "
            f"{width}x{height} is {pixels:,}."
        )

    warning = None
    if "gpt-image-2.5" in model_id and (width > EXPERIMENTAL_EDGE or height > EXPERIMENTAL_EDGE):
        warning = "Resolutions above 2560x1440 are experimental on GPT Image 2.5."
    return f"{width}x{height}", warning


def validate_job(
    *,
    model_id: str,
    quality: str,
    output_format: str,
    background: str,
    output_compression: int | None,
    count: int,
    prompts: list[str],
    reference_count: int,
    mode: str,
) -> None:
    model = MODEL_BY_ID.get(model_id)
    if model is None:
        raise RequestError("Choose a supported image model.")
    if quality not in QUALITIES:
        raise RequestError("Quality must be auto, low, medium, high, xhigh, or max.")
    if quality in EXTENDED_QUALITIES and not model["extended_quality"]:
        raise RequestError(
            "xhigh and max quality are supported only by GPT Image 2.5 Sunburst and Flare."
        )
    if output_format not in FORMATS:
        raise RequestError("Format must be png, jpeg, or webp.")
    if background not in BACKGROUNDS:
        raise RequestError("Background must be auto, opaque, or transparent.")
    if background == "transparent" and output_format == "jpeg":
        raise RequestError("Transparent backgrounds need png or webp. JPEG has no alpha channel.")
    if output_compression is not None and output_format == "png":
        raise RequestError("Compression applies to jpeg and webp only.")
    if output_compression is not None and not 0 <= output_compression <= 100:
        raise RequestError("Compression must be between 0 and 100.")
    if count < 1:
        raise RequestError("Image count must be at least 1.")
    total = count * len(prompts)
    if total > BATCH_MAX_IMAGES:
        raise RequestError(
            f"This run would create {total} images. The tool stops at {BATCH_MAX_IMAGES} per run."
        )
    if mode not in {"generate", "edit"}:
        raise RequestError("Mode must be generate or edit.")
    if mode == "edit" and reference_count < 1:
        raise RequestError("Image editing needs at least one source image.")
    if reference_count > MAX_REFERENCE_IMAGES:
        raise RequestError(f"The edit endpoint accepts at most {MAX_REFERENCE_IMAGES} source images.")
    if mode == "generate" and reference_count:
        raise RequestError("Source images are only used for edits. Switch to Edit, or remove them.")
