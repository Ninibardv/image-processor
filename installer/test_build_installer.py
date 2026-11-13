import plistlib
from pathlib import Path

import pytest
from PIL import Image

import build_installer
import icon
import setup_tools


def test_version_comes_from_pyproject():
    assert build_installer.read_version() == "1.0.0"


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("win32", "AMD64", "Image Studio Setup 1.0.0.exe"),
        ("darwin", "x86_64", "Image Studio 1.0.0 (Intel).dmg"),
        ("darwin", "arm64", "Image Studio 1.0.0 (Apple Silicon).dmg"),
    ],
)
def test_installer_names(system, machine, expected):
    assert build_installer.installer_name("1.0.0", system, machine) == expected


def test_unsupported_system_stops_the_build():
    with pytest.raises(SystemExit):
        build_installer.installer_name("1.0.0", "linux", "x86_64")


def test_app_executable_paths():
    dist = Path("dist")

    assert build_installer.app_executable(dist, "darwin") == (
        dist / "Image Studio.app" / "Contents" / "MacOS" / "Image Studio"
    )
    assert build_installer.app_executable(dist, "win32") == (
        dist / "Image Studio" / "Image Studio.exe"
    )


def test_pyinstaller_bundles_interface_models_and_realesrgan():
    args = build_installer.pyinstaller_args(Path("icon.icns"), "darwin")
    pairs = list(zip(args, args[1:]))

    def bundled(option, destination):
        return any(
            flag == option and value.endswith(destination)
            for flag, value in pairs
        )

    assert ("--name", "Image Studio") in pairs
    assert "--windowed" in args
    assert bundled("--add-data", "frontend")
    assert bundled("--add-data", "models")
    assert bundled("--add-data", "tools/realesrgan/models")
    assert bundled("--add-binary", "tools/realesrgan")
    assert bundled("--add-data", "tools/background")
    assert ("--osx-bundle-identifier", "com.thedesignmall.imagestudio") in pairs


def test_windows_build_has_no_bundle_id():
    args = build_installer.pyinstaller_args(Path("icon.ico"), "win32")

    assert "--osx-bundle-identifier" not in args


def test_npm_command_uses_a_shell_on_windows():
    assert build_installer.npm_command("npm", "install", system="win32") == [
        "cmd", "/c", "npm", "install",
    ]
    assert build_installer.npm_command("npm", "install", system="darwin") == [
        "npm", "install",
    ]


def test_missing_realesrgan_stops_the_build(monkeypatch):
    monkeypatch.setattr(setup_tools, "install_realesrgan", lambda: None)
    monkeypatch.setattr(setup_tools, "is_installed", lambda: False)

    with pytest.raises(SystemExit, match="Real-ESRGAN"):
        build_installer.ensure_realesrgan()


def test_missing_background_model_stops_the_build(monkeypatch, tmp_path):
    monkeypatch.setattr(setup_tools, "install_background_model", lambda: None)
    monkeypatch.setattr(
        setup_tools, "BACKGROUND_MODEL_PATH", tmp_path / "missing.onnx"
    )

    with pytest.raises(SystemExit, match="background removal model"):
        build_installer.ensure_background_model()


def test_icon_is_square_and_transparent_at_the_corners():
    image = icon.draw_icon(256)

    assert image.size == (256, 256)
    assert image.mode == "RGBA"
    assert image.getpixel((0, 0))[3] == 0


@pytest.mark.parametrize("suffix", [".ico", ".icns"])
def test_icon_files(tmp_path, suffix):
    path = icon.save_icon(tmp_path / f"icon{suffix}")

    with Image.open(path) as saved:
        assert saved.size[0] >= 256


def test_bundle_version_is_written_to_info_plist(tmp_path):
    info_plist = tmp_path / "Info.plist"
    info_plist.write_bytes(plistlib.dumps({
        "CFBundleIdentifier": "com.thedesignmall.imagestudio",
        "CFBundleShortVersionString": "0.0.0",
    }))

    build_installer.write_bundle_version(info_plist, "1.0.0")

    info = plistlib.loads(info_plist.read_bytes())
    assert info["CFBundleShortVersionString"] == "1.0.0"
    assert info["CFBundleVersion"] == "1.0.0"
    assert info["LSMinimumSystemVersion"] == "13.0"
    assert info["CFBundleIdentifier"] == "com.thedesignmall.imagestudio"


def test_missing_inno_setup_explains_a_per_user_install(monkeypatch, tmp_path):
    monkeypatch.setattr(build_installer.shutil, "which", lambda name: None)
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    with pytest.raises(SystemExit, match="JRSoftware.InnoSetup -e --scope user"):
        build_installer.find_iscc()
