// Wording for the X-AI-Engine header the backend sends with AI results
const ENGINE_LABELS: Record<string, string> = {
  realesrgan: "Enhanced with Real-ESRGAN (AI 4×).",
  "realesrgan+lettering":
    "Enhanced with Real-ESRGAN (AI 4×), text sharpened.",
  fsrcnn:
    "Enhanced with the basic 2× upscaler because Real-ESRGAN wasn't available.",
  "not-needed":
    "The photo is already large enough, so it was sharpened without AI upscaling, which would blur fine text and logos.",
};

export function describeEngine(engine: string): string {
  return ENGINE_LABELS[engine] ?? `Enhanced with ${engine}.`;
}
