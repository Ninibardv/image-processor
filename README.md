# Image Studio

Prepares product photos for the web: centres the image on a white canvas at
the chosen size, optionally enhances it (standard levels or AI upscaling) and
exports it as WebP.

## Supported computers

- macOS 13 Ventura or newer, Intel or Apple Silicon
- Windows 10 or 11, 64-bit

AI Enhance uses Real-ESRGAN, which needs a graphics card with Vulkan support:
every supported Mac has one, as do most Windows PCs from recent years. Where
Real-ESRGAN can't run, AI Enhance uses a basic 2× upscaler instead, and the
app says which one made each image.

## Install once

1. **Node.js**: the LTS version from [nodejs.org](https://nodejs.org).
2. **uv**: installs and manages Python for this project, so you don't need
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
3. **The code**: `git clone https://github.com/Ninibardv/image-processor.git`,
   or in GitHub Desktop: File → Clone repository.

## Start

Double-click the launcher in the project folder:

- macOS: `Start Image Studio.command`
- Windows: `Start Image Studio.bat`

The first start installs everything (Python 3.13, the packages and
Real-ESRGAN, about 150 MB), which takes a few minutes. Later starts take
seconds. The app opens in your browser. Keep the launcher window open while
you use the app; close it to stop.

After updating the code (`git pull`), the launcher installs any new
packages automatically before starting; from a terminal you can instead run
`npm run setup` again yourself.

If the project was downloaded as a ZIP instead of cloned, the system may ask
before the first start:

- **macOS 13 or 14**: right-click the launcher and choose Open.
- **macOS 15 or newer**: right-click → Open no longer works (Gatekeeper
  ignores it since Sequoia). Double-click the launcher once, then open
  System Settings → Privacy & Security, scroll to the blocked-app notice
  and choose Open Anyway.
- **Windows**: choose More info → Run anyway.

### From a terminal

```
cd frontend
npm run setup
npm run dev
```

`npm run setup` is needed the first time only. Run it again to update the
packages or to retry the Real-ESRGAN download. `npm run dev` starts the
backend (`[api]`) and the web app (`[web]`) together and opens the browser;
Ctrl+C stops both.

## Desktop app

Image Studio can also be installed as a normal program, with nothing else
to set up: `Image Studio Setup <version>.exe` on Windows and a `.dmg` on
Mac. How to build them: [BUILDING.md](BUILDING.md). How to install them:
[installer/INSTALL.txt](installer/INSTALL.txt).

## Troubleshooting

- **The app closes right away / port 8000 is already in use**: another
  program (or a second Image Studio window) uses port 8000; close it and
  start again.
- **Windows: "running scripts is disabled on this system"** when typing
  `npm` in PowerShell. Use the launcher or Command Prompt instead, or allow
  scripts once with `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
- **Windows: AI Enhance fails when the project folder path has non-English
  letters**, for example a Georgian or Cyrillic user name. OpenCV can't load
  its models from such paths. Move the project to a plain path such as
  `C:\Projects\image-processor`. Setup warns about this.
- **Windows on ARM** (Snapdragon laptops): OpenCV has no ARM build, so use
  64-bit Intel Python, which Windows runs in emulation. Before the first
  start, run this in the `backend` folder:

  ```
  uv venv --python cpython-3.13-windows-x86_64-none
  ```

- **macOS 12 or older** isn't supported: the OpenCV version this project
  uses needs macOS 13.
- **The Real-ESRGAN download failed or was blocked**: the app still works,
  with the basic upscaler. Start again while online, or install it by hand:
  download `realesrgan-ncnn-vulkan-20220424-macos.zip` or
  `realesrgan-ncnn-vulkan-20220424-windows.zip` from the
  [Real-ESRGAN v0.2.5.0 release](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0)
  and extract its contents into `backend/tools/realesrgan/`, so the program
  sits directly in that folder next to its `models` folder. On macOS, then
  run:

  ```
  chmod +x backend/tools/realesrgan/realesrgan-ncnn-vulkan
  xattr -dr com.apple.quarantine backend/tools/realesrgan
  ```

## process.py

A separate batch script, not used by the app: it removes backgrounds from the
images in `input/` and saves transparent WebP files to `output/`. Run it from
the project folder:

```
uv run --no-project --python 3.13 --with "rembg[cpu]" python process.py
```

uv installs rembg in its own environment the first time. It can't share the
backend's environment because it needs a newer numpy than the backend's
OpenCV allows.

## Development

- `backend/`: FastAPI image processing API on http://127.0.0.1:8000. Python
  packages are pinned in `pyproject.toml` and `uv.lock`; change them with
  `uv add`.
- `frontend/`: React + Vite interface. In development, Vite forwards
  `/api/...` requests to the backend.

Tests:

```
cd backend && uv run pytest
cd frontend && npm test && npm run lint
```
