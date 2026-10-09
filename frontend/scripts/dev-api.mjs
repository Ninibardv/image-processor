// Starts the backend with the Python from backend/.venv, which sits
// in Scripts\ on Windows and in bin/ on macOS and Linux
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const backend = fileURLToPath(new URL('../../backend/', import.meta.url))
const python = process.platform === 'win32'
  ? join(backend, '.venv', 'Scripts', 'python.exe')
  : join(backend, '.venv', 'bin', 'python')

if (!existsSync(python)) {
  console.error(`No Python environment at ${python}`)
  console.error('Create it first, see "Setup" in README.md')
  process.exit(1)
}

const api = spawn(
  python,
  ['-m', 'uvicorn', 'main:app', '--reload', '--port', '8000'],
  { cwd: backend, stdio: 'inherit' },
)

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => api.kill(signal))
}

api.on('exit', (code) => process.exit(code ?? 0))
