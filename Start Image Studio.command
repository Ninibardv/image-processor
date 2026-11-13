#!/bin/bash
# Double-click in Finder to start Image Studio

cd "$(dirname "$0")/frontend" || exit 1

# In case the shell profile doesn't add the usual install places
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

pause() {
  echo
  read -r -n 1 -s -p "Press any key to close this window"
  echo
}

missing=0

if ! command -v node >/dev/null; then
  echo "Node.js is not installed: https://nodejs.org"
  missing=1
fi

if ! command -v uv >/dev/null; then
  echo "uv is not installed: https://docs.astral.sh/uv/getting-started/installation/"
  missing=1
fi

if [ "$missing" = 1 ]; then
  pause
  exit 1
fi

# First start, Real-ESRGAN or the background model still missing, or new
# packages since the last run: install what's needed
if [ ! -d node_modules ] || [ ! -d ../backend/.venv ] \
  || [ ! -d ../backend/tools/realesrgan ] \
  || [ ! -f ../backend/tools/background/isnet-general-use.onnx ] \
  || [ package-lock.json -nt node_modules/.package-lock.json ]; then
  if ! npm run setup; then
    echo "Setup failed, see the messages above."
    pause
    exit 1
  fi
fi

npm run dev
