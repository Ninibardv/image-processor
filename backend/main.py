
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

class StripApiPrefix:
    """Serve /api/process as /process.

    The Vite dev proxy and the desktop app remove /api before a request
    gets here; Vercel passes the public path on unchanged.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]

            if path == "/api" or path.startswith("/api/"):
                scope = {**scope, "path": path[len("/api"):] or "/"}

        await self.app(scope, receive, send)


app = FastAPI(title="Image Studio API")
app.add_middleware(StripApiPrefix)

# Shows up in the uvicorn console output
logger = logging.getLogger("uvicorn.error")

DEFAULT_WIDTH = 3000
DEFAULT_HEIGHT = 3000
BACKGROUND_COLOR = "#FFFFFF"
WEBP_QUALITY = 92
# 6, the slowest, takes seconds on a transparent image for files only
# about 5% smaller
WEBP_METHOD = 4
# Vercel (which sets VERCEL=1) refuses requests over 4.5 MB, so the
# interface shrinks bigger photos to this before uploading. Leaves room
# for the form fields. No limit when running locally
MAX_UPLOAD_BYTES = 4_000_000 if os.environ.get("VERCEL") else None
# Name sent by the interface: (Pillow format, media type, extension)
OUTPUT_FORMATS = {
    "webp": ("WEBP", "image/webp", ".webp"),
    "png": ("PNG", "image/png", ".png"),
}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_AI_PIXELS = 1_500_000

Image.MAX_IMAGE_PIXELS = 40_000_000

MODEL_PATH = (
    Path(__file__).resolve().parent
    / "models"
    / "FSRCNN_x2.pb"
)

# Real-ESRGAN's light general model (realesr-general-x4v3) as ONNX. It
# runs on the processor in seconds, so AI Enhance stays 4× where the
# full Real-ESRGAN can't run: on Vercel, which has no graphics card, or
# on a computer without a Vulkan driver
LIGHT_MODEL_PATH = (
    Path(__file__).resolve().parent
    / "models"
    / "realesr-general-x4v3.onnx"
)
LIGHT_SCALE = 4
# Big photos go through in tiles: a whole 1224 px photo would need
# gigabytes of memory. Each tile sees this many extra pixels around it,
# so the seams don't show
LIGHT_TILE = 256
LIGHT_TILE_PAD = 24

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
# The second text search looks at tiles enlarged this much, overlapping by
# this many pixels of the photo so a short label is whole in one of them
TEXT_DETECT_ZOOM = 2
TEXT_DETECT_OVERLAP = 256
# Tiles whose darkest and brightest pixels differ by less than this are
# skipped: even faint lettering stands out more than photo noise
TEXT_TILE_FLAT = 16
TEXT_MIN_CONFIDENCE = 0.6
# Text shorter than this in the original photo (px) is too small for the
# line model, which invents letter shapes there
SMALL_TEXT_HEIGHT = 12
# OpenCV model zoo's English CRNN text reader (digits and a-z). It checks
# that the AI didn't invent letters: see sharpen_lettering
TEXT_READER_PATH = (
    Path(__file__).resolve().parent
    / "models"
    / "text_recognition_CRNN_EN_2023feb_fp16.onnx"
)
TEXT_READER_CHARS = "0123456789abcdefghijklmnopqrstuvwxyz"
TEXT_READER_SIZE = (100, 32)
# Readings shorter than this can't be checked
TEXT_READ_MIN_LENGTH = 3
# Text longer than this many times its height is read in pieces about
# TEXT_READ_PIECE_ASPECT long: squeezed whole into the reader's 100 x 32
# input it reads as nonsense
TEXT_READ_MAX_ASPECT = 6
TEXT_READ_PIECE_ASPECT = 4
# Two readings may differ by one character per this many and still say
# the same (the reader misreads the odd letter of a long line); a short
# word must read exactly the same: "Stop" drawn as "Slop" is wrong
TEXT_READ_CHARS_PER_MISREAD = 6
# Text at least this tall in the original (px) reads easily: a box this
# big OCR can't read isn't text, and Real-ESRGAN's version of a word of
# four or more letters may differ by one more misread (OCR read a YATO
# logo "yarc" in the photo and "yatc" in the AI's crisp version)
TEXT_READABLE_HEIGHT = 20
# A detected box thinner than this (px in the original) isn't text
TEXT_MIN_HEIGHT = 3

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
# A part this share of the photo that clearly differs from the backdrop
# is product even where the model missed it, e.g. one item of a set
SEPARATE_PART_SHARE = 0.005
# Enclosed gaps, such as white letters printed on a box, are filled when
# smaller than the first share of the photo and not clearly backdrop to
# the model, or than the second where the model leans towards product.
# Larger ones, such as the inside of a glass or a handle, keep the
# model's verdict
SMALL_HOLE_SHARE = 0.002
LETTER_HOLE_SHARE = 0.01
# Gaps smaller than this share, such as the inside of letters, are filled
# whatever the model says; a small gap the model scores below
# SURE_BACKDROP is the backdrop showing through, such as under a saw's
# base plate
TINY_HOLE_SHARE = 0.00025
SURE_BACKDROP = 32
BACKDROP_MOSTLY_SHARE = 0.6
# The model's cut-out edge fades over several pixels and looks blurry:
# how much steeper it is made, and how far either side of the outline
EDGE_STEEPNESS = 3
EDGE_BAND = 5
# Opacity this low (0-255) is invisible on white but shows as a haze on
# dark backgrounds: made fully transparent
FAINT_ALPHA = 6
# How far outside 0-255 remove_fringe's estimate may land (photo noise)
# before the pixel counts as holding no background
FRINGE_TOLERANCE = 32
# How far (in pixels) remove_fringe looks for the solid product's colour
FRINGE_REACH = 3
# remove_fringe works out alpha from colour this many pixels in from the
# cut-out's outline, where the product stands out from the backdrop by
# at least REFINE_CONTRAST (colour distance)
REFINE_BAND = 6
REFINE_CONTRAST = 60

_ai_model = None
_text_model = None
_light_model = None
_text_reader = None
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


def light_available():
    return LIGHT_MODEL_PATH.is_file()


def get_light_model():
    global _light_model

    if _light_model is None:
        _light_model = cv2.dnn.readNetFromONNX(str(LIGHT_MODEL_PATH))

    return _light_model


def light_upscale(image: Image.Image):
    """Enlarge 4× with the light model, tile by tile."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    height, width = rgb.shape[:2]
    scale = LIGHT_SCALE
    result = np.empty((height * scale, width * scale, 3), np.float32)

    with _ai_lock:
        net = get_light_model()

        for top in range(0, height, LIGHT_TILE):
            for left in range(0, width, LIGHT_TILE):
                bottom = min(height, top + LIGHT_TILE)
                right = min(width, left + LIGHT_TILE)
                # The tile plus the padding around it, within the photo
                y0 = max(0, top - LIGHT_TILE_PAD)
                x0 = max(0, left - LIGHT_TILE_PAD)
                y1 = min(height, bottom + LIGHT_TILE_PAD)
                x1 = min(width, right + LIGHT_TILE_PAD)

                net.setInput(rgb[y0:y1, x0:x1].transpose(2, 0, 1)[None])
                tile = net.forward()[0].transpose(1, 2, 0)

                # Keep only the tile itself, not its padding
                y = (top - y0) * scale
                x = (left - x0) * scale
                result[
                    top * scale:bottom * scale,
                    left * scale:right * scale,
                ] = tile[
                    y:y + (bottom - top) * scale,
                    x:x + (right - left) * scale,
                ]

    return Image.fromarray(
        (np.clip(result, 0, 1) * 255 + 0.5).astype(np.uint8)
    )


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


def detect_boxes(image: Image.Image, size):
    """Text boxes the detector finds in image, run at size, with their
    confidence."""
    global _text_model

    bgr = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2BGR)

    with _ai_lock:
        if _text_model is None:
            model = cv2.dnn.TextDetectionModel_DB(str(TEXT_MODEL_PATH))
            model.setBinaryThreshold(0.3)
            model.setPolygonThreshold(0.5)
            model.setMaxCandidates(500)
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
        (np.array(box, dtype=np.float32), confidence)
        for box, confidence in zip(boxes, confidences)
        if confidence >= TEXT_MIN_CONFIDENCE
    ]


def multiple_of_32(value):
    # The network needs sides that are multiples of 32
    return max(32, round(value / 32) * 32)


def detect_text(image: Image.Image):
    """Return a quadrilateral for each piece of text found.

    Two passes: the whole photo shrunk to TEXT_DETECT_SIDE, which keeps
    big logos in one piece, and tiles enlarged TEXT_DETECT_ZOOM times,
    which finds small faint lettering the first pass misses (mode labels
    on a Midea panel, whose letters the AI then invented unchecked)."""
    ratio = TEXT_DETECT_SIDE / max(image.size)
    found = [
        (box / np.float32([
            multiple_of_32(image.width * ratio) / image.width,
            multiple_of_32(image.height * ratio) / image.height,
        ]))
        for box, _ in detect_boxes(
            image,
            (
                multiple_of_32(image.width * ratio),
                multiple_of_32(image.height * ratio),
            ),
        )
    ]

    zoom = TEXT_DETECT_ZOOM
    tile = TEXT_DETECT_SIDE // zoom
    step = tile - TEXT_DETECT_OVERLAP
    gray = np.asarray(image.convert("L"), dtype=np.float32)
    small = []

    for top in range(0, max(1, image.height - TEXT_DETECT_OVERLAP), step):
        for left in range(0, max(1, image.width - TEXT_DETECT_OVERLAP), step):
            # A flat tile, such as plain backdrop, holds no text
            if np.ptp(gray[top:top + tile, left:left + tile]) < TEXT_TILE_FLAT:
                continue

            crop = image.crop((
                left,
                top,
                min(image.width, left + tile),
                min(image.height, top + tile),
            ))
            size = (
                multiple_of_32(crop.width * zoom),
                multiple_of_32(crop.height * zoom),
            )
            enlarged = crop.resize(size, Image.Resampling.LANCZOS)
            scale = np.float32([crop.width / size[0], crop.height / size[1]])

            for box, confidence in detect_boxes(enlarged, size):
                small.append(
                    (box * scale + np.float32([left, top]), confidence)
                )

    # Small text the whole-photo pass missed, each piece once (tiles
    # overlap): a box mostly inside one already kept is the same text
    def rect(box):
        x, y, width, height = cv2.boundingRect(np.int32(box))
        return x, y, x + width, y + height

    def mostly_inside(box, others):
        x0, y0, x1, y1 = rect(box)
        area = max(1, (x1 - x0) * (y1 - y0))

        for other in others:
            ox0, oy0, ox1, oy1 = rect(other)
            overlap = (
                max(0, min(x1, ox1) - max(x0, ox0))
                * max(0, min(y1, oy1) - max(y0, oy0))
            )

            if overlap >= area * 0.5:
                return True

        return False

    for box, _ in sorted(small, key=lambda item: -item[1]):
        if not mostly_inside(box, found):
            found.append(box)

    return [np.round(box).astype(np.int32) for box in found]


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


def text_reader_available():
    return TEXT_READER_PATH.is_file()


def read_text(gray: np.ndarray, box, confidence=False):
    """What OCR reads in one detected box of a grayscale image, and with
    confidence=True how sure it is of those characters (0-1)."""
    global _text_reader

    width, height = TEXT_READER_SIZE
    # Detected boxes run bottom-left, top-left, top-right, bottom-right
    target = np.float32(
        [[0, height - 1], [0, 0], [width - 1, 0], [width - 1, height - 1]]
    )
    transform = cv2.getPerspectiveTransform(
        np.float32(box).reshape(4, 2), target
    )
    crop = cv2.warpPerspective(gray, transform, (width, height))
    blob = cv2.dnn.blobFromImage(
        crop, size=TEXT_READER_SIZE, mean=127.5, scalefactor=1 / 127.5
    )

    with _ai_lock:
        if _text_reader is None:
            _text_reader = cv2.dnn.readNetFromONNX(str(TEXT_READER_PATH))

        _text_reader.setInput(blob)
        scores = _text_reader.forward()

    # CTC: 0 is "no character", repeats in a row are one character
    scores = scores[:, 0, :]
    best = scores.argmax(axis=1)
    text, previous = [], 0

    for index in best:
        if index and index != previous:
            text.append(TEXT_READER_CHARS[index - 1])
        previous = index

    if not confidence:
        return "".join(text)

    chances = np.exp(scores - scores.max(axis=1, keepdims=True))
    chances = chances.max(axis=1) / chances.sum(axis=1)
    characters = best != 0

    return "".join(text), float(chances[characters].mean()) if characters.any() else 0.0


def same_reading(first: str, second: str, extra=0):
    """Whether two OCR readings say the same, allowing for misreads, and
    extra more in a word of four or more letters."""
    rows, columns = len(first) + 1, len(second) + 1
    distance = list(range(columns))

    for row in range(1, rows):
        previous, distance[0] = distance[0], row

        for column in range(1, columns):
            current = distance[column]
            distance[column] = min(
                distance[column] + 1,
                distance[column - 1] + 1,
                previous + (first[row - 1] != second[column - 1]),
            )
            previous = current

    longest = max(len(first), len(second))
    allowed = (longest - 1) // TEXT_READ_CHARS_PER_MISREAD

    if longest >= 4:
        allowed += extra

    return distance[-1] <= allowed


def best_reading(gray: np.ndarray, box):
    """The reading of a box the right way round, and the box turned that
    way. Text runs along a box's long side, upright or upside down (up a
    screwdriver handle it would read sideways otherwise): of those, the
    reading OCR is surest of. A squarish box is tried all four ways."""
    points = np.asarray(box, dtype=np.float32).reshape(4, 2)
    turns = []

    for turn in range(4):
        turned = np.roll(points, turn, axis=0)
        # Turned boxes run bottom-left, top-left, top-right, bottom-right
        across = np.linalg.norm(turned[2] - turned[1])
        up = np.linalg.norm(turned[1] - turned[0])

        if across >= up * 0.8:
            turns.append(turned)

    readings = [(read_text(gray, turned, confidence=True), turned) for turned in turns]
    (text, _), turned = max(readings, key=lambda reading: reading[0][1])
    return text, turned


def reading_pieces(box):
    """The box, or for a long line, pieces of it along its length."""
    points = np.asarray(box, dtype=np.float32).reshape(4, 2)
    first = np.linalg.norm(points[1] - points[0])
    second = np.linalg.norm(points[2] - points[1])
    short, long = sorted((first, second))

    if short < 1 or long / short <= TEXT_READ_MAX_ASPECT:
        return [points]

    count = round(long / short / TEXT_READ_PIECE_ASPECT)
    pieces = []

    for index in range(count):
        start, end = index / count, (index + 1) / count

        if second >= first:
            # Long sides run 0 -> 3 and 1 -> 2
            pieces.append(np.float32([
                points[0] + (points[3] - points[0]) * start,
                points[1] + (points[2] - points[1]) * start,
                points[1] + (points[2] - points[1]) * end,
                points[0] + (points[3] - points[0]) * end,
            ]))
        else:
            # Long sides run 0 -> 1 and 3 -> 2
            pieces.append(np.float32([
                points[0] + (points[1] - points[0]) * start,
                points[0] + (points[1] - points[0]) * end,
                points[3] + (points[2] - points[3]) * end,
                points[3] + (points[2] - points[3]) * start,
            ]))

    return pieces


def sharpen_lettering(original: Image.Image, enhanced: Image.Image):
    """Make sure the AI didn't invent letters, and redraw large text
    crisply where that is safe. Returns the image and whether any text
    was replaced.

    On a soft photo the AI draws crisp letters that aren't there
    ("Panasonic" came out "Panaoonio", "TIME" on a Midea panel "OIUW").
    OCR reads each piece of text in the original and in the AI's version:
    if they say the same, the AI's crisp version stays, or for large text
    the line model's, when that reads the same too. Otherwise, or when
    the text is too small to read, it comes from the original, enlarged:
    soft, but right."""
    boxes = detect_text(enhanced)

    if not boxes or not text_reader_available():
        return enhanced, False

    scale = enhanced.width / original.width
    faithful = original.resize(
        enhanced.size,
        Image.Resampling.LANCZOS,
    ).filter(
        ImageFilter.UnsharpMask(
            radius=max(1.0, scale * 0.5),
            percent=60,
            threshold=3,
        )
    )

    def gray(image):
        return cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)

    faithful_gray, enhanced_gray = gray(faithful), gray(enhanced)
    line = line_gray = None
    redrawn, restored = [], []

    for box in boxes:
        height = min(cv2.minAreaRect(box)[1]) / scale

        if height < TEXT_MIN_HEIGHT:
            continue

        # What the original says, piece by piece, read the right way round
        readings = [best_reading(faithful_gray, piece) for piece in reading_pieces(box)]

        if any(len(text) < TEXT_READ_MIN_LENGTH for text, _ in readings):
            # Too small to read: no telling whether the AI got it right.
            # Something big that doesn't read isn't text at all
            if height < TEXT_READABLE_HEIGHT:
                restored.append(box)

            continue

        def reads_right(image_gray, extra=0):
            return all(
                same_reading(read_text(image_gray, turned), text, extra)
                for text, turned in readings
            )

        if (
            height >= SMALL_TEXT_HEIGHT
            and realesrgan_available(REALESRGAN_LINE_MODEL)
        ):
            if line is None:
                line = realesrgan_upscale(original, REALESRGAN_LINE_MODEL)

                if line.size != enhanced.size:
                    line = line.resize(enhanced.size, Image.Resampling.LANCZOS)

                line_gray = gray(line)

            if reads_right(line_gray):
                redrawn.append(box)
                continue

        if not reads_right(
            enhanced_gray, 1 if height >= TEXT_READABLE_HEIGHT else 0
        ):
            restored.append(box)

    if redrawn:
        enhanced = Image.composite(
            line, enhanced, text_mask(enhanced.size, redrawn)
        )

    if restored:
        enhanced = Image.composite(
            faithful, enhanced, text_mask(enhanced.size, restored)
        )

    return enhanced, bool(redrawn or restored)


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


def fill_product(rgb, model, lettering=None):
    """Make the model's cut-out solid where the colours show product.
    lettering marks where the text detector found text, if known.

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

    # Different colours that join up with what the model is sure about,
    # or that are big enough to be an item of their own the model
    # missed, such as one piece of a set: leaves out specks
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        ((difference > BACKDROP_DIFFERENT) | sure).astype(np.uint8),
        connectivity=8,
    )
    attached = np.zeros(count, dtype=bool)
    attached[np.unique(labels[sure])] = True
    attached |= (
        stats[:, cv2.CC_STAT_AREA] >= height * width * SEPARATE_PART_SHARE
    )
    attached[0] = False
    product = attached[labels]

    if not product.any():
        return model

    # Fill enclosed gaps, except those showing the backdrop that the model
    # sees as background, such as the space inside a handle
    count, gaps, stats, _ = cv2.connectedComponentsWithStats(
        (~product).astype(np.uint8),
        connectivity=4,
    )
    tiny = height * width * TINY_HOLE_SHARE
    small = height * width * SMALL_HOLE_SHARE
    letter = height * width * LETTER_HOLE_SHARE
    outside = np.zeros(count, dtype=bool)

    for gap in range(1, count):
        left, top, gap_width, gap_height, area = stats[gap]

        if (
            left == 0
            or top == 0
            or left + gap_width == width
            or top + gap_height == height
        ):
            outside[gap] = True
            continue

        region = gaps == gap
        verdict = model[region].mean()
        # In a JPEG the backdrop seen through a small gap has a greyish
        # edge: mostly backdrop colour is enough where the model is sure
        share = (difference[region] <= BACKDROP_TOLERANCE).mean()
        backdrop = share > BACKDROP_PLAIN_SHARE or (
            share > BACKDROP_MOSTLY_SHARE and verdict <= SURE_BACKDROP
        )

        # White lettering on a box looks just like the backdrop showing
        # through a gap, and the model may see it as background too
        printed = lettering is not None and lettering[region].mean() > 0.5

        if (
            area < tiny
            or not backdrop
            or (area < small and (verdict > SURE_BACKDROP or printed))
            or (area < letter and (verdict > 64 or printed))
        ):
            product[region] = True

    # Outside the product, the model's soft edge reaches a few pixels into
    # the backdrop: a faint ring of backdrop colour around the cut-out.
    # Where the backdrop shows outside, nothing is product
    model = np.where(
        outside[gaps] & (difference <= BACKDROP_TOLERANCE), 0, model
    ).astype(np.uint8)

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

    # Worked out per pixel of the original photo, the outline would show
    # as steps once the photo is enlarged
    solid = cv2.GaussianBlur(solid.astype(np.float32), (0, 0), 0.8)

    return np.maximum(model, (solid * 255).round().astype(np.uint8))


def cut_out(image: Image.Image):
    """Mask for image's product, also keeping any existing transparency,
    and the typical colour of the background it removes."""
    alpha = image.getchannel("A")

    # The model was trained on opaque photos
    flat = Image.new("RGB", image.size, BACKGROUND_COLOR)
    flat.paste(image, (0, 0), alpha)

    model = np.asarray(background_mask(flat))
    lettering = None

    if TEXT_MODEL_PATH.is_file():
        lettering = np.zeros(model.shape, dtype=np.uint8)
        cv2.fillPoly(lettering, detect_text(flat), 1)
        lettering = lettering.astype(bool)

    mask = ImageChops.darker(
        Image.fromarray(fill_product(np.asarray(flat), model, lettering)),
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
    """Clean the cut-out's edge against the plain backdrop it was
    photographed on: background pixels the cut-out kept become
    see-through, and the old background colour comes out of the soft
    edge pixels, so neither a light nor a dark rim shows."""
    data = np.asarray(image, dtype=np.float32).copy()
    observed = data[..., :3]
    alpha = data[..., 3] / 255
    color = np.asarray(color, dtype=np.float32)

    # The solid product's colour near each pixel, taken from a little
    # inside its edge so that background pixels the cut-out kept along
    # the outline don't count as product
    reach = np.ones((2 * FRINGE_REACH + 1,) * 2, dtype=np.uint8)
    inside = cv2.erode((alpha >= 0.95).astype(np.uint8), reach)
    inside = inside.astype(np.float32)
    weight = cv2.GaussianBlur(inside, (0, 0), 2 * FRINGE_REACH)
    nearby = cv2.GaussianBlur(
        observed * inside[..., None], (0, 0), 2 * FRINGE_REACH
    ) / np.maximum(weight, 1e-6)[..., None]
    has_nearby = weight > 0.02

    # A small photo enlarged many times leaves the cut-out's outline a
    # few pixels outside the product, keeping whitish background pixels
    # nearly opaque: a white rim. Near the outline, how much of a pixel
    # is product follows from its colour, between the backdrop and the
    # product's colour next to it; the cut-out can only lose alpha there
    band = np.ones((2 * REFINE_BAND + 1,) * 2, dtype=np.uint8)
    outline = (alpha > 0) & (
        cv2.erode((alpha >= 0.5).astype(np.uint8), band) == 0
    )
    towards = nearby - color
    contrast = np.linalg.norm(towards, axis=-1)
    coverage = np.clip(
        ((observed - color) * towards).sum(axis=-1)
        / np.maximum(contrast**2, 1e-6),
        0,
        1,
    )
    refine = outline & has_nearby & (contrast >= REFINE_CONTRAST)
    alpha = np.where(refine, np.minimum(alpha, coverage), alpha)

    # Each edge pixel is product * alpha + background * (1 - alpha)
    a = alpha[..., None]
    edge = (a > 0.02) & (a < 1)
    product = (observed - (1 - a) * color) / np.maximum(a, 1e-3)

    # Where the cut-out's alpha is a little too low, taking background
    # out overshoots past the product's own colour, to black on a dark
    # product: a dark outline once tighten_edges makes the edge solid.
    # So the result stays between the pixel as photographed and the
    # colour of the solid product right next to it
    product = np.where(
        has_nearby[..., None],
        np.clip(
            product,
            np.minimum(observed, nearby),
            np.maximum(observed, nearby),
        ),
        product,
    )

    # With no solid product nearby, a result far outside 0-255 means the
    # pixel holds no background at all: it keeps its colour
    mixed = np.all(
        (product > -FRINGE_TOLERANCE) & (product < 255 + FRINGE_TOLERANCE),
        axis=-1,
        keepdims=True,
    )

    data[..., :3] = np.where(
        edge & mixed,
        np.clip(product, 0, 255),
        observed,
    )
    data[..., 3] = alpha * 255

    return Image.fromarray(data.round().astype(np.uint8), "RGBA")


def tighten_edges(image: Image.Image):
    """Make the cut-out's outline crisp, leaving see-through parts
    inside the product, such as glass, as they are."""
    data = np.asarray(image).copy()
    alpha = data[..., 3].astype(np.float32) / 255

    solid = (alpha > 0.5).astype(np.uint8)
    kernel = np.ones((EDGE_BAND * 2 + 1,) * 2, dtype=np.uint8)
    outline = cv2.dilate(solid, kernel) != cv2.erode(solid, kernel)

    steeper = np.clip((alpha - 0.5) * EDGE_STEEPNESS + 0.5, 0, 1)
    alpha = np.where(outline, steeper, alpha)
    alpha = (alpha * 255).round().astype(np.uint8)
    alpha[alpha <= FAINT_ALPHA] = 0
    data[..., 3] = alpha

    return Image.fromarray(data, "RGBA")


def content_box(image: Image.Image):
    """Bounding box of what isn't plain backdrop in an opaque photo, or
    None when the backdrop isn't plain or there is nothing else."""
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 255:
        return None

    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    color = backdrop_color(rgb)

    if color is None:
        return None

    content = (np.abs(rgb - color).max(axis=2) > BACKDROP_TOLERANCE / 2)
    # Leave out specks of dust and JPEG noise
    content = cv2.morphologyEx(
        content.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)
    )
    box = Image.fromarray(content * 255).getbbox()

    if box is None:
        return None

    margin = 2
    return (
        max(0, box[0] - margin),
        max(0, box[1] - margin),
        min(image.width, box[2] + margin),
        min(image.height, box[3] + margin),
    )


def product_box(mask: Image.Image):
    """Bounding box of the product in a cut-out mask, or None."""
    return mask.point(
        lambda value: 255 if value > BACKGROUND_CROP_THRESHOLD else 0
    ).getbbox()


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
    engine = None

    if realesrgan_available():
        try:
            result = realesrgan_upscale(original)
            engine = "realesrgan"
        except RuntimeError as error:
            # e.g. no Vulkan graphics driver: use a built-in model
            logger.warning("Real-ESRGAN failed: %s", error)

    if result is None and light_available():
        try:
            result = light_upscale(original)
            engine = "light"
        except cv2.error as error:
            logger.warning("The light model failed, using FSRCNN: %s", error)

    if result is None:
        engine = "fsrcnn"
        result = fsrcnn_upscale(original)
    elif engine == "realesrgan":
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
        "ai_light": light_available(),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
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
            detail="გამოიყენე ლათინური ასოები, ციფრები, - ან _",
        )

    if not (200 <= width <= 3000 and 200 <= height <= 3000):
        raise HTTPException(
            status_code=400,
            detail="ზომა 200-დან 3000 px-მდე უნდა იყოს",
        )

    if enhancement_level not in (
        *ENHANCEMENT_LEVELS.keys(),
        "ai",
    ):
        raise HTTPException(
            status_code=400,
            detail="გაუმჯობესების უცნობი დონე",
        )

    if output_format not in OUTPUT_FORMATS:
        raise HTTPException(
            status_code=400,
            detail="ფორმატი webp ან png უნდა იყოს",
        )

    save_format, media_type, extension = OUTPUT_FORMATS[output_format]

    if remove_background and not background_available():
        raise HTTPException(
            status_code=503,
            detail=(
                "ფონის მოშორება დაყენებული არ არის. "
                "ინტერნეტთან კავშირისას გაუშვი npm run setup."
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
            detail="ფოტოს ეს ფორმატი არ გამოდგება",
        )

    try:
        data = await file.read(MAX_FILE_SIZE + 1)

        if len(data) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="ფოტო 10 MB-ზე მეტი არ უნდა იყოს",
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
                    detail=f"ფონის მოშორება ვერ მოხერხდა: {error}",
                )

            box = product_box(cutout)

            if box is None:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "ამოსაჭრელი პროდუქტი ვერ მოიძებნა. გამორთე "
                        "ფონის მოშორება და სცადე თავიდან."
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
        else:
            # A product photographed small on a plain backdrop would fill
            # only part of the output: trim the backdrop around it
            box = content_box(image)

            if box is not None:
                image = image.crop(box)

        product_size = (
            int(width * 0.90),
            int(height * 0.90),
        )

        # AI upscaling only adds detail to a photo that has to be
        # enlarged. On one that is already big enough it just redraws
        # it, softening fine lettering and logos
        needs_upscale = (
            min(
                product_size[0] / image.width,
                product_size[1] / image.height,
            )
            > 1
        )

        # Enhance image
        if enhance:
            if enhancement_level == "ai" and not needs_upscale:
                image = standard_enhance(image, "balanced")
                headers["X-AI-Engine"] = "not-needed"
            elif enhancement_level == "ai":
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
                        detail=f"AI გაუმჯობესება ვერ მოხერხდა: {error}",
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

        # Fit the product to the selected size. Enlarge as well as shrink:
        # thumbnail() only shrinks, which left the product of a small
        # photo small in the middle of a 3000 px canvas
        scale = min(
            product_size[0] / image.width,
            product_size[1] / image.height,
        )

        if scale != 1:
            image = image.resize(
                (
                    max(1, round(image.width * scale)),
                    max(1, round(image.height * scale)),
                ),
                Image.Resampling.LANCZOS,
            )

        if cutout is not None:
            image = tighten_edges(image)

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
            detail="ფოტო დაზიანებულია ან ვერ იკითხება",
        )

    finally:
        await file.close()
