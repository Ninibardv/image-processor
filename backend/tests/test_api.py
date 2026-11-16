from io import BytesIO

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

import main
from main import app

client = TestClient(app)


def png_bytes(size=(64, 48), color="#3366cc"):
    output = BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


def process(**fields):
    return client.post(
        "/process",
        files={"file": ("photo.png", png_bytes(), "image/png")},
        data={"filename": "test-image", **fields},
    )


def product_width(response):
    """Width of the non-white part of a white-background result."""
    with Image.open(BytesIO(response.content)) as result:
        rgb = np.asarray(result.convert("RGB")).astype(int)
    columns = np.nonzero((rgb < 240).any(axis=2).any(axis=0))[0]
    return columns.max() - columns.min() + 1


def test_a_small_photo_still_fills_the_output(monkeypatch):
    # A 64 px photo in a 1000 px output: the product is enlarged to 90%
    # of the canvas, not left at its own size in the middle
    response = process(
        width="1000",
        height="1000",
        enhancement_level="balanced",
    )

    assert response.status_code == 200
    assert 880 <= product_width(response) <= 910


def test_plain_margins_are_trimmed_without_removing_the_background():
    # A product small in the middle of a wide white photo filled only a
    # third of the output; it is fitted like a cut-out now
    photo = Image.new("RGB", (600, 400), "#ffffff")
    ImageDraw.Draw(photo).rectangle((250, 170, 349, 229), fill="#203040")
    upload = BytesIO()
    photo.save(upload, format="PNG")

    response = client.post(
        "/process",
        files={"file": ("photo.png", upload.getvalue(), "image/png")},
        data={
            "filename": "test-image",
            "width": "1000",
            "height": "1000",
            "enhancement_level": "balanced",
        },
    )

    assert response.status_code == 200
    assert 860 <= product_width(response) <= 910


def test_ai_output_smaller_than_needed_still_fills_the_output(monkeypatch):
    # 64 px enlarged 4× is 256 px, short of the 900 px the product needs
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)

    response = process(width="1000", height="1000", enhancement_level="ai")

    assert response.status_code == 200
    assert 880 <= product_width(response) <= 910


def test_process_returns_webp_at_requested_size():
    response = process(
        width="400",
        height="500",
        enhancement_level="balanced",
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert (
        'filename="test-image.webp"'
        in response.headers["content-disposition"]
    )

    with Image.open(BytesIO(response.content)) as result:
        assert result.format == "WEBP"
        assert result.size == (400, 500)


def test_process_can_export_png():
    response = process(
        filename="chair.png",
        width="400",
        height="500",
        output_format="png",
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert 'filename="chair.png"' in response.headers["content-disposition"]

    with Image.open(BytesIO(response.content)) as result:
        assert result.format == "PNG"
        assert result.size == (400, 500)


def test_process_rejects_unknown_output_format():
    response = process(output_format="gif")

    assert response.status_code == 400
    assert response.json()["detail"] == "ფორმატი webp ან png უნდა იყოს"


def test_process_rejects_invalid_filename():
    response = process(filename="bad name!")

    assert response.status_code == 400
    assert response.json()["detail"] == "გამოიყენე ლათინური ასოები, ციფრები, - ან _"


def test_ai_falls_back_to_the_light_model_when_realesrgan_fails(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("Real-ESRGAN could not process the image")

    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(main, "realesrgan_upscale", broken)

    response = process(enhancement_level="ai")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "light"


def test_ai_uses_the_light_model_when_realesrgan_is_missing(monkeypatch):
    # As on Vercel: no graphics card, no Real-ESRGAN
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)

    response = process(enhancement_level="ai")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "light"


def test_ai_uses_fsrcnn_when_the_light_model_is_missing_too(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)
    monkeypatch.setattr(main, "LIGHT_MODEL_PATH", tmp_path / "missing.onnx")

    response = process(enhancement_level="ai")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "fsrcnn"


def test_light_upscale_enlarges_four_times():
    result = main.light_upscale(Image.new("RGB", (40, 30), "#c33"))

    assert result.size == (160, 120)
    assert result.mode == "RGB"


def test_light_upscale_tiles_match_a_single_pass(monkeypatch):
    # Big photos go through in tiles to keep memory low; the seams must
    # not show
    rng = np.random.default_rng(1)
    pattern = rng.integers(0, 256, (24, 24, 3), dtype=np.uint8)
    image = Image.fromarray(pattern).resize((150, 90), Image.Resampling.BICUBIC)

    whole = np.asarray(main.light_upscale(image), dtype=np.int16)
    monkeypatch.setattr(main, "LIGHT_TILE", 48)
    tiled = np.asarray(main.light_upscale(image), dtype=np.int16)

    assert tiled.shape == whole.shape
    assert np.abs(tiled - whole).max() <= 3


def test_ai_end_to_end():
    """Runs the real engines: Real-ESRGAN if it works here, else FSRCNN."""
    response = process(enhancement_level="ai", sharpen_text="true")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] in {
        "realesrgan",
        "realesrgan+lettering",
        "light",
        "fsrcnn",
    }


def test_status_when_realesrgan_is_installed(monkeypatch):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(main, "background_available", lambda: True)

    response = client.get("/status")

    assert response.status_code == 200
    assert response.json() == {
        "realesrgan": True,
        "sharpen_text": True,
        "remove_background": True,
        "ai_light": True,
        "max_upload_bytes": None,
    }


def test_status_when_realesrgan_is_missing(monkeypatch):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)
    monkeypatch.setattr(main, "background_available", lambda: False)

    assert client.get("/status").json() == {
        "realesrgan": False,
        "sharpen_text": False,
        "remove_background": False,
        "ai_light": True,
        "max_upload_bytes": None,
    }


def test_routes_also_answer_under_api(monkeypatch):
    # Vercel passes /api/status on as is
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)
    monkeypatch.setattr(main, "background_available", lambda: False)

    assert client.get("/api/status").status_code == 200
    assert client.post("/api/process").status_code == 422
    assert client.get("/apiary").status_code == 404


def test_status_reports_the_upload_limit_on_vercel(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 4_000_000)

    assert client.get("/status").json()["max_upload_bytes"] == 4_000_000


def fake_cutout(monkeypatch, box):
    """Pretend the model found a product filling box (fractions)."""
    def mask(image):
        result = Image.new("L", image.size, 0)
        width, height = image.size
        left, top, right, bottom = box

        if right <= left or bottom <= top:
            return result

        ImageDraw.Draw(result).rectangle(
            (
                round(left * width),
                round(top * height),
                round(right * width) - 1,
                round(bottom * height) - 1,
            ),
            fill=255,
        )
        return result

    monkeypatch.setattr(main, "background_available", lambda: True)
    monkeypatch.setattr(main, "background_mask", mask)


def test_remove_background_makes_a_transparent_webp(monkeypatch):
    fake_cutout(monkeypatch, (0.25, 0.25, 0.75, 0.75))

    response = process(
        width="400",
        height="500",
        enhancement_level="balanced",
        remove_background="true",
    )

    assert response.status_code == 200

    with Image.open(BytesIO(response.content)) as result:
        assert result.format == "WEBP"
        assert result.size == (400, 500)
        assert result.mode == "RGBA"
        alpha = result.getchannel("A")
        assert alpha.getpixel((0, 0)) == 0
        assert alpha.getpixel((200, 250)) == 255


def test_remove_background_as_transparent_png(monkeypatch):
    fake_cutout(monkeypatch, (0.25, 0.25, 0.75, 0.75))

    response = process(remove_background="true", output_format="png")

    with Image.open(BytesIO(response.content)) as result:
        assert result.format == "PNG"
        assert result.mode == "RGBA"
        assert result.getchannel("A").getpixel((0, 0)) == 0


def test_ai_enhance_skips_photos_that_need_no_enlarging(monkeypatch):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(
        main,
        "realesrgan_upscale",
        lambda *args: pytest.fail("upscaled a photo that is big enough"),
    )

    # A 600 x 400 photo shown at no more than 180 x 180
    response = client.post(
        "/process",
        files={"file": ("photo.png", png_bytes((600, 400)), "image/png")},
        data={
            "filename": "big",
            "enhancement_level": "ai",
            "width": "200",
            "height": "200",
        },
    )

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "not-needed"


def test_ai_enhance_upscales_photos_that_must_be_enlarged(monkeypatch):
    seen = []

    def fake_realesrgan(image, model=main.REALESRGAN_MODEL):
        seen.append(image.size)
        return image.resize((image.width * 4, image.height * 4))

    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(main, "realesrgan_upscale", fake_realesrgan)

    response = process(enhancement_level="ai", width="400", height="400")

    assert response.headers["x-ai-engine"] == "realesrgan"
    assert seen == [(64, 48)]


# The fake photos below are flat colours: the original white (so its
# plain enlargement is white), Real-ESRGAN's result red, the line
# model's blue. fake_reader says what OCR reads in each
ORIGINAL_GRAY, REALESRGAN_GRAY, LINE_GRAY = 255, 76, 29
TEXT_BOX = np.array([[40, 64], [40, 40], [360, 40], [360, 64]], np.int32)
WORD_BOX = np.array([[160, 120], [160, 40], [360, 40], [360, 120]], np.int32)


def fake_reader(monkeypatch, readings, box):
    def read_text(gray, found_box, confidence=False):
        x, y = np.asarray(found_box).reshape(4, 2).mean(axis=0).astype(int)
        value = int(gray[y, x])
        text = next(
            text for level, text in readings.items() if abs(value - level) < 8
        )
        return (text, 1.0) if confidence else text

    monkeypatch.setattr(main, "detect_text", lambda image: [box])
    monkeypatch.setattr(main, "read_text", read_text)
    monkeypatch.setattr(main, "text_reader_available", lambda: True)
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(
        main, "realesrgan_upscale", lambda *args: Image.new("RGB", (400, 400), "#0000ff")
    )


def lettering(monkeypatch, readings, box=TEXT_BOX):
    fake_reader(monkeypatch, readings, box)
    original = Image.new("RGB", (100, 100), "#ffffff")
    enhanced = Image.new("RGB", (400, 400), "#ff0000")
    return main.sharpen_lettering(original, enhanced)


def centre(box):
    x, y = box.reshape(4, 2).mean(axis=0).astype(int)
    return int(x), int(y)


def test_text_the_ai_read_right_keeps_the_ai_result(monkeypatch):
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "screwdriverset",
        REALESRGAN_GRAY: "screwdriveaset",
        LINE_GRAY: "screworiveraset",
    })

    assert not found
    assert result.getpixel(centre(TEXT_BOX)) == (255, 0, 0)


def test_text_the_ai_invented_comes_from_the_original(monkeypatch):
    # "Panasonic" came out "Panaoonio" from Real-ESRGAN
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "panasonic",
        REALESRGAN_GRAY: "punaoonio",
        LINE_GRAY: "pannbonio",
    }, WORD_BOX)

    assert found
    assert result.getpixel(centre(WORD_BOX)) == (255, 255, 255)


def test_large_text_the_line_model_reads_right_is_redrawn(monkeypatch):
    # 20 px tall in the original
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "ronix",
        REALESRGAN_GRAY: "ronix",
        LINE_GRAY: "ronix",
    }, WORD_BOX)

    assert found
    assert result.getpixel(centre(WORD_BOX)) == (0, 0, 255)


def test_small_text_is_never_redrawn_by_the_line_model(monkeypatch):
    # 6 px tall: the line model invents characters (PH0x60 became PH0:60)
    result, _ = lettering(monkeypatch, {
        ORIGINAL_GRAY: "phox60",
        REALESRGAN_GRAY: "phox60",
        LINE_GRAY: "phox60",
    })

    assert result.getpixel(centre(TEXT_BOX)) == (255, 0, 0)


def test_text_ocr_cannot_read_comes_from_the_original(monkeypatch):
    # Too small to read (5 px button labels on a Midea panel): no way to
    # tell whether the AI got it right, and it had drawn "TIME" as "OIUW"
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "i",
        REALESRGAN_GRAY: "x",
        LINE_GRAY: "o",
    })

    assert found
    assert result.getpixel(centre(TEXT_BOX)) == (255, 255, 255)


def test_the_line_model_must_read_exactly_the_same(monkeypatch):
    # The line model redrew "Stop" as "Slop": one letter off, but a wrong
    # word. Real-ESRGAN's own version read right and stays
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "stop",
        REALESRGAN_GRAY: "stop",
        LINE_GRAY: "slop",
    }, WORD_BOX)

    assert not found
    assert result.getpixel(centre(WORD_BOX)) == (255, 0, 0)


def test_small_text_must_read_exactly_the_same(monkeypatch):
    # 6 px tall: "6.5x150" drawn as "6.6x150"
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "65x150",
        REALESRGAN_GRAY: "66x150",
        LINE_GRAY: "66x150",
    })

    assert found
    assert result.getpixel(centre(TEXT_BOX)) == (255, 255, 255)


def test_large_text_may_differ_by_one_misread(monkeypatch):
    # A YATO logo 20 px tall: OCR read the original "yarc" and the AI's
    # crisp version "yatc", misreading both
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "yarc",
        REALESRGAN_GRAY: "yatc",
        LINE_GRAY: "yatc",
    }, WORD_BOX)

    assert not found
    assert result.getpixel(centre(WORD_BOX)) == (255, 0, 0)


def test_a_large_box_ocr_cannot_read_is_not_text(monkeypatch):
    # Text 20 px tall would read; a detector false alarm on the ball ends
    # of hex keys doesn't, and was made blurry
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "i",
        REALESRGAN_GRAY: "i",
        LINE_GRAY: "i",
    }, WORD_BOX)

    assert not found
    assert result.getpixel(centre(WORD_BOX)) == (255, 0, 0)


def test_a_sliver_is_not_text(monkeypatch):
    sliver = np.array([[40, 50], [40, 42], [360, 42], [360, 50]], np.int32)

    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "4",
        REALESRGAN_GRAY: "i",
        LINE_GRAY: "i",
    }, sliver)

    assert not found
    assert result.getpixel((200, 46)) == (255, 0, 0)


LONG_LINE = np.array([[0, 64], [0, 40], [400, 40], [400, 64]], np.int32)


def test_long_lines_are_checked_piece_by_piece(monkeypatch):
    # Squeezed whole into OCR's 100 x 32 input, a long line reads as
    # nonsense: it is read in pieces. Here each piece reads the same
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "phox60",
        REALESRGAN_GRAY: "phox60",
        LINE_GRAY: "phox60",
    }, LONG_LINE)

    assert not found
    assert result.getpixel((200, 52)) == (255, 0, 0)


def test_a_long_line_with_an_invented_piece_comes_from_the_original(monkeypatch):
    result, found = lettering(monkeypatch, {
        ORIGINAL_GRAY: "phox60",
        REALESRGAN_GRAY: "phoi60",
        LINE_GRAY: "phoi60",
    }, LONG_LINE)

    assert found
    assert result.getpixel((200, 52)) == (255, 255, 255)


def test_vertical_text_is_read_the_right_way_round():
    if not main.text_reader_available():
        pytest.skip("text reader model not installed")

    # "Ronix" printed up the handle of a screwdriver
    font = ImageFont.load_default(size=64)
    word = Image.new("L", (300, 90), 255)
    draw = ImageDraw.Draw(word)
    draw.text((12, 4), "Ronix", fill=0, font=font)
    left, top, right, bottom = draw.textbbox((12, 4), "Ronix", font=font)
    image = Image.new("L", (200, 400), 255)
    image.paste(word.rotate(90, expand=True), (50, 50))
    # Turned a quarter anticlockwise, (x, y) lands at (y, 300 - x)
    x0, x1 = 50 + top - 6, 50 + bottom + 6
    y0, y1 = 50 + 300 - right - 6, 50 + 300 - left + 6
    # As the detector gives it for upright text: a box on its side
    box = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.int32)

    gray = np.asarray(image)
    assert main.best_reading(gray, box)[0] == "ronix"


def test_detect_text_finds_tiny_faint_labels_and_whole_logos():
    # A Midea air fryer's panel: faint 16 px mode labels missed when the
    # photo is searched shrunk to 1920 px (so the AI's invented letters
    # stayed), next to a logo that must stay one piece
    if not main.TEXT_MODEL_PATH.is_file():
        pytest.skip("text detection model not installed")

    image = Image.new("RGB", (3600, 1600), (40, 40, 42))
    draw = ImageDraw.Draw(image)
    draw.text((400, 1000), "Midea", fill=(235, 235, 235),
              font=ImageFont.load_default(size=180))
    labels = ("AIR FRY", "GRILL", "DEHYDRATE", "BAKE", "ROAST", "BROIL")
    for index, word in enumerate(labels):
        draw.text((300 + index * 450, 300), word, fill=(120, 120, 122),
                  font=ImageFont.load_default(size=16))

    boxes = main.detect_text(image)
    centres = [box.reshape(4, 2).mean(axis=0) for box in boxes]

    found = sum(
        any(abs(y - 310) < 20 and abs(x - (330 + index * 450)) < 120
            for x, y in centres)
        for index in range(len(labels))
    )
    widths = [np.ptp(box.reshape(4, 2)[:, 0]) for box in boxes]

    assert found >= len(labels) - 1
    assert max(widths) > 400


def test_read_text_reads_a_word():
    if not main.text_reader_available():
        pytest.skip("text reader model not installed")

    image = Image.new("L", (600, 140), 255)
    draw = ImageDraw.Draw(image)
    draw.text((30, 30), "Panasonic", fill=0, font=ImageFont.load_default(size=60))
    left, top, right, bottom = draw.textbbox(
        (30, 30), "Panasonic", font=ImageFont.load_default(size=60)
    )
    left, top, right, bottom = left - 8, top - 8, right + 8, bottom + 8
    box = np.array(
        [[left, bottom], [left, top], [right, top], [right, bottom]], np.int32
    )

    assert main.read_text(np.asarray(image), box) == "panasonic"


def test_tighten_edges_makes_a_soft_outline_crisp():
    # A product whose edge fades from opaque to clear over 8 pixels
    row = np.concatenate([
        np.full(16, 255.0), np.linspace(255, 0, 8), np.zeros(16)
    ])
    alpha = np.tile(row.astype(np.uint8), (10, 1))
    image = Image.fromarray(
        np.dstack([np.full((10, 40, 3), 200, np.uint8), alpha]), "RGBA"
    )

    result = np.asarray(main.tighten_edges(image).getchannel("A"))[5]

    fading = ((result > 10) & (result < 245)).sum()
    assert fading < ((alpha[5] > 10) & (alpha[5] < 245)).sum() / 2
    assert result[0] == 255 and result[-1] == 0


def test_tighten_edges_keeps_see_through_parts_inside():
    # Glass: half see-through, well inside the product's outline
    alpha = np.full((60, 60), 255, np.uint8)
    alpha[20:40, 20:40] = 120
    image = Image.fromarray(
        np.dstack([np.full((60, 60, 3), 200, np.uint8), alpha]), "RGBA"
    )

    result = np.asarray(main.tighten_edges(image).getchannel("A"))

    assert result[30, 30] == 120


def test_remove_background_centres_the_product(monkeypatch):
    # Product in the photo's top-left corner
    fake_cutout(monkeypatch, (0, 0, 0.25, 0.25))

    response = process(
        width="400",
        height="400",
        remove_background="true",
    )

    with Image.open(BytesIO(response.content)) as result:
        alpha = result.getchannel("A")
        assert alpha.getpixel((200, 200)) == 255
        assert alpha.getpixel((5, 5)) == 0


def test_remove_background_with_ai_enhance(monkeypatch):
    fake_cutout(monkeypatch, (0.25, 0.25, 0.75, 0.75))
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)

    response = process(enhancement_level="ai", remove_background="true")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "light"

    with Image.open(BytesIO(response.content)) as result:
        assert result.mode == "RGBA"


def test_remove_background_without_a_product(monkeypatch):
    fake_cutout(monkeypatch, (0, 0, 0, 0))

    response = process(remove_background="true")

    assert response.status_code == 422
    assert "პროდუქტი ვერ მოიძებნა" in response.json()["detail"]


def test_remove_background_when_the_model_is_missing(monkeypatch):
    monkeypatch.setattr(main, "background_available", lambda: False)

    response = process(remove_background="true")

    assert response.status_code == 503
    assert "npm run setup" in response.json()["detail"]


def test_white_background_is_kept_by_default():
    response = process(enhancement_level="balanced")

    with Image.open(BytesIO(response.content)) as result:
        assert result.mode == "RGB"
        assert result.getpixel((0, 0)) == (255, 255, 255)


def test_remove_fringe_takes_out_the_old_background():
    # Half-covered red edge pixel photographed on white
    image = Image.new("RGBA", (1, 1), (255, 128, 128, 128))

    fixed = main.remove_fringe(image, np.array([255, 255, 255]))

    red, green, blue, alpha = fixed.getpixel((0, 0))
    assert red == 255
    assert green <= 2 and blue <= 2
    assert alpha == 128


def test_remove_fringe_keeps_edge_pixels_that_show_no_background():
    # The cut-out calls this pixel half covered, but it is already the
    # product's own dark grey. Taking white out would make it black, a
    # dark rim once tighten_edges makes the edge solid
    image = Image.new("RGBA", (1, 1), (70, 70, 70, 140))

    fixed = main.remove_fringe(image, np.array([255, 255, 255]))

    assert fixed.getpixel((0, 0)) == (70, 70, 70, 140)


def test_remove_fringe_stops_at_the_products_own_colour():
    # Dark grey product, then an edge pixel that the cut-out calls half
    # covered. Taking white out gives a colour darker than the product
    # itself: black, which shows as a dark outline. It should stay the
    # product's grey
    image = Image.new("RGBA", (20, 1), (35, 35, 35, 255))
    image.putpixel((10, 0), (120, 120, 120, 128))
    for x in range(11, 20):
        image.putpixel((x, 0), (255, 255, 255, 0))

    fixed = main.remove_fringe(image, np.array([255, 255, 255]))

    red, green, blue, alpha = fixed.getpixel((10, 0))
    assert 30 <= red <= 40 and 30 <= green <= 40 and 30 <= blue <= 40
    assert alpha == 128


def test_remove_fringe_clears_a_white_rim_the_cut_out_kept():
    # A small photo enlarged many times: the cut-out's edge sits a few
    # pixels outside the product, so whitish background pixels are kept
    # nearly opaque and show as a white rim around the product
    row = [(40, 40, 40, 255)] * 20
    row += [(210, 210, 210, 255), (235, 235, 235, 230), (250, 250, 250, 150)]
    row += [(255, 255, 255, 0)] * 17
    image = Image.new("RGBA", (len(row), 1))
    image.putdata(row)

    fixed = main.remove_fringe(image, np.array([255, 255, 255]))

    assert fixed.getpixel((10, 0)) == (40, 40, 40, 255)
    assert fixed.getpixel((20, 0))[3] < 90
    assert fixed.getpixel((21, 0))[3] < 40
    assert fixed.getpixel((22, 0))[3] < 20


def box_photo():
    """A dark box with white lettering on a white backdrop."""
    photo = Image.new("RGB", (200, 200), "#ffffff")
    draw = ImageDraw.Draw(photo)
    draw.rectangle((50, 40, 150, 160), fill="#1e2a44")
    draw.rectangle((70, 60, 90, 70), fill="#ffffff")
    return np.asarray(photo)


def test_fill_product_makes_an_unsure_box_solid():
    # The model is unsure about the whole box, as with printed packaging
    model = np.zeros((200, 200), dtype=np.uint8)
    model[40:161, 50:151] = 100
    model[80:120, 80:120] = 255

    result = main.fill_product(box_photo(), model)

    assert result[100, 60] == 255  # the box itself
    assert result[65, 80] == 255  # white lettering on the box
    assert result[10, 10] == 0  # the backdrop


def framed_gap(gap):
    """A dark frame on white around a white gap gap x gap px, and a model
    sure of the frame and sure the gap is background."""
    photo = Image.new("RGB", (200, 200), "#ffffff")
    draw = ImageDraw.Draw(photo)
    draw.rectangle((60, 60, 140, 140), fill="#202020")
    start = 100 - gap // 2
    draw.rectangle((start, start, start + gap - 1, start + gap - 1), fill="#ffffff")
    model = np.zeros((200, 200), dtype=np.uint8)
    model[60:141, 60:141] = 255
    model[start:start + gap, start:start + gap] = 0
    return np.asarray(photo), model


def test_fill_product_cuts_out_a_small_gap_the_model_sees_as_backdrop():
    # The gap under a circular saw's base plate, where the white backdrop
    # shows through: small, but the model is sure it's background
    photo, model = framed_gap(8)

    result = main.fill_product(photo, model)

    assert result[100, 100] < 30
    assert result[70, 70] == 255


def test_fill_product_cuts_out_a_gap_with_a_soft_edge():
    # In a JPEG the backdrop seen through a gap has a greyish edge, so
    # only about 70% of it is the backdrop's own colour
    photo, model = framed_gap(12)
    photo = photo.copy()
    photo[94:106, 94] = photo[94:106, 105] = 225
    photo[94, 94:106] = photo[105, 94:106] = 225

    result = main.fill_product(photo, model)

    assert result[100, 100] < 30


def test_fill_product_keeps_white_lettering_inside_detected_text():
    # "Ronix" in white on a red card: as small as the gap under a saw's
    # base plate, and the model sees it as background too, but it is
    # inside a box the text detector found
    photo, model = framed_gap(8)
    lettering = np.zeros((200, 200), dtype=bool)
    lettering[90:111, 90:111] = True

    result = main.fill_product(photo, model, lettering)

    assert result[100, 100] == 255


def test_fill_product_still_fills_the_inside_of_letters():
    # Tiny gaps, like the inside of an "o", are filled whatever the
    # model thinks
    photo, model = framed_gap(3)

    assert main.fill_product(photo, model)[100, 100] >= 200


def test_fill_product_clears_a_faint_ring_outside_the_product():
    # The model's soft edge reaches a few pixels into the white backdrop:
    # a faint white ring around the cut-out
    photo = Image.new("RGB", (200, 200), "#ffffff")
    ImageDraw.Draw(photo).rectangle((60, 60, 140, 140), fill="#202020")
    model = np.zeros((200, 200), dtype=np.uint8)
    model[52:149, 52:149] = 40
    model[60:141, 60:141] = 255

    result = main.fill_product(np.asarray(photo), model)

    assert result[55, 100] == 0
    assert result[100, 100] == 255


def test_fill_product_keeps_an_item_the_model_missed():
    # A set of two items; the model only found the left one
    photo = Image.new("RGB", (200, 200), "#ffffff")
    draw = ImageDraw.Draw(photo)
    draw.rectangle((20, 60, 80, 160), fill="#202020")
    draw.rectangle((120, 80, 180, 160), fill="#303030")
    model = np.zeros((200, 200), dtype=np.uint8)
    model[60:161, 20:81] = 255

    result = main.fill_product(np.asarray(photo), model)

    assert result[120, 150] == 255
    assert result[30, 100] == 0


def test_fill_product_ignores_specks():
    photo = Image.new("RGB", (200, 200), "#ffffff")
    draw = ImageDraw.Draw(photo)
    draw.rectangle((20, 60, 80, 160), fill="#202020")
    draw.rectangle((150, 20, 152, 22), fill="#000000")
    model = np.zeros((200, 200), dtype=np.uint8)
    model[60:161, 20:81] = 255

    result = main.fill_product(np.asarray(photo), model)

    assert result[21, 151] == 0


def test_fill_product_keeps_large_gaps_that_show_the_backdrop():
    # A ring: the space inside it shows the white backdrop
    photo = Image.new("RGB", (200, 200), "#ffffff")
    ImageDraw.Draw(photo).ellipse((30, 30, 170, 170), outline="#202020", width=12)
    model = np.zeros((200, 200), dtype=np.uint8)
    model[np.asarray(photo.convert("L")) < 128] = 255

    result = main.fill_product(np.asarray(photo), model)

    assert result[100, 100] == 0
    assert result[100, 36] == 255


def test_fill_product_leaves_busy_backdrops_to_the_model():
    rng = np.random.default_rng(0)
    photo = rng.integers(0, 256, (200, 200, 3), dtype=np.uint8)
    model = np.zeros((200, 200), dtype=np.uint8)
    model[50:150, 50:150] = 120

    assert np.array_equal(main.fill_product(photo, model), model)


@pytest.mark.skipif(
    not main.background_available(),
    reason="background model not installed (npm run setup)",
)
def test_remove_background_end_to_end():
    """Runs the real model on a product shot: a dark box on white."""
    photo = Image.new("RGB", (400, 400), "#ffffff")
    ImageDraw.Draw(photo).rectangle((120, 100, 280, 300), fill="#202832")
    data = BytesIO()
    photo.save(data, format="PNG")

    response = client.post(
        "/process",
        files={"file": ("photo.png", data.getvalue(), "image/png")},
        data={"filename": "box", "remove_background": "true"},
    )

    assert response.status_code == 200

    with Image.open(BytesIO(response.content)) as result:
        alpha = result.getchannel("A")
        centre = (result.width // 2, result.height // 2)
        assert alpha.getpixel((0, 0)) == 0
        assert alpha.getpixel(centre) > 200


def test_realesrgan_runs_without_a_console_window(monkeypatch, tmp_path):
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs)
        raise OSError("not really running")

    monkeypatch.setattr(main.subprocess, "run", fake_run)

    try:
        main.realesrgan_upscale(Image.new("RGB", (8, 8)))
    except RuntimeError:
        pass

    assert seen["creationflags"] == getattr(
        main.subprocess, "CREATE_NO_WINDOW", 0
    )
