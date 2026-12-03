import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchStatus,
  processImage,
  SERVER_DOWN,
  type ProcessOptions,
} from "./api";

const options: ProcessOptions = {
  file: new File(["image"], "chair.png", { type: "image/png" }),
  filename: "CHAIR-102",
  width: 800,
  height: 1000,
  enhance: true,
  level: "ai",
  sharpenText: true,
  removeBackground: false,
  format: "webp",
};

function mockFetch(response: Response) {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("processImage", () => {
  it("posts the form to the backend through the /api proxy", async () => {
    const fetchMock = mockFetch(new Response("webp"));

    await processImage(options);

    const [url, init] = fetchMock.mock.calls[0];
    const body = init.body as FormData;
    expect(url).toBe("/api/process");
    expect(init.method).toBe("POST");
    expect((body.get("file") as File).name).toBe("chair.png");
    expect(body.get("filename")).toBe("CHAIR-102");
    expect(body.get("width")).toBe("800");
    expect(body.get("height")).toBe("1000");
    expect(body.get("enhance")).toBe("true");
    expect(body.get("enhancement_level")).toBe("ai");
    expect(body.get("sharpen_text")).toBe("true");
    expect(body.get("output_format")).toBe("webp");
  });

  it("asks for PNG when chosen", async () => {
    const fetchMock = mockFetch(new Response("png"));

    await processImage({ ...options, format: "png" });

    const body = fetchMock.mock.calls[0][1].body as FormData;
    expect(body.get("output_format")).toBe("png");
  });

  it("sends sharpen_text only for AI enhancement", async () => {
    const fetchMock = mockFetch(new Response("webp"));

    await processImage({ ...options, level: "balanced" });

    const body = fetchMock.mock.calls[0][1].body as FormData;
    expect(body.has("sharpen_text")).toBe(false);
  });

  it("sends remove_background only when asked", async () => {
    const fetchMock = vi.fn(async () => new Response("webp"));
    vi.stubGlobal("fetch", fetchMock);

    await processImage(options);
    await processImage({ ...options, removeBackground: true });

    const [plain, cutout] = fetchMock.mock.calls.map(
      (call) => (call as unknown as [string, RequestInit])[1].body as FormData
    );
    expect(plain.has("remove_background")).toBe(false);
    expect(cutout.get("remove_background")).toBe("true");
  });

  it("returns the image and the engine that made it", async () => {
    mockFetch(
      new Response("webp", { headers: { "X-AI-Engine": "fsrcnn" } })
    );

    const result = await processImage(options);

    expect(await result.image.text()).toBe("webp");
    expect(result.engine).toBe("fsrcnn");
  });

  it("uses the backend's error message", async () => {
    mockFetch(Response.json({ detail: "Invalid image" }, { status: 400 }));

    await expect(processImage(options)).rejects.toThrow("Invalid image");
  });

  it("explains an upload Vercel refused as too large", async () => {
    mockFetch(new Response("Request Entity Too Large", { status: 413 }));

    await expect(processImage(options)).rejects.toThrow("ძალიან დიდია");
  });

  it("falls back to a generic error message", async () => {
    mockFetch(new Response("Internal Server Error", { status: 500 }));

    await expect(processImage(options)).rejects.toThrow(
      "ფოტოს დამუშავება ვერ მოხერხდა."
    );
  });
});

describe("unreachable server", () => {
  it("reports when the dev server itself is down", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Failed to fetch"))
    );

    await expect(processImage(options)).rejects.toThrow(SERVER_DOWN);
    await expect(fetchStatus()).rejects.toThrow(SERVER_DOWN);
  });

  it("reports when the proxy can't reach the backend", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () => new Response("", { status: 502 }))
    );

    await expect(processImage(options)).rejects.toThrow(SERVER_DOWN);
    await expect(fetchStatus()).rejects.toThrow(SERVER_DOWN);
  });
});

describe("fetchStatus", () => {
  it("reads which engines are installed", async () => {
    const fetchMock = mockFetch(
      Response.json({
        realesrgan: true,
        sharpen_text: false,
        remove_background: true,
      })
    );

    expect(await fetchStatus()).toEqual({
      realesrgan: true,
      sharpenText: false,
      removeBackground: true,
      aiLight: false,
      maxUploadBytes: null,
    });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/status");
  });

  it("reads the upload limit", async () => {
    mockFetch(
      Response.json({
        realesrgan: false,
        sharpen_text: false,
        remove_background: true,
        ai_light: true,
        max_upload_bytes: 4000000,
      })
    );

    const status = await fetchStatus();
    expect(status.maxUploadBytes).toBe(4000000);
    expect(status.aiLight).toBe(true);
  });
});
