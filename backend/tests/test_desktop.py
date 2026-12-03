import base64
import logging
import socket
import sys
import types
import urllib.request

import pytest
from fastapi.testclient import TestClient

import desktop
import main as backend
from test_api import png_bytes


def interface(tmp_path):
    folder = tmp_path / "interface"
    folder.mkdir()
    (folder / "index.html").write_text(
        "<!doctype html><title>Image Studio</title>"
    )
    return folder


def test_serves_interface_and_api_together(tmp_path):
    client = TestClient(desktop.create_app(interface(tmp_path)))

    page = client.get("/")
    assert page.status_code == 200
    assert "<title>Image Studio</title>" in page.text

    assert client.get("/api/status").status_code == 200

    result = client.post(
        "/api/process",
        files={"file": ("photo.png", png_bytes(), "image/png")},
        data={"filename": "desktop", "enhancement_level": "balanced"},
    )
    assert result.status_code == 200
    assert result.headers["content-type"] == "image/webp"


def test_frontend_dir_points_at_the_built_interface():
    assert desktop.frontend_dir().parts[-2:] == ("frontend", "dist")


def test_frontend_dir_inside_a_packaged_app(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop.sys, "_MEIPASS", str(tmp_path), raising=False)

    assert desktop.frontend_dir() == tmp_path / "frontend"


def test_write_image_decodes_base64(tmp_path):
    target = tmp_path / "out.webp"

    desktop.write_image(target, base64.b64encode(b"RIFFdata").decode())

    assert target.read_bytes() == b"RIFFdata"


class FakeWindow:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def create_file_dialog(self, dialog_type, directory="", save_filename=""):
        self.calls.append((dialog_type, directory, save_filename))
        return self.answers.pop(0)


def fake_home(monkeypatch, tmp_path, downloads=True):
    home = tmp_path / "home"
    home.mkdir()

    if downloads:
        (home / "Downloads").mkdir()

    monkeypatch.setattr(desktop.Path, "home", lambda: home)
    return home


def test_save_image_writes_the_chosen_file(monkeypatch, tmp_path):
    home = fake_home(monkeypatch, tmp_path)
    target = tmp_path / "chair.webp"
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow((str(target),))

    saved = api.save_image("chair.webp", base64.b64encode(b"webp").decode())

    assert saved is True
    assert target.read_bytes() == b"webp"
    assert api._window.calls == [(30, str(home / "Downloads"), "chair.webp")]


def test_first_save_opens_home_without_a_downloads_folder(monkeypatch, tmp_path):
    home = fake_home(monkeypatch, tmp_path, downloads=False)
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow(None)

    api.save_image("chair.webp", "eA==")

    assert api._window.calls == [(30, str(home), "chair.webp")]


def test_next_save_opens_the_folder_of_the_last_save(monkeypatch, tmp_path):
    fake_home(monkeypatch, tmp_path)
    shop = tmp_path / "shop"
    shop.mkdir()
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow((str(shop / "chair.webp"),), None)

    api.save_image("chair.webp", "eA==")
    api.save_image("table.webp", "eA==")

    assert api._window.calls[1] == (30, str(shop), "table.webp")


def test_save_image_adds_the_webp_extension(monkeypatch, tmp_path):
    fake_home(monkeypatch, tmp_path)
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow((str(tmp_path / "chair"),))

    assert api.save_image("chair.webp", base64.b64encode(b"x").decode())
    assert (tmp_path / "chair.webp").read_bytes() == b"x"
    assert not (tmp_path / "chair").exists()


def test_save_image_adds_the_png_extension(monkeypatch, tmp_path):
    fake_home(monkeypatch, tmp_path)
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow((str(tmp_path / "chair"),))

    assert api.save_image("chair.png", base64.b64encode(b"x").decode())
    assert (tmp_path / "chair.png").read_bytes() == b"x"


def test_save_image_accepts_a_plain_path(monkeypatch, tmp_path):
    fake_home(monkeypatch, tmp_path)
    target = tmp_path / "chair.webp"
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow(str(target))

    assert api.save_image("chair.webp", base64.b64encode(b"x").decode())
    assert target.read_bytes() == b"x"


def test_cancelled_save_writes_nothing(monkeypatch, tmp_path):
    home = fake_home(monkeypatch, tmp_path)
    api = desktop.DesktopApi(save_dialog=30)
    api._window = FakeWindow(None)

    assert api.save_image("chair.webp", "eA==") is False
    assert list(tmp_path.iterdir()) == [home]
    assert list(home.rglob("*")) == [home / "Downloads"]


def test_local_server_serves_and_stops(tmp_path):
    server = desktop.LocalServer(desktop.create_app(interface(tmp_path)))
    url = server.start()

    assert url.startswith("http://127.0.0.1:")
    with urllib.request.urlopen(f"{url}/api/status", timeout=10) as response:
        assert response.status == 200

    server.stop()
    port = int(url.rsplit(":", 1)[1])
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0


def test_two_servers_get_different_ports(tmp_path):
    app = desktop.create_app(interface(tmp_path))
    first, second = desktop.LocalServer(app), desktop.LocalServer(app)

    try:
        assert first.start() != second.start()
    finally:
        first.stop()
        second.stop()


def test_logging_works_without_a_console(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "log_path", lambda: tmp_path / "logs" / "app.log")
    monkeypatch.setattr(sys, "stderr", None)
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])

    path = desktop.setup_logging()
    logging.getLogger("image_studio").info("hello")

    for handler in root.handlers:
        handler.flush()
    assert "hello" in path.read_text()

    for handler in root.handlers:
        handler.close()


def test_selftest_passes(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "frontend_dir", lambda: interface(tmp_path))
    # Real-ESRGAN counts as bundled, but FSRCNN keeps the test quick; the
    # packaged self-test uses Real-ESRGAN
    monkeypatch.setattr(desktop.setup_tools, "is_installed", lambda: True)
    monkeypatch.setattr(backend, "realesrgan_available", lambda *args: False)
    monkeypatch.setattr(backend, "background_available", lambda: True)

    assert desktop.selftest() == 0


def test_selftest_fails_without_realesrgan(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(desktop, "frontend_dir", lambda: interface(tmp_path))
    monkeypatch.setattr(desktop.setup_tools, "is_installed", lambda: False)

    assert desktop.selftest() == 1
    assert "Real-ESRGAN is not bundled" in caplog.text


def test_selftest_fails_without_the_text_model(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(desktop, "frontend_dir", lambda: interface(tmp_path))
    monkeypatch.setattr(desktop.setup_tools, "is_installed", lambda: True)
    monkeypatch.setattr(backend, "TEXT_MODEL_PATH", tmp_path / "missing.onnx")

    assert desktop.selftest() == 1
    assert "text model is not bundled" in caplog.text


def test_selftest_fails_without_the_background_model(
    monkeypatch, tmp_path, caplog
):
    monkeypatch.setattr(desktop, "frontend_dir", lambda: interface(tmp_path))
    monkeypatch.setattr(desktop.setup_tools, "is_installed", lambda: True)
    monkeypatch.setattr(backend, "background_available", lambda: False)

    assert desktop.selftest() == 1
    assert "background removal model is not bundled" in caplog.text


def test_selftest_fails_without_the_interface(monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "index.html").write_text("<title>Something else</title>")
    monkeypatch.setattr(desktop, "frontend_dir", lambda: empty)

    assert desktop.selftest() == 1


def fail_if_called(*args, **kwargs):
    raise AssertionError("this should not be called")


def prepare_main(monkeypatch, tmp_path, **webview):
    """Run main() against a fake pywebview, logging to tmp_path."""
    log = tmp_path / "logs" / "app.log"
    monkeypatch.setattr(desktop, "log_path", lambda: log)
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    monkeypatch.setattr(desktop, "frontend_dir", lambda: interface(tmp_path))
    # The Windows startup steps have their own tests
    monkeypatch.setattr(desktop, "use_plain_model_paths", lambda: None)
    monkeypatch.setattr(desktop, "check_vulkan", lambda: None)
    monkeypatch.setattr(desktop, "exit_now", fail_if_called)

    fake_webview = types.SimpleNamespace(
        FileDialog=types.SimpleNamespace(SAVE=30),
        screens=[],
        create_window=fail_if_called,
        start=fail_if_called,
    )
    vars(fake_webview).update(webview)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)

    errors = []
    monkeypatch.setattr(desktop, "show_error", errors.append)

    return log, errors


def read_log(log):
    for handler in logging.getLogger().handlers:
        handler.close()

    return log.read_text(encoding="utf-8")


def test_main_returns_1_when_the_server_fails_to_start(monkeypatch, tmp_path):
    log, errors = prepare_main(monkeypatch, tmp_path)

    def raise_runtime_error(self):
        raise RuntimeError("The local server did not start")

    monkeypatch.setattr(desktop.LocalServer, "start", raise_runtime_error)

    assert desktop.main([]) == 1
    assert "The local server did not start" in read_log(log)
    assert len(errors) == 1 and str(log) in errors[0]


def track_server_stops(monkeypatch, events):
    stop = desktop.LocalServer.stop

    def tracked_stop(self):
        events.append("server stopped")
        stop(self)

    monkeypatch.setattr(desktop.LocalServer, "stop", tracked_stop)


def test_main_logs_a_window_error_and_tells_the_user(monkeypatch, tmp_path):
    def broken_window(*args, **kwargs):
        raise RuntimeError("WebView2 is missing")

    log, errors = prepare_main(monkeypatch, tmp_path, create_window=broken_window)
    events = []
    track_server_stops(monkeypatch, events)

    assert desktop.main([]) == 1
    assert events == ["server stopped"]
    assert "WebView2 is missing" in read_log(log)
    assert len(errors) == 1
    assert "couldn't start" in errors[0] and str(log) in errors[0]


def test_main_reports_a_failed_startup_step(monkeypatch, tmp_path):
    log, errors = prepare_main(monkeypatch, tmp_path)

    def broken_step():
        raise OSError("no kernel32")

    monkeypatch.setattr(desktop, "check_vulkan", broken_step)

    assert desktop.main([]) == 1
    assert "no kernel32" in read_log(log)
    assert len(errors) == 1


def test_main_exits_after_the_window_closes(monkeypatch, tmp_path):
    windows = []
    events = []
    log, errors = prepare_main(
        monkeypatch,
        tmp_path,
        screens=[screen(1366, 768)],
        create_window=lambda *args, **kwargs: windows.append(kwargs),
        start=lambda: events.append("window closed"),
    )
    track_server_stops(monkeypatch, events)
    monkeypatch.setattr(desktop, "exit_now", lambda: events.append("exit"))

    assert desktop.main([]) == 0
    assert events == ["window closed", "server stopped", "exit"]
    assert (windows[0]["width"], windows[0]["height"]) == (760, 708)
    assert windows[0]["min_size"] == desktop.MIN_WINDOW_SIZE
    assert errors == []
    read_log(log)


def test_main_selftest_returns_without_exiting(monkeypatch, tmp_path):
    log, errors = prepare_main(monkeypatch, tmp_path)
    monkeypatch.setattr(desktop, "selftest", lambda: 0)

    assert desktop.main(["--selftest"]) == 0
    read_log(log)


def test_error_message_on_macos(monkeypatch):
    commands = []
    monkeypatch.setattr(
        desktop.subprocess, "run", lambda command, **kwargs: commands.append(command)
    )

    desktop.show_error('Not "found" in C:\\logs', "darwin")

    assert commands == [[
        "osascript",
        "-e",
        'display alert "Image Studio" message "Not \\"found\\" in C:\\\\logs"',
    ]]


def test_error_message_on_windows(monkeypatch):
    shown = []
    user32 = types.SimpleNamespace(
        MessageBoxW=lambda *args: shown.append(args)
    )
    fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(user32=user32))
    monkeypatch.setattr(desktop, "ctypes", fake_ctypes)

    desktop.show_error("No window", "win32")

    assert shown == [(None, "No window", "Image Studio", 0x10)]


def screen(width, height):
    return types.SimpleNamespace(width=width, height=height)


def test_window_fits_a_small_screen():
    assert desktop.window_size([screen(1366, 768)]) == (760, 708)
    assert desktop.window_size([screen(800, 600)]) == (740, 600)


def test_window_keeps_its_size_on_a_large_screen():
    assert desktop.window_size([screen(1920, 1080), screen(800, 600)]) == (
        760,
        900,
    )


def test_window_never_gets_smaller_than_its_minimum():
    assert desktop.window_size([screen(400, 500)]) == desktop.MIN_WINDOW_SIZE


def test_window_size_without_screen_information():
    assert desktop.window_size([]) == desktop.WINDOW_SIZE


def non_english_models(monkeypatch, tmp_path):
    folder = tmp_path / "Користувач" / "models"
    monkeypatch.setattr(backend, "MODEL_PATH", folder / "FSRCNN_x2.pb")
    monkeypatch.setattr(backend, "TEXT_MODEL_PATH", folder / "text.onnx")
    monkeypatch.setattr(
        backend, "BACKGROUND_MODEL_PATH", folder / "background.onnx"
    )
    monkeypatch.setattr(backend, "LIGHT_MODEL_PATH", folder / "light.onnx")
    return (
        backend.MODEL_PATH,
        backend.TEXT_MODEL_PATH,
        backend.BACKGROUND_MODEL_PATH,
        backend.LIGHT_MODEL_PATH,
    )


def test_non_english_model_paths_use_short_names(monkeypatch, tmp_path):
    non_english_models(monkeypatch, tmp_path)

    def shorten(path):
        return str(tmp_path / "KORIST~1" / "models" / path.name)

    desktop.use_plain_model_paths("win32", shorten)

    assert backend.MODEL_PATH == tmp_path / "KORIST~1" / "models" / "FSRCNN_x2.pb"
    assert backend.TEXT_MODEL_PATH == tmp_path / "KORIST~1" / "models" / "text.onnx"
    assert (
        backend.BACKGROUND_MODEL_PATH
        == tmp_path / "KORIST~1" / "models" / "background.onnx"
    )
    assert backend.LIGHT_MODEL_PATH == tmp_path / "KORIST~1" / "models" / "light.onnx"


@pytest.mark.parametrize("short", ["", "C:\\Users\\Користувач\\models\\x"])
def test_model_paths_are_kept_without_short_names(
    monkeypatch, tmp_path, caplog, short
):
    original = non_english_models(monkeypatch, tmp_path)

    desktop.use_plain_model_paths("win32", lambda path: short)

    assert (
        backend.MODEL_PATH,
        backend.TEXT_MODEL_PATH,
        backend.BACKGROUND_MODEL_PATH,
        backend.LIGHT_MODEL_PATH,
    ) == original
    assert "may fail" in caplog.text


def test_english_model_paths_are_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(backend, "MODEL_PATH", tmp_path / "FSRCNN_x2.pb")
    monkeypatch.setattr(backend, "TEXT_MODEL_PATH", tmp_path / "text.onnx")
    original = backend.MODEL_PATH, backend.TEXT_MODEL_PATH

    desktop.use_plain_model_paths("win32", fail_if_called)

    assert (backend.MODEL_PATH, backend.TEXT_MODEL_PATH) == original


def test_model_paths_are_kept_outside_windows(monkeypatch, tmp_path):
    original = non_english_models(monkeypatch, tmp_path)

    desktop.use_plain_model_paths("darwin", fail_if_called)

    assert (
        backend.MODEL_PATH,
        backend.TEXT_MODEL_PATH,
        backend.BACKGROUND_MODEL_PATH,
        backend.LIGHT_MODEL_PATH,
    ) == original


def test_short_path_asks_windows_for_the_8_3_name(monkeypatch):
    class Kernel32:
        def GetShortPathNameW(self, path, buffer, size):
            assert path == "C:\\Users\\Користувач"
            short = "C:\\Users\\KORIST~1"

            if buffer is None:
                return len(short) + 1

            buffer.value = short
            return len(short)

    fake_ctypes = types.SimpleNamespace(
        windll=types.SimpleNamespace(kernel32=Kernel32()),
        create_unicode_buffer=desktop.ctypes.create_unicode_buffer,
    )
    monkeypatch.setattr(desktop, "ctypes", fake_ctypes)

    assert desktop.short_path("C:\\Users\\Користувач") == "C:\\Users\\KORIST~1"


def test_short_path_is_empty_when_windows_has_none(monkeypatch):
    kernel32 = types.SimpleNamespace(GetShortPathNameW=lambda *args: 0)
    fake_ctypes = types.SimpleNamespace(
        windll=types.SimpleNamespace(kernel32=kernel32),
        create_unicode_buffer=desktop.ctypes.create_unicode_buffer,
    )
    monkeypatch.setattr(desktop, "ctypes", fake_ctypes)

    assert desktop.short_path("C:\\Users\\Користувач") == ""


class FakeKernel32:
    def __init__(self):
        self.modes = []

    def SetErrorMode(self, mode):
        self.modes.append(mode)


def missing_library(name):
    raise OSError(f"{name}.dll not found")


def test_without_vulkan_ai_enhance_uses_the_fallback(monkeypatch):
    monkeypatch.setattr(backend, "realesrgan_available", lambda *args: True)
    kernel32 = FakeKernel32()

    desktop.check_vulkan("win32", load=missing_library, kernel32=kernel32)

    assert backend.realesrgan_available() is False
    assert backend.realesrgan_available("realesrgan-x4plus-anime") is False
    assert kernel32.modes == [0x0001 | 0x8000]


def available(*args):
    return True


def test_with_vulkan_realesrgan_is_kept(monkeypatch):
    monkeypatch.setattr(backend, "realesrgan_available", available)
    kernel32 = FakeKernel32()

    desktop.check_vulkan("win32", load=lambda name: object(), kernel32=kernel32)

    assert backend.realesrgan_available is available
    assert kernel32.modes == [0x0001 | 0x8000]


def test_vulkan_is_not_checked_outside_windows(monkeypatch):
    monkeypatch.setattr(backend, "realesrgan_available", available)
    kernel32 = FakeKernel32()

    desktop.check_vulkan("darwin", load=missing_library, kernel32=kernel32)

    assert backend.realesrgan_available is available
    assert kernel32.modes == []
