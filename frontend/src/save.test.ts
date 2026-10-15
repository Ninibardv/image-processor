import { afterEach, describe, expect, it, vi } from "vitest";
import { saveImage, toBase64 } from "./save";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("toBase64", () => {
  it("matches Node's encoder, also for large images", () => {
    const bytes = new Uint8Array(100_000).map((_, i) => (i * 7) % 256);
    const reference = btoa(
      Array.from(bytes, (byte) => String.fromCharCode(byte)).join("")
    );

    expect(toBase64(bytes)).toBe(reference);
  });
});

describe("saveImage in the desktop app", () => {
  it("hands the image to the native Save dialog", async () => {
    const save_image = vi.fn().mockResolvedValue(true);
    vi.stubGlobal("window", { pywebview: { api: { save_image } } });

    const saved = await saveImage(new Blob(["webp"]), "chair.webp");

    expect(saved).toBe(true);
    expect(save_image).toHaveBeenCalledWith("chair.webp", btoa("webp"));
  });

  it("reports a cancelled Save dialog", async () => {
    const save_image = vi.fn().mockResolvedValue(false);
    vi.stubGlobal("window", { pywebview: { api: { save_image } } });

    expect(await saveImage(new Blob(["webp"]), "chair.webp")).toBe(false);
  });
});
