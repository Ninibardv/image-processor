# Image Studio

Image Studio prepares product photos for an online catalog. It places each
photo on a clean white canvas at the size you choose, can sharpen and
enhance it, optionally with AI upscaling, and saves the result as a
lightweight WebP or PNG file.

It runs on your own computer, as an installed desktop app or from the source
code, so photos never leave your machine.

**Version 1.0.0** · Windows 10/11 (64-bit) · macOS 13 Ventura or newer (Intel
and Apple Silicon)

## Features

- **Upload:** click, drag and drop, or paste an image (JPG, PNG or WebP, up
  to 10 MB).
- **Output size:** 200 to 3000 px, default 3000 × 3000. The product is
  centred on a white background.
- **Remove Background:** cuts the product out with an AI model and saves it
  on a transparent background instead of white.
- **Enhancement levels:**
  - **Natural:** light correction.
  - **Balanced:** the recommended setting.
  - **Strong:** extra sharpness.
  - **AI Enhance:** 4× upscaling with Real-ESRGAN before export, for the
    sharpest detail. Where Real-ESRGAN can't run (no graphics card, as on
    Vercel), it uses Real-ESRGAN's light 4× model on the processor, a few
    seconds per photo and close in quality; the basic 2× upscaler is the
    last resort. The app says which one made the image.
- **Sharpen Text & Logos:** finds lettering automatically during AI
  Enhance and checks it with OCR. Text is never allowed to come out
  wrong: where the AI drew different letters from the photo (on a soft
  photo "Panasonic" came out "Panaoonio", "6.5x150" became "6.6x150"), or
  where the text is too small to check, it is taken from the photo
  itself, enlarged: soft, but right. Text that reads the same stays crisp,
  and large text is redrawn crisper still.
- **File name and format:** the output name is filled in from the uploaded
  file. Export as WebP (smaller files) or PNG (lossless, opens everywhere);
  both keep transparency.
- **Save location:** the desktop app always asks where to save. In a
  browser, Chrome and Edge ask too; other browsers download to the
  downloads folder, unless their settings ask where to save each download.

## Two ways to use it

| | Desktop app | From source |
|---|---|---|
| For | Everyday users | Developers, or anyone without an installer |
| Needs | Nothing; everything is inside the installer | Node.js and uv |
| Start | Double-click the app | Double-click a launcher or run `npm run dev` |
| Opens in | Its own window | Your web browser |

### 1. Desktop app (recommended)

The installers contain everything: Python, the image engine and the AI
models. No internet connection or admin password is needed.

| System | Installer |
|---|---|
| Windows 10/11, 64-bit | `Image Studio Setup 1.0.0.exe` (about 95 MB) |
| Mac with an Intel chip | `Image Studio 1.0.0 (Intel).dmg` (about 160 MB) |
| Mac with an M-series chip | `Image Studio 1.0.0 (Apple Silicon).dmg` |

The installers aren't stored in this repository. You get them from whoever
builds them, or build them yourself (see [Building the
installers](#building-the-installers)).

**Windows:** run the setup file, then click Next and Install. It installs for
your user only, with a Start-menu entry and an optional desktop shortcut.

**Mac:** open the `.dmg` and drag Image Studio into Applications. If that
asks for a password, drag it into your own Applications folder or onto the
Desktop instead; it works from anywhere.

The installers aren't code-signed yet, so on first launch:

- **Windows** may show "Windows protected your PC". Choose **More info →
  Run anyway**.
- **macOS** may say the app can't be opened. Open **System Settings →
  Privacy & Security** and choose **Open Anyway**.

The full guide for people receiving the installers is
[installer/INSTALL.txt](installer/INSTALL.txt).

### 2. From source

Install once:

1. **Node.js:** the LTS version from [nodejs.org](https://nodejs.org).
2. **uv:** installs and manages Python for this project, so you don't need
   to install Python yourself.
   - macOS, in Terminal:

     ```
     curl -LsSf https://astral.sh/uv/install.sh | sh
     ```

   - Windows, in PowerShell:

     ```
     powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
     ```

   Open a new terminal window afterwards so `uv` is found.
3. **The code:** `git clone https://github.com/Ninibardv/image-processor.git`,
   or in GitHub Desktop: File → Clone repository.

Then double-click the launcher in the project folder:

- macOS: `Start Image Studio.command`
- Windows: `Start Image Studio.bat`

The first start installs everything (Python 3.13, the packages,
Real-ESRGAN and the background removal model, about 330 MB), which takes a
few minutes; later starts take
seconds. The app opens in your browser. Keep the launcher window open while
you use the app, and close it to stop. After a `git pull`, the launcher
installs any new packages automatically.

If the project was downloaded as a ZIP instead of cloned, the system may ask
before the first start:

- **macOS 13 or 14:** right-click the launcher and choose Open.
- **macOS 15 or newer:** double-click the launcher once, then open System
  Settings → Privacy & Security and choose Open Anyway.
- **Windows:** choose More info → Run anyway.

**From a terminal instead:**

```
cd frontend
npm run setup
npm run dev
```

`npm run setup` is needed the first time only; run it again to update the
packages or to retry the Real-ESRGAN or background model download. `npm run dev` starts the
backend (`[api]`) and the web app (`[web]`) together and opens the browser.
Ctrl+C stops both.

## Online version (Vercel)

`vercel.json` deploys the web app and the backend as one Vercel project
with two services: `frontend` (the Vite build) at `/`, and `backend` (the
FastAPI app) at `/api`. Vercel passes the full path (`/api/process`) on,
so the backend answers both with and without the `/api` prefix. The backend's build runs `setup_tools.py`,
which downloads the background removal model; Real-ESRGAN has no Linux
build and needs a GPU, so AI Enhance online uses the light 4× model.

- Vercel accepts uploads up to 4.5 MB. The web app re-encodes bigger photos
  in the browser (WebP, quality 95, smaller only when that isn't enough)
  before sending them; locally there is no limit.
- In the Vercel project settings, leave Root Directory empty: the services
  set their own folders and build commands.
- Run both services as Vercel does with `vercel dev` (needs uv).

## Building the installers

Each installer is built on its own kind of computer: Windows on a Windows
PC, the Intel `.dmg` on an Intel Mac, the Apple Silicon `.dmg` on an
M-series Mac. From the project folder:

```
uv run --directory backend --group desktop python ../installer/build_installer.py
```

The script:

1. builds the interface;
2. bundles the app with PyInstaller;
3. runs the packaged app's self-test;
4. makes the installer in `installers/<version>/`, next to `INSTALL.txt`.

Windows also needs Inno Setup 6. [BUILDING.md](BUILDING.md) has the
details, plus a one-prompt instruction for building with Claude Code.

## Troubleshooting

- **Something went wrong in the desktop app:** the log file is at
  `%LOCALAPPDATA%\Image Studio\logs\app.log` (Windows) or
  `~/Library/Logs/Image Studio/app.log` (Mac).
- **Windows: the app window stays blank (Windows 10):** install the Microsoft
  Edge WebView2 Runtime from microsoft.com.
- **From source: the app closes right away or port 8000 is already in
  use:** another program, or a second Image Studio window, uses port 8000.
  Close it and start again.
- **Windows: "running scripts is disabled on this system"** when typing
  `npm` in PowerShell. Use the launcher or Command Prompt instead, or allow
  scripts once with `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
- **Windows, from source: AI Enhance fails when the project folder path has
  non-English letters,** for example a Georgian or Cyrillic user name.
  OpenCV can't load its models from such paths. Move the project to a plain
  path such as `C:\Projects\image-processor`; setup warns about this. The
  desktop app usually works around it by itself; if it can't, it says so
  in its log file.
- **Windows on ARM** (Snapdragon laptops): OpenCV has no ARM build, so use
  64-bit Intel Python, which Windows runs in emulation. Before the first
  start, run this in the `backend` folder:

  ```
  uv venv --python cpython-3.13-windows-x86_64-none
  ```

- **macOS 12 or older** isn't supported: the OpenCV version this project
  uses needs macOS 13.
- **The Real-ESRGAN download failed or was blocked:** the app still works,
  with the light 4× model. Start again while online, or install it by hand.
  1. Download `realesrgan-ncnn-vulkan-20220424-macos.zip` or
     `realesrgan-ncnn-vulkan-20220424-windows.zip` from the
     [Real-ESRGAN v0.2.5.0 release](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0).
  2. Extract its contents into `backend/tools/realesrgan/`, so the program
     sits directly in that folder next to its `models` folder.
  3. On macOS, then run:

     ```
     chmod +x backend/tools/realesrgan/realesrgan-ncnn-vulkan
     xattr -dr com.apple.quarantine backend/tools/realesrgan
     ```

- **The background model download failed or was blocked:** everything else
  works; Remove background stays switched off. Start again while online, or
  download
  [`isnet-general-use.onnx`](https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx)
  and put it in `backend/tools/background/`.

## Project structure

```
backend/                    FastAPI image processing API (Python 3.13, uv)
  main.py                   image processing: enhancement, AI upscaling, export
  desktop.py                desktop app: local server + native window
  setup_tools.py            downloads Real-ESRGAN and the background model
  models/                   light 4× AI model, FSRCNN upscaler, text detection
                            and reading
  tests/                    pytest suite
frontend/                   React + Vite interface
installer/                  installer build script, Windows recipe, INSTALL.txt
Start Image Studio.command  macOS launcher (run from source)
Start Image Studio.bat      Windows launcher (run from source)
BUILDING.md                 how to build the installers
vercel.json                 Vercel deployment (online version)
process.py                  separate background-removal batch script
```

## Development

- `backend/` serves the API on http://127.0.0.1:8000. Python packages are
  pinned in `pyproject.toml` and `uv.lock`; change them with `uv add`. The
  packaging tools are in the separate `desktop` dependency group.
- `frontend/` is the React + Vite interface. In development, Vite forwards
  `/api/...` requests to the backend.

Tests:

```
cd backend && uv run pytest
uv run --directory backend --group desktop pytest ../installer
cd frontend && npm test && npm run lint
```

The second command runs from the project folder.

GitHub Actions runs the setup and these tests on Windows, Apple Silicon and
Intel macOS for pull requests, pushes to `main` and on demand.

## process.py

A separate batch script, not used by the app. It removes backgrounds from
the images in `input/` and saves transparent WebP files to `output/`. Run it
from the project folder:

```
uv run --no-project --python 3.13 --with "rembg[cpu]" python process.py
```

uv installs rembg in its own environment the first time. It can't share the
backend's environment because it needs a newer numpy than the backend's
OpenCV allows.

## Credits

- [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) by Xintao Wang et
  al., used through its ncnn/Vulkan release for AI upscaling, and its
  `realesr-general-x4v3` model (converted to ONNX) as the light 4× model.
- [OpenCV](https://opencv.org): the FSRCNN super-resolution model, and
  from the OpenCV model zoo the PP-OCRv3 text detection model and the
  English CRNN text reader that checks the AI didn't invent letters.
- [IS-Net](https://github.com/xuebinqin/DIS) by Xuebin Qin et al. for
  background removal, using the `isnet-general-use` model published by
  [rembg](https://github.com/danielgatis/rembg).
- [pywebview](https://pywebview.flowrl.com) for the desktop window and
  [PyInstaller](https://pyinstaller.org) and [Inno
  Setup](https://jrsoftware.org/isinfo.php) for packaging.

See each project for its license.
