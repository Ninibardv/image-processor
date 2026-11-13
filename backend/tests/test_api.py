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
