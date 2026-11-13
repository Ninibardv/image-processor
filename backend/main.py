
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
    ImageChops,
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
# 6, the slowest, takes seconds on a transparent image for files only
# about 5% smaller
WEBP_METHOD = 4
# Name sent by the interface: (Pillow format, media type, extension)
OUTPUT_FORMATS = {
    "webp": ("WEBP", "image/webp", ".webp"),
    "png": ("PNG", "image/png", ".png"),
}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_AI_PIXELS = 1_500_000
# AI Enhance makes the image this many times the size it is shown at.
# At 4 (Real-ESRGAN's scale) a photo is never shrunk below the size it
# is shown at, so small lettering and logos keep their detail; only
# pixels the export would throw away are skipped
AI_OVERSAMPLE = 4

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

# IS-Net cut-out model (rembg's isnet-general-use), downloaded by
# npm run setup: at 179 MB it is too big for git
BACKGROUND_MODEL_PATH = (
    Path(__file__).resolve().parent
    / "tools"
    / "background"
    / "isnet-general-use.onnx"
)
BACKGROUND_MODEL_SIDE = 1024
# Asked for by name: OpenCV versions differ in which of the model's
# many outputs a plain forward() returns
BACKGROUND_MODEL_OUTPUT = "output_image"
# Mask values at or below this count as background when cropping
BACKGROUND_CROP_THRESHOLD = 8
# On a plain backdrop, colour differences (0-255, per channel) that
# count as the same backdrop, and as clearly not the backdrop
BACKDROP_TOLERANCE = 18
BACKDROP_DIFFERENT = 40
# Share of the photo's edge that must be one colour to count as plain
BACKDROP_PLAIN_SHARE = 0.9
# Enclosed gaps smaller than this share of the product are filled
SMALL_HOLE_SHARE = 0.02

_ai_model = None
_text_model = None
_background_model = None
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


def background_available():
    return BACKGROUND_MODEL_PATH.is_file()


def background_mask(image: Image.Image):
    """How much of each pixel is product, as a mask the size of image."""
    global _background_model

    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    side = BACKGROUND_MODEL_SIDE
    blob = cv2.resize(rgb, (side, side), interpolation=cv2.INTER_AREA)

    # IS-Net expects values centred on 0
    blob = (blob - 0.5).transpose(2, 0, 1)[np.newaxis]

    with _ai_lock:
        if _background_model is None:
            _background_model = cv2.dnn.readNetFromONNX(
                str(BACKGROUND_MODEL_PATH)
            )

        _background_model.setInput(blob)
        prediction = _background_model.forward(
            BACKGROUND_MODEL_OUTPUT
        )[0, 0]

    low, high = float(prediction.min()), float(prediction.max())
    prediction = (prediction - low) / max(high - low, 1e-6)
    prediction = cv2.resize(
        prediction,
        image.size,
        interpolation=cv2.INTER_LINEAR,
    )

    return Image.fromarray(
        np.clip(prediction * 255 + 0.5, 0, 255).astype(np.uint8)
    )


def backdrop_color(rgb):
    """The photo's backdrop colour if its edge is one plain colour."""
    height, width = rgb.shape[:2]
    band = max(2, round(min(height, width) * 0.02))
    edge = np.concatenate([
        rgb[:band].reshape(-1, 3),
        rgb[-band:].reshape(-1, 3),
        rgb[:, :band].reshape(-1, 3),
        rgb[:, -band:].reshape(-1, 3),
    ])
    color = np.median(edge, axis=0)
    plain = np.abs(edge - color).max(axis=1) <= BACKDROP_TOLERANCE

    return color if plain.mean() >= BACKDROP_PLAIN_SHARE else None


def fill_product(rgb, model):
    """Make the model's cut-out solid where the colours show product.

    On packaging and printed boxes the model is often unsure: it makes
    printed text, logos or a dark side of the box partly transparent.
    On a plain backdrop, anything clearly not the backdrop colour that
    touches the product is product, and so are small enclosed gaps such
    as the inside of letters.
    """
    rgb = rgb.astype(np.int16)
    color = backdrop_color(rgb)

    if color is None:
        return model

    height, width = model.shape
    difference = np.abs(rgb - color).max(axis=2)
    sure = model > 128

    # Different colours that join up with what the model is sure about:
    # leaves out specks and anything not attached to the product
    count, labels = cv2.connectedComponents(
        ((difference > BACKDROP_DIFFERENT) | sure).astype(np.uint8),
        connectivity=8,
    )
    attached = np.zeros(count, dtype=bool)
    attached[np.unique(labels[sure])] = True
    attached[0] = False
    product = attached[labels]

    if not product.any():
        return model

    # Fill enclosed gaps, except large ones showing the backdrop, such
    # as the space inside a kettle handle
    count, gaps, stats, _ = cv2.connectedComponentsWithStats(
        (~product).astype(np.uint8),
        connectivity=4,
    )
    size = product.sum()

    for gap in range(1, count):
        left, top, gap_width, gap_height, area = stats[gap]

        if (
            left == 0
            or top == 0
            or left + gap_width == width
            or top + gap_height == height
        ):
            continue

        region = gaps == gap
        backdrop = (
            difference[region] <= BACKDROP_TOLERANCE
        ).mean() > BACKDROP_PLAIN_SHARE

        if (
            area < size * SMALL_HOLE_SHARE
            or not backdrop
            or model[region].mean() > 128
        ):
            product[region] = True

    # A soft outline from how far each edge pixel is from the backdrop
    inside = cv2.erode(
        product.astype(np.uint8),
        np.ones((5, 5), dtype=np.uint8),
    ).astype(bool)
    soft = np.clip(
        (difference - BACKDROP_TOLERANCE * 0.5)
        / (BACKDROP_DIFFERENT - BACKDROP_TOLERANCE * 0.5),
        0,
        1,
    )
    solid = np.where(inside, 1.0, np.where(product, soft, 0.0))

    return np.maximum(model, (solid * 255).round().astype(np.uint8))


def cut_out(image: Image.Image):
    """Mask for image's product, also keeping any existing transparency,
    and the typical colour of the background it removes."""
    alpha = image.getchannel("A")

    # The model was trained on opaque photos
    flat = Image.new("RGB", image.size, BACKGROUND_COLOR)
    flat.paste(image, (0, 0), alpha)

    model = np.asarray(background_mask(flat))
    mask = ImageChops.darker(
        Image.fromarray(fill_product(np.asarray(flat), model)),
        alpha,
    )
    background = (
        np.asarray(mask) <= BACKGROUND_CROP_THRESHOLD
    )
    color = (
        np.median(np.asarray(flat)[background], axis=0)
        if background.any()
        else None
    )

    return mask, color


def remove_fringe(image: Image.Image, color):
    """Take the old background colour out of the soft edges, which
    would otherwise show as a light or dark rim."""
    data = np.asarray(image, dtype=np.float32).copy()
    alpha = data[..., 3:] / 255
    edge = (alpha > 0.02) & (alpha < 1)

    # Each edge pixel is product * alpha + background * (1 - alpha)
    product = (
        data[..., :3] - (1 - alpha) * color
    ) / np.maximum(alpha, 1e-3)

    data[..., :3] = np.where(
        edge,
        np.clip(product, 0, 255),
        data[..., :3],
    )

    return Image.fromarray(data.round().astype(np.uint8), "RGBA")


def product_box(mask: Image.Image):
    """Bounding box of the product in a cut-out mask, or None."""
    return mask.point(
        lambda value: 255 if value > BACKGROUND_CROP_THRESHOLD else 0
    ).getbbox()


def ai_upscale(image: Image.Image, sharpen_text=False, fit=None):
    """fit: the size the result will be shown at, if known."""
    image = image.convert("RGBA")

    # Real-ESRGAN always upscales 4x, and its time grows with the
    # input's pixels: shrink first so the result is only as big as needed
    if fit is not None and realesrgan_available():
        ratio = (
            min(fit[0] / image.width, fit[1] / image.height)
            * AI_OVERSAMPLE
            / REALESRGAN_SCALE
        )

        if ratio < 1:
            image = image.resize(
                (
                    max(1, round(image.width * ratio)),
                    max(1, round(image.height * ratio)),
                ),
                Image.Resampling.LANCZOS,
            )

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
        "remove_background": background_available(),
    }


@app.post("/process")
async def process_image(
    file: UploadFile = File(...),
    filename: str = Form(...),
    width: int = Form(DEFAULT_WIDTH),
    height: int = Form(DEFAULT_HEIGHT),
    enhance: bool = Form(True),
    enhancement_level: str = Form("balanced"),
    output_format: str = Form("webp"),
    sharpen_text: bool = Form(False),
    remove_background: bool = Form(False),
):
    name = filename.strip()

    for _, _, extension in OUTPUT_FORMATS.values():
        if name.lower().endswith(extension):
            name = name[: -len(extension)]
            break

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

    if output_format not in OUTPUT_FORMATS:
        raise HTTPException(
            status_code=400,
            detail="Output format must be webp or png",
        )

    save_format, media_type, extension = OUTPUT_FORMATS[output_format]

    if remove_background and not background_available():
        raise HTTPException(
            status_code=503,
            detail=(
                "Background removal isn't installed. "
                "Run npm run setup while online."
            ),
        )

    headers = {
        "Content-Disposition":
            f'attachment; filename="{name}{extension}"'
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

        # Find the product before enhancing, so the mask matches
        # the original photo
        cutout = None

        if remove_background:
            try:
                cutout, background = await run_in_threadpool(cut_out, image)
            except cv2.error as error:
                raise HTTPException(
                    status_code=503,
                    detail=f"Background removal failed: {error}",
                )

            box = product_box(cutout)

            if box is None:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "No product found to cut out. Turn off "
                        "Remove background and try again."
                    ),
                )

            # Enhance only the product, with a little room for the
            # soft edge: much less work for AI Enhance
            margin = max(2, round(max(image.size) * 0.02))
            box = (
                max(0, box[0] - margin),
                max(0, box[1] - margin),
                min(image.width, box[2] + margin),
                min(image.height, box[3] + margin),
            )
            image = image.crop(box)
            cutout = cutout.crop(box)

        product_size = (
            int(width * 0.90),
            int(height * 0.90),
        )

        # Enhance image
        if enhance:
            if enhancement_level == "ai":
                try:
                    image, engine = await run_in_threadpool(
                        ai_upscale,
                        image,
                        sharpen_text,
                        product_size,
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

        if cutout is not None:
            # AI Enhance changes the size, so scale the mask to match
            image.putalpha(
                cutout.resize(image.size, Image.Resampling.LANCZOS)
            )

            # Fit the product itself, not the margin around it
            box = product_box(image.getchannel("A"))

            if box is not None:
                image = image.crop(box)

            if background is not None:
                image = remove_fringe(image, background)

        # Resize to selected output dimensions
        image.thumbnail(
            product_size,
            Image.Resampling.LANCZOS,
        )

        x = (width - image.width) // 2
        y = (height - image.height) // 2

        if cutout is not None:
            # Transparent background. A plain paste copies the alpha
            # channel; pasting with a mask would apply it twice
            canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            canvas.paste(image, (x, y))
        else:
            # Create pure white background
            canvas = Image.new(
                "RGB",
                (width, height),
                BACKGROUND_COLOR,
            )

            canvas.paste(
                image,
                (x, y),
                image.getchannel("A"),
            )

        # Export as WebP or PNG
        output = BytesIO()

        if save_format == "WEBP":
            canvas.save(
                output,
                format="WEBP",
                quality=WEBP_QUALITY,
                method=WEBP_METHOD,
            )
        else:
            canvas.save(output, format="PNG")

        output.seek(0)

        return StreamingResponse(
            output,
            media_type=media_type,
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
