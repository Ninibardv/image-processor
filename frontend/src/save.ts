// In the desktop app, pywebview exposes backend/desktop.py's DesktopApi
type DesktopApi = {
  save_image(filename: string, data: string): Promise<boolean>;
};

declare global {
  interface Window {
    pywebview?: { api: DesktopApi };
  }
}

const CHUNK_SIZE = 0x8000;

export function toBase64(bytes: Uint8Array): string {
  let binary = "";

  for (let i = 0; i < bytes.length; i += CHUNK_SIZE) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK_SIZE));
  }

  return btoa(binary);
}

// Native Save dialog in the desktop app, a download in a browser.
// Resolves false when the user cancels the dialog
export async function saveImage(
  image: Blob,
  filename: string
): Promise<boolean> {
  const desktop = globalThis.window?.pywebview?.api;

  if (desktop) {
    const bytes = new Uint8Array(await image.arrayBuffer());
    return desktop.save_image(filename, toBase64(bytes));
  }

  const url = URL.createObjectURL(image);
  const link = document.createElement("a");

  link.href = url;
  link.download = filename;

  document.body.appendChild(link);
  link.click();
  link.remove();

  setTimeout(() => URL.revokeObjectURL(url), 1000);

  return true;
}
