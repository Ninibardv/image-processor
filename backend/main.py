
from io import BytesIO
from pathlib import Path
from threading import Lock
import os
import re
import subprocess
import tempfile

import cv2
import numpy as np

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from PIL import (
    Image,
    ImageOps,
    ImageEnhance,
    ImageFilter,
    UnidentifiedImageError,
)

app = FastAPI(title="Image Studio API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["POST"],
    allow_headers=["*"],
    expose_headers=["X-AI-Engine"],
)

DEFAULT_WIDTH = 800
DEFAULT_HEIGHT = 1000
BACKGROUND_COLOR = "#FFFFFF"
WEBP_QUALITY = 92
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_AI_PIXELS = 1_500_000

Image.MAX_IMAGE_PIXELS = 40_000_000

MODEL_PATH = (
    Path(__file__).resolve().parent
    / "models"
    / "FSRCNN_x2.pb"
)

REALESRGAN_DIR = (
    Path(__file__).resolve().parent
    / "tools"
    / "realesrgan"
)
REALESRGAN_BIN = REALESRGAN_DIR / "realesrgan-ncnn-vulkan"
REALESRGAN_MODELS = REALESRGAN_DIR / "models"
REALESRGAN_MODEL = "realesrgan-x4plus"
# Draws thin strokes cleanly but flattens surfaces, so it is only
# used for fine detail such as lettering
REALESRGAN_LINE_MODEL = "realesrgan-x4plus-anime"
REALESRGAN_SCALE = 4
REALESRGAN_TIMEOUT = 300

_ai_model = None
_ai_lock = Lock()

ENHANCEMENT_LEVELS = {
    "natural": {
        "contrast": 1.02,
        "sharpness": 1.10,
        "percent": 60,
    },
    "balanced": {
        "contrast": 1.05,
        "sharpness": 1.20,
        "percent": 100,
    },
    "strong": {
        "contrast": 1.08,
        "sharpness": 1.35,
        "percent": 150,
    },
}


def standard_enhance(image: Image.Image, level: str):
    settings = ENHANCEMENT_LEVELS[level]

    image = ImageEnhance.Contrast(image).enhance(
        settings["contrast"]
    )

    image = ImageEnhance.Sharpness(image).enhance(
        settings["sharpness"]
    )

    image = image.filter(
        ImageFilter.UnsharpMask(
            radius=1.2,
            percent=settings["percent"],
            threshold=3,
        )
    )

    return image


def get_ai_model():
    global _ai_model

    if _ai_model is None:
        if not MODEL_PATH.is_file():
            raise RuntimeError(
                "AI model missing: backend/tools/realesrgan "
                "or backend/models/FSRCNN_x2.pb"
            )

        model = cv2.dnn_superres.DnnSuperResImpl_create()
        model.readModel(str(MODEL_PATH))
        model.setModel("fsrcnn", 2)
        _ai_model = model

    return _ai_model


def realesrgan_available(model=REALESRGAN_MODEL):
    return (
        REALESRGAN_BIN.is_file()
        and os.access(REALESRGAN_BIN, os.X_OK)
        and (REALESRGAN_MODELS / f"{model}.bin").is_file()
        and (REALESRGAN_MODELS / f"{model}.param").is_file()
    )


def realesrgan_upscale(image: Image.Image, model=REALESRGAN_MODEL):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "input.png"
        target = Path(folder) / "output.png"

        image.save(source, format="PNG")

        try:
            with _ai_lock:
                process = subprocess.run(
                    [
                        str(REALESRGAN_BIN),
                        "-i", str(source),
                        "-o", str(target),
                        "-n", model,
                        "-s", str(REALESRGAN_SCALE),
                        "-m", str(REALESRGAN_MODELS),
                        "-f", "png",
                    ],
                    capture_output=True,
                    timeout=REALESRGAN_TIMEOUT,
                )
        except subprocess.TimeoutExpired:
            raise RuntimeError("Real-ESRGAN timed out")
        except OSError as error:
            raise RuntimeError(
                f"Real-ESRGAN could not start: {error}"
            )

        # The tool can exit with 0 without writing a result
        if process.returncode != 0 or not target.is_file():
            raise RuntimeError("Real-ESRGAN could not process the image")

        with Image.open(target) as result:
            return result.convert("RGB")


def fsrcnn_upscale(image: Image.Image):
    rgb = np.array(image)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    with _ai_lock:
        model = get_ai_model()
        enhanced = model.upsample(bgr)

    return Image.fromarray(
        cv2.cvtColor(enhanced, cv2.COLOR_BGR2RGB)
    )


def fine_detail_mask(image: Image.Image, size):
    """Find thin, high-contrast strokes such as lettering."""
    gray = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)

    # Strokes are features narrower than the kernel
    kernel_size = max(5, round(min(image.size) / 90)) | 1
    kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (kernel_size, kernel_size),
    )

    strokes = np.maximum(
        cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel),
        cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel),
    ).astype(np.float32)

    mask = np.clip((strokes - 24) / 24, 0, 1)
    mask = cv2.dilate(
        mask,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)),
    )
    mask = cv2.GaussianBlur(mask, (0, 0), 1.0)
    mask = cv2.resize(mask, size, interpolation=cv2.INTER_CUBIC)

    return Image.fromarray(
        (np.clip(mask * 1.3, 0, 1) * 255).astype(np.uint8)
    )


def sharpen_lettering(original: Image.Image, enhanced: Image.Image):
    """Use the line-art model where the image has fine strokes."""
    lettering = realesrgan_upscale(original, REALESRGAN_LINE_MODEL)

    if lettering.size != enhanced.size:
        lettering = lettering.resize(
            enhanced.size,
            Image.Resampling.LANCZOS,
        )

    return Image.composite(
        lettering,
        enhanced,
        fine_detail_mask(original, enhanced.size),
    )


def ai_upscale(image: Image.Image, sharpen_text=False):
    image = image.convert("RGBA")

    # Limit large input images for memory and speed
    if image.width * image.height > MAX_AI_PIXELS:
        ratio = (
            MAX_AI_PIXELS / (image.width * image.height)
        ) ** 0.5

        image = image.resize(
            (
                max(1, int(image.width * ratio)),
                max(1, int(image.height * ratio)),
            ),
            Image.Resampling.LANCZOS,
        )

    # The export background is white, so flatten before upscaling
    original = Image.new("RGB", image.size, BACKGROUND_COLOR)
    original.paste(image, (0, 0), image.getchannel("A"))

    if realesrgan_available():
        engine = "realesrgan"
        result = realesrgan_upscale(original)

        if sharpen_text and realesrgan_available(REALESRGAN_LINE_MODEL):
            engine = "realesrgan+lettering"
            result = sharpen_lettering(original, result)
    else:
        engine = "fsrcnn"
        result = fsrcnn_upscale(original)

    return result.convert("RGBA"), engine


@app.post("/process")
async def process_image(
    file: UploadFile = File(...),
    filename: str = Form(...),
    width: int = Form(DEFAULT_WIDTH),
    height: int = Form(DEFAULT_HEIGHT),
    enhance: bool = Form(True),
    enhancement_level: str = Form("balanced"),
    sharpen_text: bool = Form(False),
):
    name = filename.strip()

    if name.lower().endswith(".webp"):
        name = name[:-5]

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise HTTPException(
            status_code=400,
            detail="Use English letters, numbers, - or _",
        )

    if not (200 <= width <= 3000 and 200 <= height <= 3000):
        raise HTTPException(
            status_code=400,
            detail="Dimensions must be between 200 and 3000 px",
        )

    if enhancement_level not in (
        *ENHANCEMENT_LEVELS.keys(),
        "ai",
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid enhancement level",
        )

    headers = {
        "Content-Disposition":
            f'attachment; filename="{name}.webp"'
    }

    if file.content_type not in {
        "image/jpeg",
        "image/png",
        "image/webp",
    }:
        raise HTTPException(
            status_code=400,
            detail="Unsupported image format",
        )

    try:
        data = await file.read(MAX_FILE_SIZE + 1)

        if len(data) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Maximum image size is 10 MB",
            )

        with Image.open(BytesIO(data)) as original:
            original.load()
            image = ImageOps.exif_transpose(
                original
            ).convert("RGBA")

        # Enhance image
        if enhance:
            if enhancement_level == "ai":
                try:
                    image, engine = await run_in_threadpool(
                        ai_upscale,
                        image,
                        sharpen_text,
                    )
                    headers["X-AI-Engine"] = engine
                except (cv2.error, RuntimeError) as error:
                    raise HTTPException(
                        status_code=503,
                        detail=f"AI enhancement failed: {error}",
                    )
            else:
                image = standard_enhance(
                    image,
                    enhancement_level,
                )

        # Resize to selected output dimensions
        product_size = (
            int(width * 0.90),
            int(height * 0.90),
        )

        image.thumbnail(
            product_size,
            Image.Resampling.LANCZOS,
        )

        # Create pure white background
        canvas = Image.new(
            "RGB",
            (width, height),
            BACKGROUND_COLOR,
        )

        x = (width - image.width) // 2
        y = (height - image.height) // 2

        canvas.paste(
            image,
            (x, y),
            image.getchannel("A"),
        )

        # Export as WebP
        output = BytesIO()

        canvas.save(
            output,
            format="WEBP",
            quality=WEBP_QUALITY,
            method=6,
        )

        output.seek(0)

        return StreamingResponse(
            output,
            media_type="image/webp",
            headers=headers,
        )

    except HTTPException:
        raise

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid image",
        )

    finally:
        await file.close()
