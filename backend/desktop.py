"""Image Studio as a desktop app.

Serves the backend (under /api) and the built interface from one local
server that only this computer can reach, and shows it in a native window.
"""

import argparse
import base64
import ctypes
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from io import BytesIO
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from PIL import Image

import main as backend
import setup_tools

APP_NAME = "Image Studio"

STARTUP_TIMEOUT = 30
WINDOW_SIZE = (760, 900)
MIN_WINDOW_SIZE = (420, 600)
# Room for the taskbar or menu bar
SCREEN_MARGIN = 60

# SetErrorMode: no system error boxes, for us and our child processes
SEM_FAILCRITICALERRORS = 0x0001
SEM_NOOPENFILEERRORBOX = 0x8000

logger = logging.getLogger("image_studio")


def frontend_dir():
    """The built interface: bundled next to the code in a packaged app."""
    bundle = getattr(sys, "_MEIPASS", None)

    if bundle:
        return Path(bundle) / "frontend"

    return Path(__file__).resolve().parent.parent / "frontend" / "dist"


def create_app(interface_dir):
    app = FastAPI(title=APP_NAME)
    app.mount("/api", backend.app)
    app.mount(
        "/",
        StaticFiles(directory=interface_dir, html=True),
        name="interface",
    )

    return app


def write_image(path, data):
    """Write base64 image data from the interface to path."""
    Path(path).write_bytes(base64.b64decode(data))


class DesktopApi:
    """Functions the interface calls through window.pywebview.api."""

    def __init__(self, save_dialog):
        self._save_dialog = save_dialog
        # Set once the window exists; private so pywebview doesn't expose it
        self._window = None
        # Where the last image was saved
        self._folder = None

    def _start_folder(self):
        if self._folder:
            return self._folder

        downloads = Path.home() / "Downloads"
        return downloads if downloads.is_dir() else Path.home()

    def save_image(self, filename, data):
        chosen = self._window.create_file_dialog(
            self._save_dialog,
            directory=str(self._start_folder()),
            save_filename=filename,
        )

        if not chosen:
            return False

        # A tuple of paths on some systems, a single path on others
        path = Path(chosen if isinstance(chosen, str) else chosen[0])

        # The format the interface asked for, e.g. .png
        if not path.suffix:
            path = path.with_suffix(Path(filename).suffix or ".webp")

        write_image(path, data)
        self._folder = path.parent

        return True


class LocalServer:
    """Runs an app on 127.0.0.1 on a free port in a background thread."""

    def __init__(self, app):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.bind(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.socket.getsockname()[1]}"
        # log_config=None: packaged apps have no console to log to; our
        # own handlers (setup_logging) receive uvicorn's messages
        self.server = uvicorn.Server(uvicorn.Config(app, log_config=None))
        self.thread = threading.Thread(
            target=self.server.run,
            kwargs={"sockets": [self.socket]},
            daemon=True,
        )

    def start(self):
        self.thread.start()
        deadline = time.monotonic() + STARTUP_TIMEOUT

        while not self.server.started:
            if not self.thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("The local server did not start")

            time.sleep(0.05)

        return self.url

    def stop(self):
        self.server.should_exit = True

        if self.thread.is_alive():
            self.thread.join(timeout=10)

        self.socket.close()


def log_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        return base / APP_NAME / "logs" / "app.log"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / APP_NAME / "app.log"

    return Path.home() / ".local" / "state" / APP_NAME / "app.log"


def setup_logging():
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(path, encoding="utf-8")]

    # A packaged Windows app has no console
    if sys.stderr:
        handlers.append(logging.StreamHandler())

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )

    return path


def short_path(path):
    """The Windows short (8.3) form of an existing path; "" if it has none."""
    kernel32 = ctypes.windll.kernel32
    size = kernel32.GetShortPathNameW(str(path), None, 0)

    if not size:
        return ""

    buffer = ctypes.create_unicode_buffer(size)

    if not kernel32.GetShortPathNameW(str(path), buffer, size):
        return ""

    return buffer.value


def use_plain_model_paths(platform=sys.platform, shorten=short_path):
    """OpenCV on Windows can't open models under non-English paths, such as
    a user folder with a non-English name: use their short names instead."""
    if platform != "win32":
        return

    for name in (
        "MODEL_PATH",
        "TEXT_MODEL_PATH",
        "BACKGROUND_MODEL_PATH",
        "LIGHT_MODEL_PATH",
        "TEXT_READER_PATH",
    ):
        path = getattr(backend, name)

        if str(path).isascii():
            continue

        short = shorten(path)

        if short and short.isascii():
            setattr(backend, name, Path(short))
            logger.info("Using the short path %s for %s", short, path)
        else:
            logger.warning(
                "%s has non-English characters and no short name: AI "
                "Enhance's text sharpening, basic upscaler and background "
                "removal may fail",
                path,
            )


def check_vulkan(platform=sys.platform, load=None, kernel32=None):
    """Real-ESRGAN needs a Vulkan driver; without one, Windows would show
    a "vulkan-1.dll was not found" box on every AI Enhance run."""
    if platform != "win32":
        return

    load = load or ctypes.WinDLL
    kernel32 = kernel32 or ctypes.windll.kernel32
    kernel32.SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX)

    try:
        load("vulkan-1")
    except OSError:
        logger.warning("No Vulkan driver: AI Enhance uses the basic upscaler")
        backend.realesrgan_available = lambda *args: False


def window_size(screens):
    """The window size, made smaller to fit the primary screen."""
    if not screens:
        return WINDOW_SIZE

    screen = screens[0]
    width = min(WINDOW_SIZE[0], screen.width - SCREEN_MARGIN)
    height = min(WINDOW_SIZE[1], screen.height - SCREEN_MARGIN)

    return max(width, MIN_WINDOW_SIZE[0]), max(height, MIN_WINDOW_SIZE[1])


def show_error(text, platform=sys.platform):
    """A native message box, for when the window can't open."""
    try:
        if platform == "win32":
            ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
        elif platform == "darwin":
            text = text.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run([
                "osascript",
                "-e",
                f'display alert "{APP_NAME}" message "{text}"',
            ])
    except Exception:
        logger.exception("Could not show the error message")


def exit_now():
    """Exit without waiting for an AI Enhance run the user left behind."""
    logging.shutdown()
    os._exit(0)


def multipart(fields, filename, data, content_type):
    """Encode form fields and one file the way a browser would."""
    boundary = uuid.uuid4().hex
    parts = [
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()
        for name, value in fields.items()
    ]
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; '
            f'filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode()
        + data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())

    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def selftest():
    """Check a packaged app end to end without a window; 0 means passed."""
    server = LocalServer(create_app(frontend_dir()))

    try:
        url = server.start()

        with urllib.request.urlopen(f"{url}/", timeout=30) as response:
            if b"<title>Image Studio</title>" not in response.read():
                raise RuntimeError("The interface is not being served")

        with urllib.request.urlopen(f"{url}/api/status", timeout=30) as response:
            logger.info("Engines: %s", response.read().decode())

        # The files themselves: /api/status also needs a Vulkan driver
        if not setup_tools.is_installed():
            raise RuntimeError("Real-ESRGAN is not bundled")

        if not backend.TEXT_MODEL_PATH.is_file():
            raise RuntimeError("The text model is not bundled")

        if not backend.background_available():
            raise RuntimeError("The background removal model is not bundled")

        image = BytesIO()
        Image.new("RGB", (64, 48), "#3366cc").save(image, format="PNG")

        for level in ("balanced", "ai"):
            body, content_type = multipart(
                {"filename": "selftest", "enhancement_level": level},
                "selftest.png",
                image.getvalue(),
                "image/png",
            )
            request = urllib.request.Request(
                f"{url}/api/process",
                data=body,
                headers={"Content-Type": content_type},
            )

            with urllib.request.urlopen(request, timeout=600) as response:
                result = response.read()
                engine = response.headers.get("X-AI-Engine", "-")

            if result[:4] != b"RIFF" or result[8:12] != b"WEBP":
                raise RuntimeError(f"{level}: the result is not a WebP image")

            logger.info("%s: OK (engine %s)", level, engine)
    except Exception:
        logger.exception("Self-test failed")
        return 1
    finally:
        server.stop()

    logger.info("Self-test passed")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="check the app without opening a window",
    )
    # Ignore anything else the system passes when it opens the app
    args, _ = parser.parse_known_args(argv)

    log_file = setup_logging()
    logger.info("%s starting, log file %s", APP_NAME, log_file)

    server = None

    try:
        # Before the self-test too, so it checks them in the packaged app
        use_plain_model_paths()
        check_vulkan()

        if args.selftest:
            return selftest()

        # Only the window needs pywebview
        import webview

        server = LocalServer(create_app(frontend_dir()))
        url = server.start()

        api = DesktopApi(save_dialog=webview.FileDialog.SAVE)
        width, height = window_size(webview.screens)
        api._window = webview.create_window(
            APP_NAME,
            url,
            js_api=api,
            width=width,
            height=height,
            min_size=MIN_WINDOW_SIZE,
        )
        webview.start()
    except Exception:
        logger.exception("Could not start %s", APP_NAME)
        show_error(
            f"{APP_NAME} couldn't start. Details are in the log file "
            f"{log_file}"
        )
        return 1
    finally:
        if server is not None:
            server.stop()

    exit_now()
    return 0


if __name__ == "__main__":
    sys.exit(main())
