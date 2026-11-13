from io import BytesIO

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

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
    assert response.json()["detail"] == "Output format must be webp or png"


def test_process_rejects_invalid_filename():
    response = process(filename="bad name!")

    assert response.status_code == 400
    assert response.json()["detail"] == "Use English letters, numbers, - or _"


def test_ai_falls_back_to_fsrcnn_when_realesrgan_fails(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("Real-ESRGAN could not process the image")

    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(main, "realesrgan_upscale", broken)

    response = process(enhancement_level="ai")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "fsrcnn"


def test_ai_uses_fsrcnn_when_realesrgan_is_missing(monkeypatch):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)

    response = process(enhancement_level="ai")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] == "fsrcnn"


def test_ai_end_to_end():
    """Runs the real engines: Real-ESRGAN if it works here, else FSRCNN."""
    response = process(enhancement_level="ai", sharpen_text="true")

    assert response.status_code == 200
    assert response.headers["x-ai-engine"] in {
        "realesrgan",
        "realesrgan+lettering",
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
    }


def test_status_when_realesrgan_is_missing(monkeypatch):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)
    monkeypatch.setattr(main, "background_available", lambda: False)

    assert client.get("/status").json() == {
        "realesrgan": False,
        "sharpen_text": False,
        "remove_background": False,
    }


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


def test_ai_enhance_only_upscales_as_much_as_needed(monkeypatch):
    seen = []

    def fake_realesrgan(image, model=main.REALESRGAN_MODEL):
        seen.append(image.size)
        return image.resize((image.width * 4, image.height * 4))

    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(main, "realesrgan_upscale", fake_realesrgan)

    image = Image.new("RGBA", (1600, 1200), "#3366cc")
    result, engine = main.ai_upscale(image, fit=(400, 400))

    # Shown at 400 x 300: the input is shrunk to that, never below it
    assert engine == "realesrgan"
    assert seen == [(400, 300)]
    assert result.size == (1600, 1200)


def test_ai_enhance_never_enlarges_before_upscaling(monkeypatch):
    seen = []

    def fake_realesrgan(image, model=main.REALESRGAN_MODEL):
        seen.append(image.size)
        return image.resize((image.width * 4, image.height * 4))

    monkeypatch.setattr(main, "realesrgan_available", lambda *args: True)
    monkeypatch.setattr(main, "realesrgan_upscale", fake_realesrgan)

    main.ai_upscale(Image.new("RGBA", (100, 80)), fit=(2700, 2700))

    assert seen == [(100, 80)]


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
    assert response.headers["x-ai-engine"] == "fsrcnn"

    with Image.open(BytesIO(response.content)) as result:
        assert result.mode == "RGBA"


def test_remove_background_without_a_product(monkeypatch):
    fake_cutout(monkeypatch, (0, 0, 0, 0))

    response = process(remove_background="true")

    assert response.status_code == 422
    assert "No product found" in response.json()["detail"]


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
