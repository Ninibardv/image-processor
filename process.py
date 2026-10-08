
from pathlib import Path
from PIL import Image, ImageOps
from rembg import remove, new_session

# Settings
INPUT = Path("input")
OUTPUT = Path("output")

CANVAS_SIZE = (1200, 1200)
PRODUCT_SIZE = (1000, 1000)
WEBP_QUALITY = 90

OUTPUT.mkdir(exist_ok=True)

# Load AI model once
session = new_session("u2net")

extensions = {".jpg", ".jpeg", ".png", ".webp"}

files = sorted(
    f for f in INPUT.iterdir()
    if f.is_file() and f.suffix.lower() in extensions
)

print(f"Found {len(files)} images")

for index, file in enumerate(files, 1):
    try:
        print(f"Processing {index}/{len(files)}: {file.name}")

        # Open original image
        with Image.open(file) as original:
            image = ImageOps.exif_transpose(original).convert("RGBA")

        # Remove background
        result = remove(image, session=session).convert("RGBA")

        # Find visible object
        bbox = result.getchannel("A").getbbox()

        if bbox is None:
            print(f"Skipped: {file.name}")
            continue

        result = result.crop(bbox)

        # Resize without distortion
        result.thumbnail(
            PRODUCT_SIZE,
            Image.Resampling.LANCZOS
        )

        # Create transparent canvas
        canvas = Image.new(
            "RGBA",
            CANVAS_SIZE,
            (0, 0, 0, 0)
        )

        # Center product
        x = (CANVAS_SIZE[0] - result.width) // 2
        y = (CANVAS_SIZE[1] - result.height) // 2

        canvas.alpha_composite(result, (x, y))

        # Save as transparent WebP
        output_file = OUTPUT / f"{file.stem}.webp"

        if output_file.exists():
            print(f"Already exists, skipped: {output_file.name}")
            continue

        canvas.save(
            output_file,
            "WEBP",
            quality=WEBP_QUALITY,
            method=6
        )

        print(f"Saved: {output_file.name}")

    except Exception as e:
        print(f"ERROR: {file.name}: {e}")

print("Processing finished!")
