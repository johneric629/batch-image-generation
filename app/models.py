"""Image models and the options each one accepts on the Images API."""

from __future__ import annotations

MODELS = [
    {
        "id": "gpt-image-2.6-flare",
        "label": "GPT Image 2.6 Flare",
        "note": "Faster everyday generation and edits",
        "extended_quality": False,
        "custom_size": False,
        "batch_supported": False,
    },
    {
        "id": "gpt-image-2.6-sunburst",
        "label": "GPT Image 2.6 Sunburst",
        "note": "More detail and more precise edits",
        "extended_quality": False,
        "custom_size": False,
        "batch_supported": False,
    },
    {
        "id": "gpt-image-2.5-flare",
        "label": "GPT Image 2.5 Flare",
        "note": "Previous fast model",
        "extended_quality": True,
        "custom_size": True,
        "batch_supported": True,
    },
    {
        "id": "gpt-image-2.5-sunburst",
        "label": "GPT Image 2.5 Sunburst",
        "note": "Previous high-precision model",
        "extended_quality": True,
        "custom_size": True,
        "batch_supported": True,
    },
    {
        "id": "gpt-image-2",
        "label": "GPT Image 2",
        "note": "Custom sizes supported; deprecated model",
        "extended_quality": False,
        "custom_size": True,
        "batch_supported": False,
    },
    {
        "id": "gpt-image-1.5",
        "label": "GPT Image 1.5",
        "note": "Standard sizes, quality up to high",
        "extended_quality": False,
        "custom_size": False,
        "batch_supported": False,
    },
    {
        "id": "gpt-image-1-mini",
        "label": "GPT Image 1 Mini",
        "note": "Smaller, cheaper model",
        "extended_quality": False,
        "custom_size": False,
        "batch_supported": False,
    },
    {
        "id": "chatgpt-image-latest",
        "label": "ChatGPT Image Latest",
        "note": "Alias that tracks the ChatGPT image model",
        "extended_quality": False,
        "custom_size": False,
        "batch_supported": False,
    },
]

MODEL_BY_ID = {model["id"]: model for model in MODELS}
DEFAULT_MODEL = "gpt-image-2.6-flare"

QUALITIES = ("auto", "low", "medium", "high", "xhigh", "max")
EXTENDED_QUALITIES = {"xhigh", "max"}
FORMATS = ("png", "jpeg", "webp")
BACKGROUNDS = ("auto", "opaque", "transparent")
PRESET_SIZES = ("auto", "1024x1024", "1536x1024", "1024x1536")

# One Images API call accepts at most this many outputs.
API_MAX_N = 10
# Guardrail so a form typo cannot launch a very large paid run.
BATCH_MAX_IMAGES = 40
MAX_REFERENCE_IMAGES = 16
MAX_PROMPT_CHARS = 32000

MIN_PIXELS = 655_360
MAX_PIXELS = 8_294_400
MAX_EDGE = 3840
EXPERIMENTAL_EDGE = 2560
