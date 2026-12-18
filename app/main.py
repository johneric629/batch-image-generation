"""Local batch image tool. Reads OPENAI_API_KEY from the project .env file."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import APIError, AuthenticationError, OpenAIError, RateLimitError

from app.batches import cancel_image_batch, retrieve_image_batch, submit_image_batch
from app.images import OUTPUT_DIR, make_client, run_batch
from app.models import (
    BACKGROUNDS,
    BATCH_MAX_IMAGES,
    DEFAULT_MODEL,
    FORMATS,
    MODEL_BY_ID,
    MAX_REFERENCE_IMAGES,
    MODELS,
    PRESET_SIZES,
    QUALITIES,
)
from app.reference_images import MAX_IMAGE_BYTES, validate_reference_image
from app.validate import RequestError, parse_prompts, resolve_size, validate_job

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
load_dotenv(ROOT / ".env")

app = FastAPI(title="Batch Image Generation")
app.mount("/assets", StaticFiles(directory=STATIC), name="assets")


def api_key() -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or key.startswith("sk-your-key"):
        raise RequestError("Set OPENAI_API_KEY in the .env file at the project root, then restart the server.")
    return key


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    return {
        "key_configured": bool(key) and not key.startswith("sk-your-key"),
        "default_model": DEFAULT_MODEL,
        "models": MODELS,
        "qualities": list(QUALITIES),
        "formats": list(FORMATS),
        "backgrounds": list(BACKGROUNDS),
        "preset_sizes": list(PRESET_SIZES),
        "batch_max": BATCH_MAX_IMAGES,
        "max_references": MAX_REFERENCE_IMAGES,
        "api_max_per_call": 10,
    }


@app.get("/outputs/{filename}")
def output_file(filename: str) -> FileResponse:
    path = (OUTPUT_DIR / filename).resolve()
    if path.parent != OUTPUT_DIR.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(path)


@app.post("/api/batches")
async def create_batch(
    prompt: str = Form(...),
    mode: str = Form("generate"),
    one_per_line: bool = Form(False),
    model: str = Form(DEFAULT_MODEL),
    quality: str = Form("auto"),
    size: str = Form("auto"),
    width: int | None = Form(None),
    height: int | None = Form(None),
    count: int = Form(1),
    output_format: str = Form("png"),
    background: str = Form("auto"),
    output_compression: int | None = Form(None),
    images: list[UploadFile] | None = File(None),
) -> dict:
    try:
        prompts = parse_prompts(prompt, one_per_line)
        resolved_size, size_warning = resolve_size(model, size, width, height)
        uploads = [item for item in (images or []) if item.filename]
        validate_job(
            model_id=model,
            quality=quality,
            output_format=output_format,
            background=background,
            output_compression=output_compression,
            count=count,
            prompts=prompts,
            reference_count=len(uploads) if mode == "edit" else 0,
            mode=mode,
        )
        if not MODEL_BY_ID[model]["batch_supported"]:
            raise RequestError("Batch API requires GPT Image 2.5 Flare or GPT Image 2.5 Sunburst.")
        if mode == "generate" and uploads:
            raise RequestError("Source images are only used for edits. Switch to Edit, or remove them.")
        key = api_key()
        stored: list[tuple[str, bytes, str]] = []
        for upload in uploads:
            data = await upload.read(MAX_IMAGE_BYTES + 1)
            stored.append(validate_reference_image(upload.filename or "image.png", data))
    except RequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    loop = asyncio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: submit_image_batch(
                make_client(key),
                mode=mode,
                model=model,
                prompts=prompts,
                count=count,
                size=resolved_size,
                quality=quality,
                output_format=output_format,
                background=background,
                output_compression=output_compression,
                images=stored,
            ),
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail="OpenAI rejected the API key in .env.") from exc
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=f"OpenAI rate limit: {exc.message}") from exc
    except APIError as exc:
        raise HTTPException(status_code=502, detail=exc.message or "The Batch API request failed.") from exc
    except OpenAIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if size_warning:
        result["warning"] = size_warning
    return result


@app.get("/api/batches/{batch_id}")
def batch_status(batch_id: str) -> dict:
    try:
        key = api_key()
    except RequestError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        return retrieve_image_batch(make_client(key), batch_id)
    except RequestError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail="OpenAI rejected the API key in .env.") from exc
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=f"OpenAI rate limit: {exc.message}") from exc
    except APIError as exc:
        raise HTTPException(status_code=502, detail=exc.message or "Could not retrieve Batch API status.") from exc
    except OpenAIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/batches/{batch_id}/cancel")
def cancel_batch(batch_id: str) -> dict:
    try:
        key = api_key()
    except RequestError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        return cancel_image_batch(make_client(key), batch_id)
    except RequestError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail="OpenAI rejected the API key in .env.") from exc
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=f"OpenAI rate limit: {exc.message}") from exc
    except APIError as exc:
        raise HTTPException(status_code=502, detail=exc.message or "Could not cancel Batch API job.") from exc
    except OpenAIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/generate")
async def generate(
    prompt: str = Form(...),
    mode: str = Form("generate"),
    one_per_line: bool = Form(False),
    model: str = Form(DEFAULT_MODEL),
    quality: str = Form("auto"),
    size: str = Form("auto"),
    width: int | None = Form(None),
    height: int | None = Form(None),
    count: int = Form(1),
    output_format: str = Form("png"),
    background: str = Form("auto"),
    output_compression: int | None = Form(None),
    images: list[UploadFile] | None = File(None),
) -> StreamingResponse:
    try:
        prompts = parse_prompts(prompt, one_per_line)
        resolved_size, size_warning = resolve_size(model, size, width, height)
        uploads = [item for item in (images or []) if item.filename]
        validate_job(
            model_id=model,
            quality=quality,
            output_format=output_format,
            background=background,
            output_compression=output_compression,
            count=count,
            prompts=prompts,
            reference_count=len(uploads) if mode == "edit" else 0,
            mode=mode,
        )
        if mode == "generate" and uploads:
            raise RequestError("Source images are only used for edits. Switch to Edit, or remove them.")
        key = api_key()
        stored: list[tuple[str, bytes, str]] = []
        for upload in uploads:
            data = await upload.read(MAX_IMAGE_BYTES + 1)
            stored.append(validate_reference_image(upload.filename or "image.png", data))
    except RequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def stream():
        if size_warning:
            yield _line({"type": "warning", "message": size_warning})
        loop = asyncio.get_running_loop()
        client = make_client(key)
        iterator = run_batch(
            client,
            mode=mode,
            model=model,
            prompts=prompts,
            count=count,
            size=resolved_size,
            quality=quality,
            output_format=output_format,
            background=background,
            output_compression=output_compression,
            images=stored,
        )
        while True:
            try:
                event = await loop.run_in_executor(None, _next_or_none, iterator)
            except AuthenticationError:
                yield _line({"type": "error", "message": "OpenAI rejected the API key in .env."})
                return
            except RateLimitError as exc:
                yield _line({"type": "error", "message": f"Rate limit: {exc.message}"})
                return
            except APIError as exc:
                yield _line({"type": "error", "message": exc.message or "The image request failed."})
                return
            except OpenAIError as exc:
                yield _line({"type": "error", "message": str(exc)})
                return
            if event is None:
                yield _line({"type": "done"})
                return
            if not event["images"]:
                yield _line({"type": "error", "message": "OpenAI returned no image data for that call."})
                return
            yield _line(event)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


def _next_or_none(iterator):
    try:
        return next(iterator)
    except StopIteration:
        return None


def _line(payload: dict) -> str:
    return json.dumps(payload) + "\n"
