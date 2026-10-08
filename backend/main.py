
from io import BytesIO
from pathlib import Path
import re

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from PIL import Image, ImageOps, UnidentifiedImageError

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["POST"],
    allow_headers=["*"],
)

CANVAS_SIZE = (1200, 1200)
PRODUCT_SIZE = (1000, 1000)
MAX_FILE_SIZE = 10 * 1024 * 1024


@app.post("/process")
async def process_image(
    file: UploadFile = File(...),
    filename: str = Form(...),
):
    # Validate requested filename
    name = Path(filename.strip()).stem
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise HTTPException(
            status_code=400,
            detail="Use 1-80 English letters, numbers, - or _",
        )

    if file.content_type not in (
        "image/jpeg",
        "image/png",
        "image/webp",
    ):
        raise HTTPException(400, "Unsupported image format")

    try:
        data = await file.read(MAX_FILE_SIZE + 1)
        if len(data) > MAX_FILE_SIZE:
            raise HTTPException(413, "Image is larger than 10 MB")

        with Image.open(BytesIO(data)) as original:
            image = ImageOps.exif_transpose(original)
            image.load()
            image = image.convert("RGBA")

        image.thumbnail(PRODUCT_SIZE, Image.Resampling.LANCZOS)

        # White background - no background removal
        canvas = Image.new("RGB", CANVAS_SIZE, "#FFFFFF")
        x = (CANVAS_SIZE[0] - image.width) // 2
        y = (CANVAS_SIZE[1] - image.height) // 2

        canvas.paste(image, (x, y), image.getchannel("A"))

        output = BytesIO()
        canvas.save(output, format="WEBP", quality=90, method=6)
        output.seek(0)

        return StreamingResponse(
            output,
            media_type="image/webp",
            headers={
                "Content-Disposition": f'attachment; filename="{name}.webp"'
            },
        )

    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(400, "Invalid or unreadable image")

    finally:
        await file.close()
