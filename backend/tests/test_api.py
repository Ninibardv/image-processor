from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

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
