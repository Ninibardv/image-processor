import hashlib
import http.client
import os
import shutil
import sys
import urllib.error
import zipfile

import pytest

import setup_tools

MODEL_FILES = [
    "models/realesrgan-x4plus.bin",
    "models/realesrgan-x4plus.param",
    "models/realesrgan-x4plus-anime.bin",
    "models/realesrgan-x4plus-anime.param",
]


def make_zip(path, names):
    with zipfile.ZipFile(path, "w") as zip_file:
        for name in names:
            zip_file.writestr(name, f"content of {name}")


def files_in(folder):
    return sorted(
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if path.is_file()
    )


@pytest.fixture
def release(tmp_path, monkeypatch):
    """A fake release zip for this platform behind a fake download."""
    archive = tmp_path / "release.zip"
    make_zip(
        archive,
        [setup_tools.REALESRGAN_BIN.name, "input.jpg", *MODEL_FILES],
    )
    target = tmp_path / "realesrgan"
    expected_hash = hashlib.sha256(archive.read_bytes()).hexdigest()

    monkeypatch.setattr(setup_tools, "REALESRGAN_DIR", target)
    monkeypatch.setattr(setup_tools, "is_installed", lambda: False)
    monkeypatch.setattr(
        setup_tools,
        "DOWNLOADS",
        {sys.platform: ("release.zip", expected_hash)},
    )
    monkeypatch.setattr(
        setup_tools,
        "download",
        lambda url, path: shutil.copy(archive, path),
    )

    return target


def test_installs_program_and_models(release):
    setup_tools.install_realesrgan()

    assert files_in(release) == sorted(
        [setup_tools.REALESRGAN_BIN.name, *MODEL_FILES]
    )


def test_damaged_download_installs_nothing(release, monkeypatch, capsys):
    monkeypatch.setattr(
        setup_tools,
        "DOWNLOADS",
        {sys.platform: ("release.zip", "0" * 64)},
    )

    setup_tools.install_realesrgan()

    assert not release.exists()
    assert "checksum mismatch" in capsys.readouterr().out


def test_failed_download_installs_nothing(release, monkeypatch, capsys):
    def offline(url, path):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(setup_tools, "download", offline)

    setup_tools.install_realesrgan()

    assert not release.exists()
    assert "download failed" in capsys.readouterr().out


def test_incomplete_download_installs_nothing(release, monkeypatch, capsys):
    def interrupted(url, path):
        raise http.client.IncompleteRead(b"partial")

    monkeypatch.setattr(setup_tools, "download", interrupted)

    setup_tools.install_realesrgan()

    assert not release.exists()
    assert "download failed" in capsys.readouterr().out


def test_extraction_failure_installs_nothing(release, monkeypatch, capsys):
    def broken_extract(archive, target, binary_name):
        raise zipfile.BadZipFile("bad zip")

    monkeypatch.setattr(setup_tools, "extract", broken_extract)

    setup_tools.install_realesrgan()

    assert not release.exists()
    assert "extracting real-esrgan failed" in capsys.readouterr().out.lower()


def test_skips_download_when_installed(monkeypatch, capsys):
    monkeypatch.setattr(setup_tools, "is_installed", lambda: True)
    monkeypatch.setattr(
        setup_tools,
        "download",
        lambda url, path: pytest.fail("downloaded again"),
    )

    setup_tools.install_realesrgan()

    assert "already installed" in capsys.readouterr().out


def test_unsupported_system_warns_and_installs_nothing(
    tmp_path, monkeypatch, capsys
):
    target = tmp_path / "realesrgan"

    monkeypatch.setattr(setup_tools, "REALESRGAN_DIR", target)
    monkeypatch.setattr(setup_tools, "is_installed", lambda: False)
    monkeypatch.setattr(setup_tools, "DOWNLOADS", {})
    monkeypatch.setattr(
        setup_tools,
        "download",
        lambda url, path: pytest.fail("downloaded for an unsupported system"),
    )

    setup_tools.install_realesrgan()

    assert not target.exists()
    assert "has no download for" in capsys.readouterr().out


def test_extract_keeps_windows_dlls(tmp_path):
    archive = tmp_path / "windows.zip"
    make_zip(
        archive,
        [
            "realesrgan-ncnn-vulkan.exe",
            "vcomp140.dll",
            "vcomp140d.dll",
            "README_windows.md",
            "models/realesr-animevideov3-x2.bin",
            *MODEL_FILES,
        ],
    )

    setup_tools.extract(archive, tmp_path / "out", "realesrgan-ncnn-vulkan.exe")

    assert files_in(tmp_path / "out") == sorted(
        [
            "realesrgan-ncnn-vulkan.exe",
            "vcomp140.dll",
            "vcomp140d.dll",
            *MODEL_FILES,
        ]
    )


@pytest.mark.skipif(
    os.name == "nt",
    reason="Windows has no executable permission bit",
)
def test_extract_makes_program_executable(tmp_path):
    archive = tmp_path / "macos.zip"
    make_zip(archive, ["realesrgan-ncnn-vulkan"])

    setup_tools.extract(archive, tmp_path / "out", "realesrgan-ncnn-vulkan")

    assert os.access(tmp_path / "out" / "realesrgan-ncnn-vulkan", os.X_OK)


@pytest.fixture
def model_download(tmp_path, monkeypatch):
    """A fake background model behind a fake download."""
    content = b"fake onnx model"
    target = tmp_path / "background" / "isnet-general-use.onnx"

    monkeypatch.setattr(setup_tools, "BACKGROUND_MODEL_PATH", target)
    monkeypatch.setattr(
        setup_tools,
        "BACKGROUND_MODEL_HASH",
        hashlib.sha256(content).hexdigest(),
    )
    monkeypatch.setattr(
        setup_tools,
        "download",
        lambda url, path: path.write_bytes(content),
    )

    return target


def test_installs_the_background_model(model_download):
    setup_tools.install_background_model()

    assert model_download.read_bytes() == b"fake onnx model"
    # The download's staging folder is cleaned up
    assert files_in(model_download.parent) == [model_download.name]


def test_damaged_background_model_is_not_installed(
    model_download, monkeypatch, capsys
):
    monkeypatch.setattr(setup_tools, "BACKGROUND_MODEL_HASH", "0" * 64)

    setup_tools.install_background_model()

    assert not model_download.exists()
    assert files_in(model_download.parent) == []
    assert "checksum mismatch" in capsys.readouterr().out


def test_failed_background_model_download_installs_nothing(
    model_download, monkeypatch, capsys
):
    def offline(url, path):
        path.write_bytes(b"partial")
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(setup_tools, "download", offline)

    setup_tools.install_background_model()

    assert not model_download.exists()
    assert files_in(model_download.parent) == []
    assert "download failed" in capsys.readouterr().out


def test_installed_background_model_is_not_downloaded_again(
    model_download, monkeypatch, capsys
):
    model_download.parent.mkdir(parents=True)
    model_download.write_bytes(b"already here")
    monkeypatch.setattr(
        setup_tools,
        "download",
        lambda url, path: pytest.fail("downloaded again"),
    )

    setup_tools.install_background_model()

    assert model_download.read_bytes() == b"already here"
    assert "already installed" in capsys.readouterr().out


def test_path_warning_only_for_non_english_windows_paths():
    assert setup_tools.path_warning(
        "C:\\Projects\\image-processor", "nt"
    ) is None
    assert "non-English" in setup_tools.path_warning(
        "C:\\Users\\გიორგი\\image-processor", "nt"
    )
    assert setup_tools.path_warning(
        "/Users/გიორგი/image-processor", "posix"
    ) is None
