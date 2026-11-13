export type EnhancementLevel = "natural" | "balanced" | "strong" | "ai";

export type OutputFormat = "webp" | "png";

export type ProcessOptions = {
  file: File;
  filename: string;
  width: number;
  height: number;
  enhance: boolean;
  level: EnhancementLevel;
  sharpenText: boolean;
  removeBackground: boolean;
  format: OutputFormat;
};

export type ProcessResult = {
  image: Blob;
  engine: string | null;
};

export type ServerStatus = {
  realesrgan: boolean;
  sharpenText: boolean;
  removeBackground: boolean;
};

export const SERVER_DOWN =
  "Can't reach the image server. Restart Image Studio and try again.";

// Vite forwards /api to the backend, see vite.config.ts
const API_URL = "/api";

// fetch fails when the dev server is down; Vite's proxy answers 502
// when the backend isn't running
async function request(path: string, init?: RequestInit) {
  let response: Response;

  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error(SERVER_DOWN);
  }

  if (response.status === 502) throw new Error(SERVER_DOWN);

  return response;
}

export async function fetchStatus(): Promise<ServerStatus> {
  const response = await request("/status");

  if (!response.ok) throw new Error(SERVER_DOWN);

  const data = await response.json();

  return {
    realesrgan: data.realesrgan === true,
    sharpenText: data.sharpen_text === true,
    removeBackground: data.remove_background === true,
  };
}

export async function processImage(
  options: ProcessOptions
): Promise<ProcessResult> {
  const formData = new FormData();

  formData.append("file", options.file);
  formData.append("filename", options.filename);
  formData.append("width", String(options.width));
  formData.append("height", String(options.height));
  formData.append("enhance", String(options.enhance));
  formData.append("enhancement_level", options.level);
  formData.append("output_format", options.format);

  if (options.enhance && options.level === "ai" && options.sharpenText) {
    formData.append("sharpen_text", "true");
  }

  if (options.removeBackground) {
    formData.append("remove_background", "true");
  }

  const response = await request("/process", {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    const data = await response.json().catch(() => null);

    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Image processing failed."
    );
  }

  return {
    image: await response.blob(),
    engine: response.headers.get("X-AI-Engine"),
  };
}
