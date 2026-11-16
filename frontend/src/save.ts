// In the desktop app, pywebview exposes backend/desktop.py's DesktopApi
type DesktopApi = {
  save_image(filename: string, data: string): Promise<boolean>;
};

type SaveFilePickerOptions = {
  suggestedName?: string;
  types?: { description: string; accept: Record<string, string[]> }[];
};

declare global {
  interface Window {
    pywebview?: { api: DesktopApi };
    // File System Access API: Chrome and Edge, over https or localhost
    showSaveFilePicker?: (
      options?: SaveFilePickerOptions
    ) => Promise<FileSystemFileHandle>;
  }
}

const CHUNK_SIZE = 0x8000;

const FILE_TYPES: Record<string, { description: string; type: string }> = {
  ".png": { description: "PNG image", type: "image/png" },
  ".webp": { description: "WebP image", type: "image/webp" },
};

export function toBase64(bytes: Uint8Array): string {
  let binary = "";

  for (let i = 0; i < bytes.length; i += CHUNK_SIZE) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK_SIZE));
  }

  return btoa(binary);
}

// Browsers only show their Save dialog straight after a click, so ask
// before processing. Resolves to the chosen file, null when the user
// cancels, or undefined when the browser can't ask (it downloads
// instead). The desktop app asks after processing, in saveImage
export async function chooseSaveLocation(
  filename: string
): Promise<FileSystemFileHandle | null | undefined> {
  const browser = globalThis.window;

  if (browser?.pywebview?.api || !browser?.showSaveFilePicker) {
    return undefined;
  }

  const extension = filename.slice(filename.lastIndexOf(".")).toLowerCase();
  const fileType = FILE_TYPES[extension] ?? FILE_TYPES[".webp"];

  try {
    return await browser.showSaveFilePicker({
      suggestedName: filename,
      types: [
        {
          description: fileType.description,
          accept: { [fileType.type]: [extension in FILE_TYPES ? extension : ".webp"] },
        },
      ],
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      return null;
    }

    // e.g. blocked by the browser: download instead
    return undefined;
  }
}

// Native Save dialog in the desktop app; in a browser, the file chosen
// with chooseSaveLocation, else a download. Resolves false when the
// user cancels the dialog
export async function saveImage(
  image: Blob,
  filename: string,
  target?: FileSystemFileHandle
): Promise<boolean> {
  const desktop = globalThis.window?.pywebview?.api;

  if (desktop) {
    const bytes = new Uint8Array(await image.arrayBuffer());
    return desktop.save_image(filename, toBase64(bytes));
  }

  if (target) {
    const file = await target.createWritable();
    await file.write(image);
    await file.close();

    return true;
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
