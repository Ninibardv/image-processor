"""Set up what the backend needs that isn't stored in git.

Run by `npm run setup`. Downloads Real-ESRGAN for this operating system
into tools/realesrgan, and the background removal model into
tools/background. Problems are reported as warnings: the app works
without them. AI Enhance then uses the basic upscaler, and Remove
background is unavailable.
"""

import hashlib
import os
import shutil
import ssl
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import certifi

from main import (
    BACKGROUND_MODEL_PATH,
    REALESRGAN_BIN,
    REALESRGAN_DIR,
    REALESRGAN_LINE_MODEL,
    REALESRGAN_MODEL,
    realesrgan_available,
)

RELEASE_URL = (
    "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0"
)

# Release zip and its SHA-256 for each sys.platform
DOWNLOADS = {
    "darwin": (
        "realesrgan-ncnn-vulkan-20220424-macos.zip",
        "e0ad05580abfeb25f8d8fb55aaf7bedf552c375b5b4d9bd3c8d59764d2cc333a",
    ),
    "win32": (
        "realesrgan-ncnn-vulkan-20220424-windows.zip",
        "abc02804e17982a3be33675e4d471e91ea374e65b70167abc09e31acb412802d",
    ),
}

BACKGROUND_MODEL_URL = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
    "isnet-general-use.onnx"
)
BACKGROUND_MODEL_HASH = (
    "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"
)

MODELS = (REALESRGAN_MODEL, REALESRGAN_LINE_MODEL)
CHUNK_SIZE = 1024 * 1024
FALLBACK_NOTE = "AI Enhance will use the basic upscaler until it is installed."
BACKGROUND_NOTE = "Remove background is unavailable until it is installed."


def is_installed():
    return all(realesrgan_available(model) for model in MODELS)


def path_warning(path, os_name=os.name):
    """OpenCV on Windows can't open model files under non-English paths."""
    if os_name == "nt" and not str(path).isascii():
        return (
            "Warning: the project folder path has non-English characters:\n"
            f"  {path}\n"
            "OpenCV can't load its models from there, so AI Enhance may fail.\n"
            "Move the project to a plain path such as C:\\Projects."
        )

    return None


def download(url, target):
    context = ssl.create_default_context(cafile=certifi.where())

    with (
        urllib.request.urlopen(url, context=context, timeout=60) as response,
        open(target, "wb") as file,
    ):
        total = int(response.headers.get("Content-Length", 0))
        done = 0

        while chunk := response.read(CHUNK_SIZE):
            file.write(chunk)
            done += len(chunk)

            if total:
                print(
                    f"\r  {done // 1_000_000} of {total // 1_000_000} MB",
                    end="",
                    flush=True,
                )

    print()


def sha256(path):
    digest = hashlib.sha256()

    with open(path, "rb") as file:
        while chunk := file.read(CHUNK_SIZE):
            digest.update(chunk)

    return digest.hexdigest()


def extract(archive, target, binary_name):
    """Copy the program, its DLLs and the two models the backend uses."""
    wanted = {binary_name}

    for model in MODELS:
        wanted.add(f"models/{model}.bin")
        wanted.add(f"models/{model}.param")

    with zipfile.ZipFile(archive) as zip_file:
        for member in zip_file.namelist():
            is_dll = member.endswith(".dll") and "/" not in member

            if member not in wanted and not is_dll:
                continue

            destination = target / member
            destination.parent.mkdir(parents=True, exist_ok=True)

            with (
                zip_file.open(member) as source,
                open(destination, "wb") as output,
            ):
                shutil.copyfileobj(source, output)

    # Zip files don't keep the executable permission
    program = target / binary_name
    program.chmod(program.stat().st_mode | 0o111)


def install_realesrgan():
    if is_installed():
        print(f"Real-ESRGAN is already installed in {REALESRGAN_DIR}")
        return

    if sys.platform not in DOWNLOADS:
        print(f"Real-ESRGAN has no download for {sys.platform}. {FALLBACK_NOTE}")
        return

    name, expected_hash = DOWNLOADS[sys.platform]
    print(f"Downloading Real-ESRGAN ({name})")

    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / name

        try:
            download(f"{RELEASE_URL}/{name}", archive)
        except Exception as error:
            print(f"Warning: Real-ESRGAN download failed: {error}")
            print(f"Run npm run setup again when online. {FALLBACK_NOTE}")
            return

        if sha256(archive) != expected_hash:
            print(
                "Warning: the Real-ESRGAN download is damaged "
                "(checksum mismatch)."
            )
            print(f"Run npm run setup again. {FALLBACK_NOTE}")
            return

        # Extract into a staging folder next to the target first, so a
        # crash partway through never leaves a half-filled REALESRGAN_DIR
        REALESRGAN_DIR.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(
            tempfile.mkdtemp(prefix=".realesrgan-", dir=REALESRGAN_DIR.parent)
        )

        try:
            extract(archive, staging, REALESRGAN_BIN.name)
        except Exception as error:
            shutil.rmtree(staging, ignore_errors=True)
            print(f"Warning: extracting Real-ESRGAN failed: {error}")
            print(f"Run npm run setup again. {FALLBACK_NOTE}")
            return

        if REALESRGAN_DIR.exists():
            shutil.rmtree(REALESRGAN_DIR)

        shutil.move(str(staging), str(REALESRGAN_DIR))

    print(f"Real-ESRGAN installed in {REALESRGAN_DIR}")


def install_background_model():
    if BACKGROUND_MODEL_PATH.is_file():
        print(
            "The background removal model is already installed in "
            f"{BACKGROUND_MODEL_PATH.parent}"
        )
        return

    print("Downloading the background removal model (179 MB)")
    BACKGROUND_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Download next to the target, so a failure never leaves a
    # half-written model where the backend looks for it
    with tempfile.TemporaryDirectory(
        prefix=".background-",
        dir=BACKGROUND_MODEL_PATH.parent,
    ) as folder:
        partial = Path(folder) / BACKGROUND_MODEL_PATH.name

        try:
            download(BACKGROUND_MODEL_URL, partial)
        except Exception as error:
            print(f"Warning: background model download failed: {error}")
            print(f"Run npm run setup again when online. {BACKGROUND_NOTE}")
            return

        if sha256(partial) != BACKGROUND_MODEL_HASH:
            print(
                "Warning: the background model download is damaged "
                "(checksum mismatch)."
            )
            print(f"Run npm run setup again. {BACKGROUND_NOTE}")
            return

        os.replace(partial, BACKGROUND_MODEL_PATH)

    print(
        "Background removal model installed in "
        f"{BACKGROUND_MODEL_PATH.parent}"
    )


def main():
    warning = path_warning(Path(__file__).resolve().parent)

    if warning:
        print(warning)

    install_realesrgan()
    install_background_model()


if __name__ == "__main__":
    main()
