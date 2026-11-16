"""Build the Image Studio installer for this computer.

Run from the repository root:

    uv run --directory backend --group desktop python ../installer/build_installer.py

Builds the interface, makes sure Real-ESRGAN is installed, packages the
app with PyInstaller, self-tests it and makes the installer: a .dmg on
macOS, a setup .exe on Windows (needs Inno Setup 6). The result goes to
installers/<version>/ together with INSTALL.txt.
"""

import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
INSTALLER = ROOT / "installer"
BUILD = ROOT / "build"
APP_NAME = "Image Studio"
BUNDLE_ID = "com.thedesignmall.imagestudio"

# setup_tools lives in the backend and imports its main module
sys.path.insert(0, str(BACKEND))

import setup_tools  # noqa: E402
from icon import save_icon  # noqa: E402


def read_version():
    with open(BACKEND / "pyproject.toml", "rb") as file:
        return tomllib.load(file)["project"]["version"]


def installer_name(version, system=sys.platform, machine=platform.machine()):
    if system == "win32":
        return f"{APP_NAME} Setup {version}.exe"

    if system == "darwin":
        chip = "Apple Silicon" if machine == "arm64" else "Intel"
        return f"{APP_NAME} {version} ({chip}).dmg"

    raise SystemExit(f"Installers can be built on macOS and Windows, not {system}")


def app_executable(dist, system=sys.platform):
    if system == "darwin":
        return dist / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME

    return dist / APP_NAME / f"{APP_NAME}.exe"


def pyinstaller_args(icon, system=sys.platform):
    separator = os.pathsep
    realesrgan = setup_tools.REALESRGAN_DIR
    args = [
        str(BACKEND / "desktop.py"),
        "--name", APP_NAME,
        "--windowed",
        "--onedir",
        "--noconfirm",
        "--clean",
        "--distpath", str(BUILD / "dist"),
        "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD),
        "--paths", str(BACKEND),
        "--icon", str(icon),
        "--collect-submodules", "uvicorn",
        "--add-data", f"{FRONTEND / 'dist'}{separator}frontend",
        "--add-data", f"{BACKEND / 'models'}{separator}models",
        "--add-data", f"{realesrgan / 'models'}{separator}tools/realesrgan/models",
        "--add-binary", f"{setup_tools.REALESRGAN_BIN}{separator}tools/realesrgan",
        "--add-data",
        f"{setup_tools.BACKGROUND_MODEL_PATH}{separator}tools/background",
    ]

    # The Windows build ships its OpenMP runtime next to the program
    for dll in sorted(realesrgan.glob("*.dll")):
        args += ["--add-binary", f"{dll}{separator}tools/realesrgan"]

    if system == "darwin":
        args += ["--osx-bundle-identifier", BUNDLE_ID]

    return args


def run(command, cwd=None):
    print(f"> {' '.join(str(part) for part in command)}", flush=True)
    subprocess.run([str(part) for part in command], cwd=cwd, check=True)


def npm_command(npm, *args, system=sys.platform):
    """On Windows, npm is npm.cmd, a batch script that needs a shell."""
    if system == "win32":
        return ["cmd", "/c", npm, *args]

    return [npm, *args]


def build_interface():
    npm = shutil.which("npm")

    if not npm:
        raise SystemExit("Node.js (npm) is needed to build the interface")

    run(npm_command(npm, "install"), cwd=FRONTEND)
    run(npm_command(npm, "run", "build"), cwd=FRONTEND)


def ensure_realesrgan():
    setup_tools.install_realesrgan()

    if not setup_tools.is_installed():
        raise SystemExit(
            "Real-ESRGAN must be installed before building, so the "
            "installer includes it. Check the messages above and retry."
        )


def ensure_background_model():
    setup_tools.install_background_model()

    if not setup_tools.BACKGROUND_MODEL_PATH.is_file():
        raise SystemExit(
            "The background removal model must be installed before "
            "building, so the installer includes it. Check the messages "
            "above and retry."
        )


def find_iscc():
    found = shutil.which("iscc")

    if found:
        return found

    for base in (
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"),
    ):
        candidate = Path(base) / "Inno Setup 6" / "ISCC.exe"

        if candidate.is_file():
            return str(candidate)

    raise SystemExit(
        "Inno Setup 6 is needed: "
        "winget install --id JRSoftware.InnoSetup -e --scope user"
    )


def write_bundle_version(info_plist, version):
    with open(info_plist, "rb") as file:
        info = plistlib.load(file)

    info["CFBundleShortVersionString"] = version
    info["CFBundleVersion"] = version
    # The oldest macOS the bundled OpenCV supports
    info["LSMinimumSystemVersion"] = "13.0"

    with open(info_plist, "wb") as file:
        plistlib.dump(info, file)


def set_bundle_version(app, version):
    """PyInstaller leaves the version at 0.0.0; editing Info.plist breaks
    the ad-hoc signature, so sign again (Apple Silicon requires one)."""
    write_bundle_version(app / "Contents" / "Info.plist", version)
    run(["codesign", "--force", "--deep", "--sign", "-", app])


def make_dmg(app, target):
    staging = BUILD / "dmg"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    shutil.copytree(app, staging / app.name, symlinks=True)
    (staging / "Applications").symlink_to("/Applications")
    target.unlink(missing_ok=True)

    run([
        "hdiutil", "create",
        "-volname", APP_NAME,
        "-srcfolder", staging,
        "-ov",
        "-format", "UDZO",
        target,
    ])


def make_setup_exe(app_dir, output_dir, version, icon):
    run([
        find_iscc(),
        f"/DAppVersion={version}",
        f"/DSourceDir={app_dir}",
        f"/DOutputDir={output_dir}",
        f"/DIconFile={icon}",
        INSTALLER / "windows.iss",
    ])


def main():
    version = read_version()
    name = installer_name(version)
    output_dir = ROOT / "installers" / version

    build_interface()
    ensure_realesrgan()
    ensure_background_model()

    BUILD.mkdir(exist_ok=True)
    icon = save_icon(
        BUILD / ("icon.ico" if sys.platform == "win32" else "icon.icns")
    )

    import PyInstaller.__main__

    PyInstaller.__main__.run(pyinstaller_args(icon))

    if sys.platform == "darwin":
        set_bundle_version(BUILD / "dist" / f"{APP_NAME}.app", version)

    print("Self-testing the packaged app", flush=True)
    executable = app_executable(BUILD / "dist")

    if subprocess.run([str(executable), "--selftest"]).returncode != 0:
        raise SystemExit(
            "The packaged app failed its self-test; see the app's log file"
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    if sys.platform == "darwin":
        make_dmg(BUILD / "dist" / f"{APP_NAME}.app", output_dir / name)
    else:
        make_setup_exe(BUILD / "dist" / APP_NAME, output_dir, version, icon)

    shutil.copy(INSTALLER / "INSTALL.txt", output_dir / "INSTALL.txt")
    print(f"Installer ready: {output_dir / name}")


if __name__ == "__main__":
    main()
