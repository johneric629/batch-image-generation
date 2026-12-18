# Batch image generation

Local tool for OpenAI image generation and editing. It reads `OPENAI_API_KEY` from `.env` and calls the Images API.

## What you can set

- Prompt, or one prompt per line for a batch
- Generate from text, or edit up to 16 uploaded images
- Model: GPT Image 2.6 Flare (default), 2.6 Sunburst, 2.5 Flare, 2.5 Sunburst, GPT Image 2, 1.5, 1 Mini, or `chatgpt-image-latest`
- Quality: `auto`, `low`, `medium`, `high`, plus `xhigh` and `max` on GPT Image 2.5 Sunburst and Flare
- Resolution: `auto`, 1024×1024, 1536×1024, 1024×1536, or a custom `WIDTHxHEIGHT` on GPT Image 2 and 2.5
- Images per prompt. The API accepts at most 10 per call, so larger counts are sent as sequential calls, capped at 40 images per run
- PNG, JPEG, or WebP, background, and JPEG/WebP compression

Custom sizes must use multiples of 16, an aspect ratio between 1:3 and 3:1, edges of 3840 or less, and between 655,360 and 8,294,400 pixels. GPT image models return base64 image data, which this tool writes into `output/`.

`gpt-image-1` was shut down on October 23, 2026 and is not listed.

## OpenAI Batch API

The dashboard offers **Immediate** and **Batch API** processing. Immediate mode uses the regular Images API and streams results as they finish. Its count splitting is still a sequence of ordinary requests, not a discounted Batch job. Batch API mode submits a JSONL job, checks its status in the dashboard, and downloads results when the job finishes; completion can take up to 24 hours. OpenAI publishes 50% lower token rates for Batch API processing. API requests are still usage-billed, and completed work can be billed even if a job is later cancelled.

Batch API currently enables GPT Image 2.5 Flare and Sunburst, the models OpenAI explicitly documents as Batch-compatible. Other models remain available for immediate requests. For edits, local reference images are uploaded to OpenAI as temporary file references and deleted after the job reaches a terminal state. Generated images are saved locally in the `output/` directory.

## Setup

```powershell
cd E:\tools\batch_image_generation
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Put your key in `.env`:

```
OPENAI_API_KEY=sk-...
```

## Run

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000

Image generation spends API credit. `low` quality is the cheaper way to check a prompt before a `high`, `xhigh`, or `max` run.

## Dashboard edits from a folder

Select **Edit**, then choose individual reference images or choose a folder. Folder selection includes PNG, JPEG, and WebP files in that folder and its subfolders. The Images API accepts up to 16 source images per edit; unsupported formats are skipped in the browser picker.

## Command-line interface

The CLI uses the same `.env`, model options, limits, and `output/` directory as the dashboard:

```powershell
# Generate one image
python -m app.cli --prompt "A sunlit studio photo of a ceramic cup"

# Generate multiple images per prompt
python -m app.cli --prompt "A ceramic cup on a wooden table" --count 4 --model gpt-image-2.5-flare --quality high

# Read one prompt per line from a UTF-8 text file
python -m app.cli --prompts-file prompts.txt --count 2

# Edit all supported images in a folder and its subfolders
python -m app.cli --mode edit --prompt "Give these product photos a warm, consistent background" --images-dir "E:\images\products"

# Edit selected files
python -m app.cli --mode edit --prompt "Turn this into a watercolor illustration" --image "E:\images\photo.png" --image "E:\images\reference.jpg"

# Submit an asynchronous, discounted Batch API job
python -m app.cli --delivery batch --model gpt-image-2.5-flare --prompt "A ceramic cup on a wooden table" --count 4

# Check or cancel a submitted job
python -m app.cli --batch-status batch_...
python -m app.cli --batch-cancel batch_...
```

Use `python -m app.cli --help` for all options. API requests are billed; a run is capped at 40 outputs, and each individual request contains no more than 10.
