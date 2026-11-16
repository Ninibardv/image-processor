import { describe, expect, it, vi } from "vitest";

import { fitUpload, shrinkToFit } from "./upload";

const blobOf = (size: number) => new Blob([new Uint8Array(size)]);

describe("shrinkToFit", () => {
  it("keeps full size when the first encoding fits", async () => {
    const encode = vi.fn(async () => blobOf(100));

    expect((await shrinkToFit(encode, 100)).size).toBe(100);
    expect(encode).toHaveBeenCalledExactlyOnceWith(1);
  });

  it("shrinks step by step until it fits", async () => {
    const encode = vi.fn(async (scale: number) =>
      blobOf(Math.round(1000 * scale * scale))
    );

    const blob = await shrinkToFit(encode, 500);

    expect(blob.size).toBeLessThanOrEqual(500);
    // 1000, 723, 522, then 377 bytes
    expect(encode.mock.calls.map(([scale]) => scale.toFixed(4))).toEqual([
      "1.0000", "0.8500", "0.7225", "0.6141",
    ]);
  });

  it("starts from the given scale", async () => {
    const encode = vi.fn(async () => blobOf(10));

    await shrinkToFit(encode, 100, 0.5);

    expect(encode).toHaveBeenCalledExactlyOnceWith(0.5);
  });

  it("gives up on a photo that never fits", async () => {
    await expect(shrinkToFit(async () => blobOf(1000), 10)).rejects.toThrow(
      "too large to upload"
    );
  });
});

describe("fitUpload", () => {
  const file = new File([new Uint8Array(1000)], "chair.jpg");

  it("sends the file unchanged when there is no limit", async () => {
    expect(await fitUpload(file, null)).toBe(file);
  });

  it("sends the file unchanged when it fits", async () => {
    expect(await fitUpload(file, 1000)).toBe(file);
  });
});
