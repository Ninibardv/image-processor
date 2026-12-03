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
  // The light 4× model, used where Real-ESRGAN can't run
  aiLight: boolean;
  // Largest upload the server accepts, null for no limit
  maxUploadBytes: number | null;
};

export const SERVER_DOWN =
  "ფოტოების სერვერთან კავშირი ვერ დამყარდა. გადატვირთე Image Studio და სცადე თავიდან.";

// Vite forwards /api to the backend, see vite.config.ts; online, Vercel
// does, see vercel.json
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
    aiLight: data.ai_light === true,
    maxUploadBytes:
      typeof data.max_upload_bytes === "number" ? data.max_upload_bytes : null,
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

  // Vercel's own answer, before the backend sees the photo
  if (response.status === 413) {
    throw new Error("ფოტო ასატვირთად ძალიან დიდია. სცადე უფრო პატარა.");
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);

    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "ფოტოს დამუშავება ვერ მოხერხდა."
    );
  }

  return {
    image: await response.blob(),
    engine: response.headers.get("X-AI-Engine"),
  };
}
