import { afterEach, describe, expect, it, vi } from "vitest";
import { chooseSaveLocation, saveImage, toBase64 } from "./save";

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

describe("chooseSaveLocation in a browser", () => {
  it("asks where to save, suggesting the file name", async () => {
    const handle = {} as FileSystemFileHandle;
    const showSaveFilePicker = vi.fn().mockResolvedValue(handle);
    vi.stubGlobal("window", { showSaveFilePicker });

    expect(await chooseSaveLocation("chair.webp")).toBe(handle);
    expect(showSaveFilePicker.mock.calls[0][0].suggestedName).toBe(
      "chair.webp"
    );
  });

  it("offers the chosen format's file type", async () => {
    const showSaveFilePicker = vi.fn().mockResolvedValue({});
    vi.stubGlobal("window", { showSaveFilePicker });

    await chooseSaveLocation("chair.png");

    expect(showSaveFilePicker.mock.calls[0][0].types).toEqual([
      { description: "PNG image", accept: { "image/png": [".png"] } },
    ]);
  });

  it("reports a cancelled Save dialog", async () => {
    const showSaveFilePicker = vi
      .fn()
      .mockRejectedValue(new DOMException("cancelled", "AbortError"));
    vi.stubGlobal("window", { showSaveFilePicker });

    expect(await chooseSaveLocation("chair.webp")).toBeNull();
  });

  it("falls back to a download when the browser refuses", async () => {
    const showSaveFilePicker = vi
      .fn()
      .mockRejectedValue(new DOMException("blocked", "SecurityError"));
    vi.stubGlobal("window", { showSaveFilePicker });

    expect(await chooseSaveLocation("chair.webp")).toBeUndefined();
  });

  it("falls back to a download where the browser can't ask", async () => {
    vi.stubGlobal("window", {});

    expect(await chooseSaveLocation("chair.webp")).toBeUndefined();
  });

  it("leaves the desktop app to its own Save dialog", async () => {
    const showSaveFilePicker = vi.fn();
    vi.stubGlobal("window", {
      showSaveFilePicker,
      pywebview: { api: { save_image: vi.fn() } },
    });

    expect(await chooseSaveLocation("chair.webp")).toBeUndefined();
    expect(showSaveFilePicker).not.toHaveBeenCalled();
  });
});

describe("saveImage in a browser", () => {
  it("writes the image to the chosen file", async () => {
    const file = {
      write: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    const target = {
      createWritable: vi.fn().mockResolvedValue(file),
    } as unknown as FileSystemFileHandle;
    const image = new Blob(["webp"]);
    vi.stubGlobal("window", {});

    expect(await saveImage(image, "chair.webp", target)).toBe(true);
    expect(file.write).toHaveBeenCalledWith(image);
    expect(file.close).toHaveBeenCalled();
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
