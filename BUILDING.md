# Building the installers

Image Studio ships as a desktop app:

- `Image Studio Setup <version>.exe` for Windows;
- `Image Studio <version> (Intel).dmg` and
  `Image Studio <version> (Apple Silicon).dmg` for Macs.

Each installer is built on that kind of computer: a Windows PC, an Intel
Mac or an Apple Silicon (M-series) Mac. The result goes to
`installers/<version>/` together with `INSTALL.txt`, the guide for the
people you give it to.

## Requirements

- Node.js and uv, the same as for development (see README).
- Windows only: Inno Setup 6
  (`winget install --id JRSoftware.InnoSetup -e --scope user`, which
  needs no admin rights). The build finds it in Program Files or in
  `%LOCALAPPDATA%\Programs\Inno Setup 6`.

## Build

From the project folder:

```
uv run --directory backend --group desktop python ../installer/build_installer.py
```

The script:

1. builds the interface;
2. downloads Real-ESRGAN if needed;
3. packages the app with PyInstaller;
4. runs the packaged app's self-test;
5. makes the installer.

It takes about 3–5 minutes on a Mac. If the self-test fails, the app's log
is at `~/Library/Logs/Image Studio/app.log` (Mac) or
`%LOCALAPPDATA%\Image Studio\logs\app.log` (Windows).

The version comes from `version` in `backend/pyproject.toml`.

## Build with Claude in one prompt

Open Claude Code in this project folder and paste:

> Build the Image Studio installer for this computer by following
> BUILDING.md. Install anything it lists as missing first (ask me before
> installing). Run the build command, don't edit backend/main.py, and if
> it fails show me the error and the app log. When it succeeds, tell me
> the installer's path and size. Don't commit or push anything.

## Testing an installer

Install it as described in `installer/INSTALL.txt`, then check that:

1. the app opens in its own window;
2. a Balanced image and an AI Enhance image generate;
3. "Generate & Download" opens a Save dialog and saves the file.
