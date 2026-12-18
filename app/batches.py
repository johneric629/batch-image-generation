"""Submission, polling, and local result handling for OpenAI image batches."""

from __future__ import annotations

import base64
import binascii
import io
import json
import logging
import re
from pathlib import Path
from typing import Any

from openai import OpenAI, OpenAIError

from app.images import OUTPUT_DIR, image_payload
from app.models import API_MAX_N, BATCH_MAX_IMAGES, MODEL_BY_ID
from app.validate import RequestError, chunks_for

logger = logging.getLogger(__name__)

BATCH_JOB_DIR = OUTPUT_DIR / ".batch_jobs"
BATCH_FILE_MAX_BYTES = 200 * 1024 * 1024
BATCH_FILE_EXPIRY_SECONDS = 30 * 24 * 60 * 60
TERMINAL_STATUSES = {"completed", "failed", "expired", "cancelled"}
IMAGE_ENDPOINTS = {
    "generate": "/v1/images/generations",
    "edit": "/v1/images/edits",
}


def build_input_jsonl(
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
    image_file_ids: list[str],
) -> tuple[bytes, int]:
    model_options = MODEL_BY_ID.get(model)
    if model_options is None or not model_options["batch_supported"]:
        raise RequestError("Batch API currently supports GPT Image 2.5 Flare and Sunburst only.")
    if mode not in IMAGE_ENDPOINTS:
        raise RequestError("Batch mode must be generate or edit.")
    if mode == "edit" and not image_file_ids:
        raise RequestError("Image editing needs at least one source image.")
    if mode == "generate" and image_file_ids:
        raise RequestError("Source images are only used for edits.")
    if len(prompts) * count > BATCH_MAX_IMAGES:
        raise RequestError(f"A batch run is limited to {BATCH_MAX_IMAGES} images.")

    rows: list[str] = []
    call_index = 0
    for prompt_index, prompt in enumerate(prompts, start=1):
        for chunk in chunks_for(count, API_MAX_N):
            call_index += 1
            body = image_payload(
                model=model,
                prompt=prompt,
                n=chunk,
                size=size,
                quality=quality,
                output_format=output_format,
                background=background,
                output_compression=output_compression,
            )
            if mode == "edit":
                body["images"] = [{"file_id": file_id} for file_id in image_file_ids]
            rows.append(
                json.dumps(
                    {
                        "custom_id": f"p{prompt_index:03d}-c{call_index:03d}",
                        "method": "POST",
                        "url": IMAGE_ENDPOINTS[mode],
                        "body": body,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )

    input_data = ("\n".join(rows) + "\n").encode("utf-8")
    if len(input_data) > BATCH_FILE_MAX_BYTES:
        raise RequestError("The Batch API input file cannot exceed 200 MB.")
    return input_data, len(rows)


def _job_path(batch_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", batch_id):
        raise RequestError("Invalid Batch API job ID.")
    return BATCH_JOB_DIR / f"{batch_id}.json"


def _write_manifest(batch_id: str, manifest: dict[str, Any]) -> None:
    BATCH_JOB_DIR.mkdir(parents=True, exist_ok=True)
    path = _job_path(batch_id)
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(manifest), encoding="utf-8")
    temporary_path.replace(path)


def _read_manifest(batch_id: str) -> dict[str, Any]:
    path = _job_path(batch_id)
    if not path.is_file():
        raise RequestError("This Batch API job is not tracked by this app.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read the local record for Batch API job {batch_id}.") from exc


def _delete_remote_files(client: OpenAI, file_ids: list[str]) -> None:
    for file_id in file_ids:
        try:
            client.files.delete(file_id)
        except OpenAIError:
            logger.warning("Could not delete temporary OpenAI file %s.", file_id, exc_info=True)


def submit_image_batch(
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
) -> dict[str, Any]:
    if model not in MODEL_BY_ID or not MODEL_BY_ID[model]["batch_supported"]:
        raise RequestError("Batch API currently supports GPT Image 2.5 Flare and Sunburst only.")

    reference_file_ids: list[str] = []
    input_file_id: str | None = None
    try:
        for name, data, mime_type in images:
            uploaded = client.files.create(
                file=(name, data, mime_type),
                purpose="vision",
                extra_body={
                    "expires_after": {
                        "anchor": "created_at",
                        "seconds": BATCH_FILE_EXPIRY_SECONDS,
                    }
                },
            )
            reference_file_ids.append(uploaded.id)

        input_data, request_count = build_input_jsonl(
            mode=mode,
            model=model,
            prompts=prompts,
            count=count,
            size=size,
            quality=quality,
            output_format=output_format,
            background=background,
            output_compression=output_compression,
            image_file_ids=reference_file_ids,
        )
        input_file = io.BytesIO(input_data)
        input_file.name = "image-batch.jsonl"
        uploaded_input = client.files.create(
            file=input_file,
            purpose="batch",
        )
        input_file_id = uploaded_input.id
        batch = client.batches.create(
            input_file_id=input_file_id,
            endpoint=IMAGE_ENDPOINTS[mode],
            completion_window="24h",
        )
    except Exception:
        _delete_remote_files(client, reference_file_ids + ([input_file_id] if input_file_id else []))
        raise

    manifest = {
        "batch_id": batch.id,
        "input_file_id": input_file_id,
        "reference_file_ids": reference_file_ids,
        "model": model,
        "mode": mode,
        "size": size,
        "quality": quality,
        "output_format": output_format,
        "request_count": request_count,
        "results_processed": False,
        "images": [],
        "errors": [],
    }
    try:
        _write_manifest(batch.id, manifest)
    except OSError as exc:
        raise RuntimeError(
            f"Batch {batch.id} was submitted, but its local tracking record could not be saved."
        ) from exc

    return {
        "id": batch.id,
        "status": batch.status,
        "endpoint": IMAGE_ENDPOINTS[mode],
        "request_count": request_count,
    }


def _read_jsonl_file(client: OpenAI, file_id: str) -> list[dict[str, Any]]:
    response = client.files.content(file_id)
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(response.text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid Batch API result JSON on line {line_number}.") from exc
        if not isinstance(row, dict):
            raise RuntimeError(f"Batch API result line {line_number} is not a JSON object.")
        rows.append(row)
    return rows


def _safe_stem(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "-", value)[:100]


def _save_batch_images(
    client: OpenAI,
    batch_id: str,
    file_id: str | None,
    output_format: str,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    if not file_id:
        return [], []

    images: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for row in _read_jsonl_file(client, file_id):
        custom_id = str(row.get("custom_id") or "request")
        response = row.get("response") or {}
        status_code = response.get("status_code")
        body = response.get("body") or {}
        if status_code != 200:
            errors.append(
                {
                    "custom_id": custom_id,
                    "message": f"Image request returned HTTP {status_code or 'unknown'}.",
                }
            )
            continue
        data = body.get("data") or []
        if not data:
            errors.append({"custom_id": custom_id, "message": "No image data was returned."})
            continue
        for index, item in enumerate(data, start=1):
            encoded = item.get("b64_json")
            if not encoded:
                errors.append({"custom_id": custom_id, "message": "A result contained no image data."})
                continue
            try:
                image_bytes = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                errors.append({"custom_id": custom_id, "message": "A result contained invalid image data."})
                continue
            filename = (
                f"{_safe_stem(batch_id)}-{_safe_stem(custom_id)}-{index:02d}.{output_format}"
            )
            path = OUTPUT_DIR / filename
            path.write_bytes(image_bytes)
            images.append(
                {
                    "file": filename,
                    "url": f"/outputs/{filename}",
                    "bytes": len(image_bytes),
                    "model": body.get("model"),
                    "size": body.get("size"),
                    "quality": body.get("quality"),
                }
            )
    return images, errors


def _read_batch_errors(client: OpenAI, file_id: str | None) -> list[dict[str, str]]:
    if not file_id:
        return []
    errors = []
    for row in _read_jsonl_file(client, file_id):
        detail = row.get("error") or {}
        if not isinstance(detail, dict):
            detail = {"message": str(detail)}
        errors.append(
            {
                "custom_id": str(row.get("custom_id") or "request"),
                "message": str(detail.get("message") or detail.get("code") or "Request failed."),
            }
        )
    return errors


def _batch_validation_errors(batch: Any) -> list[dict[str, str]]:
    batch_errors = getattr(batch, "errors", None)
    details = getattr(batch_errors, "data", None) or []
    return [
        {
            "custom_id": "batch",
            "message": str(
                getattr(detail, "message", None)
                or getattr(detail, "code", None)
                or "Batch validation failed."
            ),
        }
        for detail in details
    ]


def _request_counts(batch: Any) -> dict[str, int]:
    counts = getattr(batch, "request_counts", None)
    return {
        name: int(getattr(counts, name, 0) or 0)
        for name in ("total", "completed", "failed")
    }


def retrieve_image_batch(client: OpenAI, batch_id: str) -> dict[str, Any]:
    manifest = _read_manifest(batch_id)
    batch = client.batches.retrieve(batch_id)
    status = str(batch.status)
    if status in TERMINAL_STATUSES and not manifest["results_processed"]:
        images, result_errors = _save_batch_images(
            client,
            batch_id,
            getattr(batch, "output_file_id", None),
            manifest["output_format"],
        )
        errors = (
            _batch_validation_errors(batch)
            + result_errors
            + _read_batch_errors(client, getattr(batch, "error_file_id", None))
        )
        manifest["images"] = images
        manifest["errors"] = errors
        manifest["results_processed"] = True
        _write_manifest(batch_id, manifest)
        remote_file_ids = [
            file_id
            for file_id in (
                manifest.get("input_file_id"),
                *manifest.get("reference_file_ids", []),
                getattr(batch, "output_file_id", None),
                getattr(batch, "error_file_id", None),
            )
            if file_id
        ]
        _delete_remote_files(client, remote_file_ids)

    return {
        "id": batch.id,
        "status": status,
        "endpoint": batch.endpoint,
        "model": manifest["model"],
        "mode": manifest["mode"],
        "size": manifest["size"],
        "quality": manifest["quality"],
        "output_format": manifest["output_format"],
        "request_count": manifest["request_count"],
        "request_counts": _request_counts(batch),
        "images": manifest["images"],
        "errors": manifest["errors"],
        "results_processed": manifest["results_processed"],
    }


def cancel_image_batch(client: OpenAI, batch_id: str) -> dict[str, str]:
    _read_manifest(batch_id)
    batch = client.batches.cancel(batch_id)
    return {"id": batch.id, "status": batch.status}
