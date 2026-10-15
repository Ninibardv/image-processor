from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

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

    response = client.get("/status")

    assert response.status_code == 200
    assert response.json() == {"realesrgan": True, "sharpen_text": True}


def test_status_when_realesrgan_is_missing(monkeypatch):
    monkeypatch.setattr(main, "realesrgan_available", lambda *args: False)

    assert client.get("/status").json() == {
        "realesrgan": False,
        "sharpen_text": False,
    }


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
