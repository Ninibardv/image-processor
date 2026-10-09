export type EnhancementLevel = "natural" | "balanced" | "strong" | "ai";

export type ProcessOptions = {
  file: File;
  filename: string;
  width: number;
  height: number;
  enhance: boolean;
  level: EnhancementLevel;
  sharpenText: boolean;
};

export type ProcessResult = {
  image: Blob;
  engine: string | null;
};

// Vite forwards /api to the backend, see vite.config.ts
const API_URL = "/api";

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

  if (options.enhance && options.level === "ai" && options.sharpenText) {
    formData.append("sharpen_text", "true");
  }

  const response = await fetch(`${API_URL}/process`, {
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
