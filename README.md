# Image Studio

Prepares product photos for the web: centres the image on a white canvas at
the chosen size, optionally enhances it (standard levels or AI upscaling) and
exports it as WebP.

- `frontend/` – React + Vite interface, http://localhost:5173
- `backend/` – FastAPI image processing API, http://localhost:8000

Works on macOS and Windows.

## Requirements

- **Python 3.12 or 3.13.** Not 3.14: the pinned OpenCV needs numpy < 2.3,
  which has no Python 3.14 build, so pip would try to compile it and fail.
  - Windows: install from [python.org](https://www.python.org/downloads/), or
    with the Python install manager run `py install 3.13`. Use `py`, not
    `python`, which may open the Microsoft Store instead.
- **Node.js 20.19+ or 22.12+**
- **Git** or GitHub Desktop
- For the best AI quality: a GPU with Vulkan support (see step 4)

## Setup

### 1. Get the code

```
git clone https://github.com/Ninibardv/image-processor.git
cd image-processor
```

Or in GitHub Desktop: File → Clone repository.

### 2. Backend

The environment must be `backend/.venv`, because `npm run dev` looks for it
there.

macOS:

```
cd backend
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd ..
```

Windows (PowerShell):

```
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
cd ..
```

`requirements.txt` installs `opencv-contrib-python`. Don't add plain
`opencv-python` next to it: the two conflict, and the fallback upscaler only
exists in the contrib version.

### 3. Frontend

```
cd frontend
npm install
```

### 4. Real-ESRGAN (optional, recommended)

Not included in the repository. Without it the app still works, but AI
Enhance falls back to a weaker 2× upscaler and Sharpen Text & Logos does
nothing.

Download the zip for your system from the
[Real-ESRGAN v0.2.5.0 release](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0):

- macOS: `realesrgan-ncnn-vulkan-20220424-macos.zip`
- Windows: `realesrgan-ncnn-vulkan-20220424-windows.zip`

Extract its contents into `backend/tools/realesrgan/` so the program sits
directly in that folder:

```
backend/tools/realesrgan/
├── realesrgan-ncnn-vulkan      Windows: realesrgan-ncnn-vulkan.exe and vcomp140*.dll
└── models/
    ├── realesrgan-x4plus.bin / .param
    └── realesrgan-x4plus-anime.bin / .param
```

Windows "Extract All" adds a folder named after the zip, so move its contents
up one level.

On macOS, allow the program to run:

```
chmod +x backend/tools/realesrgan/realesrgan-ncnn-vulkan
xattr -dr com.apple.quarantine backend/tools/realesrgan
```

The models folder is the same on both systems; only the program differs.

## Run

```
cd frontend
npm run dev
```

This starts both servers in one terminal, with their output prefixed `[api]`
and `[web]`, and Ctrl+C stops both. Open http://localhost:5173.

To start them separately, use `npm run dev:api` and `npm run dev:web`.

Port 5173 must be free: the backend only accepts requests from that address,
so the dev server stops instead of moving to another port.

## process.py

A separate batch script, not used by the app. It removes backgrounds from
images in `input/` and saves transparent WebP files to `output/`.

It needs `rembg[cpu]` in its own environment, not `backend/.venv`: rembg
requires numpy 2.3 or newer, which breaks the backend's OpenCV. From the
repository root:

macOS:

```
python3.13 -m venv .venv-process
.venv-process/bin/python -m pip install "rembg[cpu]"
.venv-process/bin/python process.py
```

Windows (PowerShell):

```
py -3.13 -m venv .venv-process
.\.venv-process\Scripts\python -m pip install "rembg[cpu]"
.\.venv-process\Scripts\python process.py
```
