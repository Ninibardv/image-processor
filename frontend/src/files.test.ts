import { describe, expect, it } from "vitest";
import { parseDimension, pastedFile, suggestFilename } from "./files";

describe("parseDimension", () => {
  it("accepts whole pixels from 200 to 3000", () => {
    expect(parseDimension("800")).toBe(800);
    expect(parseDimension(" 900 ")).toBe(900);
    expect(parseDimension("200")).toBe(200);
    expect(parseDimension("3000")).toBe(3000);
  });

  it("rejects everything else", () => {
    for (const text of ["", "199", "3001", "12.5", "1e3", "-800", "80px"]) {
      expect(parseDimension(text)).toBeNull();
    }
  });
});

describe("suggestFilename", () => {
  it("drops the extension", () => {
    expect(suggestFilename("IMG_2041.JPG")).toBe("IMG_2041");
  });

  it("replaces characters the backend doesn't allow", () => {
    expect(suggestFilename("chair photo (1).png")).toBe("chair-photo-1");
    expect(suggestFilename("a.b.c.webp")).toBe("a-b-c");
    expect(suggestFilename("sofa - grey.jpg")).toBe("sofa-grey");
  });

  it("returns an empty name when nothing usable is left", () => {
    expect(suggestFilename("Стул.jpg")).toBe("");
  });

  it("keeps at most 80 characters", () => {
    const name = suggestFilename(`${"a".repeat(79)}-b-c.png`);
    expect(name).toBe("a".repeat(79));
  });
});

describe("pastedFile", () => {
  const image = new File(["image"], "paste.png", { type: "image/png" });

  it("returns a pasted file", () => {
    expect(pastedFile({ files: [image] as unknown as FileList })).toBe(image);
  });

  it("ignores text pastes", () => {
    expect(pastedFile({ files: [] as unknown as FileList })).toBeNull();
    expect(pastedFile(null)).toBeNull();
  });

  it("takes an image-only paste into a text field as an upload", () => {
    expect(
      pastedFile(
        { files: [image] as unknown as FileList, types: ["Files"] },
        true
      )
    ).toBe(image);
  });

  it("lets a text+image paste into a text field paste as text", () => {
    expect(
      pastedFile(
        {
          files: [image] as unknown as FileList,
          types: ["text/plain", "Files"],
        },
        true
      )
    ).toBeNull();
  });

  it("still takes a text+image paste elsewhere on the page as an upload", () => {
    expect(
      pastedFile({
        files: [image] as unknown as FileList,
        types: ["text/plain", "Files"],
      })
    ).toBe(image);
  });
});
