"""The app icon, drawn to match frontend/public/favicon.svg (64×64 grid)."""

from PIL import Image, ImageDraw

DARK = "#202321"
WHITE = "#ffffff"
GREEN = "#9fb592"
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw_icon(size=1024):
    scale = size / 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=14 * scale, fill=DARK
    )
    draw.rounded_rectangle(
        (14 * scale, 16 * scale, 50 * scale, 48 * scale),
        radius=4 * scale,
        outline=WHITE,
        width=round(4 * scale),
    )
    draw.polygon(
        [
            (18 * scale, 44 * scale),
            (28 * scale, 32 * scale),
            (36 * scale, 41 * scale),
            (41 * scale, 35 * scale),
            (48 * scale, 44 * scale),
        ],
        fill=WHITE,
    )
    draw.ellipse(
        (36 * scale, 21 * scale, 44 * scale, 29 * scale), fill=GREEN
    )

    return image


def save_icon(path):
    """Write the icon as .ico (Windows) or .icns (macOS), by suffix."""
    image = draw_icon()

    if path.suffix == ".ico":
        image.save(path, sizes=ICO_SIZES)
    else:
        image.save(path)

    return path
