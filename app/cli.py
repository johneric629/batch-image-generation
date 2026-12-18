"""Command-line interface for generating and editing image batches."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from dotenv import load_dotenv
from openai import APIError, AuthenticationError, OpenAIError, RateLimitError

from app.batches import cancel_image_batch, retrieve_image_batch, submit_image_batch
from app.images import OUTPUT_DIR, make_client, run_batch
from app.models import (
    BACKGROUNDS,
    BATCH_MAX_IMAGES,
    DEFAULT_MODEL,
    FORMATS,
    MAX_REFERENCE_IMAGES,
    MODEL_BY_ID,
    PRESET_SIZES,
    QUALITIES,
)
from app.reference_images import load_images_from_folder, read_reference_images
from app.validate import RequestError, parse_prompts, resolve_size, validate_job

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate or edit image batches using the OpenAI Images API."
    )
    prompts = parser.add_mutually_exclusive_group()
    prompts.add_argument("--prompt", help="A single image prompt.")
    prompts.add_argument(
        "--prompts-file",
        type=Path,
        help="UTF-8 text file containing one prompt per non-empty line.",
    )
    parser.add_argument("--mode", choices=("generate", "edit"), default="generate")
    parser.add_argument("--delivery", choices=("direct", "batch"), default="direct")
    batch_action = parser.add_mutually_exclusive_group()
    batch_action.add_argument("--batch-status", metavar="BATCH_ID", help="Retrieve a submitted Batch API job.")
    batch_action.add_argument("--batch-cancel", metavar="BATCH_ID", help="Cancel a submitted Batch API job.")
    parser.add_argument("--image", action="append", type=Path, default=[], help="Reference image; repeat as needed.")
    parser.add_argument("--images-dir", type=Path, help="Load all supported images in this folder for editing.")
    parser.add_argument("--model", choices=tuple(MODEL_BY_ID), default=DEFAULT_MODEL)
    parser.add_argument("--quality", choices=QUALITIES, default="auto")
    parser.add_argument("--size", choices=(*PRESET_SIZES, "custom"), default="auto")
    parser.add_argument("--width", type=int, help="Custom image width (multiple of 16).")
    parser.add_argument("--height", type=int, help="Custom image height (multiple of 16).")
    parser.add_argument("--count", type=int, default=1, help=f"Images per prompt (1-{BATCH_MAX_IMAGES}).")
    parser.add_argument("--format", dest="output_format", choices=FORMATS, default="png")
    parser.add_argument("--background", choices=BACKGROUNDS, default="auto")
    parser.add_argument("--compression", type=int, help="JPEG/WebP compression (0-100).")
    return parser


def _prompts(args: argparse.Namespace) -> list[str]:
    if args.prompt is not None:
        return parse_prompts(args.prompt, one_per_line=False)
    try:
        content = args.prompts_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise RequestError(f"Could not read prompt file: {exc}") from exc
    return parse_prompts(content, one_per_line=True)


def _reference_images(args: argparse.Namespace) -> list[tuple[str, bytes, str]]:
    paths = list(args.image)
    if args.images_dir is not None:
        folder_images = load_images_from_folder(args.images_dir)
        if paths:
            if len(paths) + len(folder_images) > MAX_REFERENCE_IMAGES:
                raise RequestError(
                    f"The edit endpoint accepts at most {MAX_REFERENCE_IMAGES} source images."
                )
            return read_reference_images(paths) + folder_images
        return folder_images
    return read_reference_images(paths)


def run(args: argparse.Namespace) -> int:
    try:
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key or key.startswith("sk-your-key"):
            raise RequestError("Set OPENAI_API_KEY in the project .env file before running the CLI.")
        client = make_client(key)

        if args.batch_status:
            try:
                batch = retrieve_image_batch(client, args.batch_status)
            except AuthenticationError:
                print("Error: OpenAI rejected the API key in .env.", file=sys.stderr)
                return 1
            except RateLimitError as exc:
                print(f"Error: OpenAI rate limit: {exc.message}", file=sys.stderr)
                return 1
            except APIError as exc:
                print(f"Error: {exc.message or 'Could not retrieve Batch API status.'}", file=sys.stderr)
                return 1
            except (OpenAIError, OSError, RuntimeError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            counts = batch["request_counts"]
            print(
                f"Batch {batch['id']}: {batch['status']} "
                f"({counts['completed']} completed, {counts['failed']} failed)"
            )
            for image in batch["images"]:
                print(f"  {OUTPUT_DIR / image['file']}")
            for error in batch["errors"]:
                print(f"  Error {error['custom_id']}: {error['message']}", file=sys.stderr)
            return 0

        if args.batch_cancel:
            try:
                batch = cancel_image_batch(client, args.batch_cancel)
            except AuthenticationError:
                print("Error: OpenAI rejected the API key in .env.", file=sys.stderr)
                return 1
            except RateLimitError as exc:
                print(f"Error: OpenAI rate limit: {exc.message}", file=sys.stderr)
                return 1
            except APIError as exc:
                print(f"Error: {exc.message or 'Could not cancel Batch API job.'}", file=sys.stderr)
                return 1
            except OpenAIError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            print(f"Batch {batch['id']}: {batch['status']}")
            return 0

        prompts = _prompts(args)
        images = _reference_images(args)
        resolved_size, size_warning = resolve_size(args.model, args.size, args.width, args.height)
        validate_job(
            model_id=args.model,
            quality=args.quality,
            output_format=args.output_format,
            background=args.background,
            output_compression=args.compression,
            count=args.count,
            prompts=prompts,
            reference_count=len(images) if args.mode == "edit" else 0,
            mode=args.mode,
        )
        if args.mode == "generate" and images:
            raise RequestError("Reference images require --mode edit.")
        if args.delivery == "batch" and not MODEL_BY_ID[args.model]["batch_supported"]:
            raise RequestError("Batch API requires GPT Image 2.5 Flare or GPT Image 2.5 Sunburst.")
    except RequestError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if size_warning:
        print(f"Warning: {size_warning}", file=sys.stderr)
    if args.delivery == "batch":
        try:
            batch = submit_image_batch(
                client,
                mode=args.mode,
                model=args.model,
                prompts=prompts,
                count=args.count,
                size=resolved_size,
                quality=args.quality,
                output_format=args.output_format,
                background=args.background,
                output_compression=args.compression,
                images=images,
            )
        except AuthenticationError:
            print("Error: OpenAI rejected the API key in .env.", file=sys.stderr)
            return 1
        except RateLimitError as exc:
            print(f"Error: OpenAI rate limit: {exc.message}", file=sys.stderr)
            return 1
        except APIError as exc:
            print(f"Error: {exc.message or 'The Batch API request failed.'}", file=sys.stderr)
            return 1
        except (OpenAIError, OSError, RuntimeError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(
            f"Batch {batch['id']} submitted with {batch['request_count']} request(s). "
            "Use --batch-status to check progress; completion can take up to 24 hours."
        )
        return 0

    print(f"Running {args.mode} batch: {len(prompts) * args.count} image(s) requested.")
    try:
        for event in run_batch(
            client,
            mode=args.mode,
            model=args.model,
            prompts=prompts,
            count=args.count,
            size=resolved_size,
            quality=args.quality,
            output_format=args.output_format,
            background=args.background,
            output_compression=args.compression,
            images=images,
        ):
            filenames = [image["file"] for image in event["images"]]
            if not filenames:
                raise RuntimeError("OpenAI returned no image data for that call.")
            print(
                f"Call {event['call']}/{event['calls']}: "
                f"{len(filenames)} image(s) saved to {OUTPUT_DIR}"
            )
            for filename in filenames:
                print(f"  {filename}")
    except AuthenticationError:
        print("Error: OpenAI rejected the API key in .env.", file=sys.stderr)
        return 1
    except RateLimitError as exc:
        print(f"Error: OpenAI rate limit: {exc.message}", file=sys.stderr)
        return 1
    except APIError as exc:
        print(f"Error: {exc.message or 'The image request failed.'}", file=sys.stderr)
        return 1
    except (OpenAIError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.batch_status or args.batch_cancel:
        if args.prompt or args.prompts_file or args.image or args.images_dir:
            parser.error("Batch status/cancel commands cannot be combined with prompt or image inputs.")
        return run(args)
    if args.prompt is None and args.prompts_file is None:
        parser.error("Provide --prompt or --prompts-file.")
    if args.mode == "generate" and (args.image or args.images_dir):
        parser.error("--image and --images-dir require --mode edit.")
    if args.mode == "edit" and not (args.image or args.images_dir):
        parser.error("Edit mode requires --image or --images-dir.")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
