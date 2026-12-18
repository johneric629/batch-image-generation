"""Calls the OpenAI Images API and writes the returned files."""

from __future__ import annotations

import base64
import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import OpenAI

from app.models import API_MAX_N
from app.validate import chunks_for

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"


def make_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key)


def image_payload(
    *,
    model: str,
    prompt: str,
    n: int,
    size: str,
    quality: str,
    output_format: str,
    background: str,
    output_compression: int | None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "n": n,
        "size": size,
        "quality": quality,
        "output_format": output_format,
        "background": background,
    }
    if output_compression is not None and output_format in {"jpeg", "webp"}:
        body["output_compression"] = output_compression
    return body


def generate_once(client: OpenAI, **kwargs: Any):
    return client.images.generate(**image_payload(**kwargs))


def edit_once(client: OpenAI, images: list[tuple[str, bytes, str]], **kwargs: Any):
    handles = []
    for name, data, _mime in images:
        handle = io.BytesIO(data)
        handle.name = name
        handles.append(handle)
    return client.images.edit(image=handles, **image_payload(**kwargs))


def save_images(response: Any, output_format: str, stem: str) -> list[dict[str, Any]]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    saved: list[dict[str, Any]] = []
    data = list(getattr(response, "data", None) or [])
    for index, item in enumerate(data, start=1):
        encoded = getattr(item, "b64_json", None)
        if not encoded:
            continue
        filename = f"{stem}-{index:02d}.{output_format}"
        path = OUTPUT_DIR / filename
        path.write_bytes(base64.b64decode(encoded))
        saved.append(
            {
                "file": filename,
                "url": f"/outputs/{filename}",
                "bytes": path.stat().st_size,
            }
        )
    return saved


def usage_dict(response: Any) -> dict[str, int] | None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    return {
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
    }


def run_batch(
    client: OpenAI,
    *,
    mode: str,
    model: str,
    prompts: list[str],
    count: int,
    size: str,
    quality: str,
    output_format: str,
    background: str,
    output_compression: int | None,
    images: list[tuple[str, bytes, str]],
):
    """Yield one event dict per API call. Caller serializes them to the browser."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    call_index = 0
    total_calls = len(prompts) * len(chunks_for(count))
    for prompt_index, prompt in enumerate(prompts, start=1):
        for chunk in chunks_for(count, API_MAX_N):
            call_index += 1
            stem = f"{stamp}-p{prompt_index:02d}-c{call_index:02d}"
            kwargs = {
                "model": model,
                "prompt": prompt,
                "n": chunk,
                "size": size,
                "quality": quality,
                "output_format": output_format,
                "background": background,
                "output_compression": output_compression,
            }
            if mode == "edit":
                response = edit_once(client, images, **kwargs)
            else:
                response = generate_once(client, **kwargs)
            yield {
                "type": "result",
                "call": call_index,
                "calls": total_calls,
                "prompt_index": prompt_index,
                "requested": chunk,
                "model": getattr(response, "model", model),
                "size": getattr(response, "size", size),
                "quality": getattr(response, "quality", quality),
                "usage": usage_dict(response),
                "images": save_images(response, output_format, stem),
            }
