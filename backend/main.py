
from io import BytesIO
from pathlib import Path
from threading import Lock
import logging
import os
import re
import subprocess
import tempfile

import cv2
import numpy as np

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from PIL import (
    Image,
    ImageOps,
    ImageEnhance,
    ImageFilter,
    UnidentifiedImageError,
)

app = FastAPI(title="Image Studio API")

# Shows up in the uvicorn console output
logger = logging.getLogger("uvicorn.error")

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
REALESRGAN_BIN = REALESRGAN_DIR / (
    "realesrgan-ncnn-vulkan.exe" if os.name == "nt"
    else "realesrgan-ncnn-vulkan"
)
REALESRGAN_MODELS = REALESRGAN_DIR / "models"
REALESRGAN_MODEL = "realesrgan-x4plus"
# Draws thin strokes cleanly but flattens surfaces, so it is only
# used inside detected text
REALESRGAN_LINE_MODEL = "realesrgan-x4plus-anime"
REALESRGAN_SCALE = 4
REALESRGAN_TIMEOUT = 300

# PP-OCRv3 text detector from the OpenCV model zoo
TEXT_MODEL_PATH = (
    Path(__file__).resolve().parent
    / "models"
    / "text_detection_en_ppocrv3_2023may.onnx"
)
TEXT_DETECT_SIDE = 1920
TEXT_MIN_CONFIDENCE = 0.6

_ai_model = None
_text_model = None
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
                    # Packaged Windows app: no black console window
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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


def detect_text(image: Image.Image):
    """Return a quadrilateral for each piece of text found."""
    global _text_model

    bgr = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)

    # The network needs sides that are multiples of 32
    ratio = TEXT_DETECT_SIDE / max(image.size)
    size = (
        max(32, round(image.width * ratio / 32) * 32),
        max(32, round(image.height * ratio / 32) * 32),
    )

    with _ai_lock:
        if _text_model is None:
            model = cv2.dnn.TextDetectionModel_DB(str(TEXT_MODEL_PATH))
            model.setBinaryThreshold(0.3)
            model.setPolygonThreshold(0.5)
            model.setMaxCandidates(200)
            model.setUnclipRatio(2.0)
            _text_model = model

        _text_model.setInputParams(
            1 / 255.0,
            size,
            (122.67891434, 116.66876762, 104.00698793),
            True,
        )

        boxes, confidences = _text_model.detect(bgr)

    return [
        np.array(box, dtype=np.int32)
        for box, confidence in zip(boxes, confidences)
        if confidence >= TEXT_MIN_CONFIDENCE
    ]


def text_mask(size, boxes):
    """Soft mask covering the detected text with a small margin."""
    mask = np.zeros((size[1], size[0]), dtype=np.uint8)
    cv2.fillPoly(mask, boxes, 255)

    # Margin and feather scale with the lettering height
    heights = [
        min(cv2.minAreaRect(box)[1])
        for box in boxes
    ]
    margin = max(3, round(float(np.median(heights)) * 0.15))

    mask = cv2.dilate(
        mask,
        cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE,
            (margin * 2 + 1, margin * 2 + 1),
        ),
    )
    mask = cv2.GaussianBlur(mask, (0, 0), margin / 2)

    return Image.fromarray(mask)


def sharpen_lettering(original: Image.Image, enhanced: Image.Image):
    """Redraw detected text with the line-art model."""
    boxes = detect_text(enhanced)

    if not boxes:
        return enhanced, False

    lettering = realesrgan_upscale(original, REALESRGAN_LINE_MODEL)

    if lettering.size != enhanced.size:
        lettering = lettering.resize(
            enhanced.size,
            Image.Resampling.LANCZOS,
        )

    return Image.composite(
        lettering,
        enhanced,
        text_mask(enhanced.size, boxes),
    ), True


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

    result = None

    if realesrgan_available():
        try:
            result = realesrgan_upscale(original)
        except RuntimeError as error:
            # e.g. no Vulkan graphics driver: use the built-in model
            logger.warning("Real-ESRGAN failed, using FSRCNN: %s", error)

    if result is None:
        engine = "fsrcnn"
        result = fsrcnn_upscale(original)
    else:
        engine = "realesrgan"

        if (
            sharpen_text
            and TEXT_MODEL_PATH.is_file()
            and realesrgan_available(REALESRGAN_LINE_MODEL)
        ):
            result, found = sharpen_lettering(original, result)

            if found:
                engine = "realesrgan+lettering"

    return result.convert("RGBA"), engine


@app.get("/status")
def status():
    """Which engines AI Enhance can use on this computer."""
    return {
        "realesrgan": realesrgan_available(),
        "sharpen_text": (
            TEXT_MODEL_PATH.is_file()
            and realesrgan_available(REALESRGAN_LINE_MODEL)
        ),
    }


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
