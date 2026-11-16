import { describe, expect, it } from "vitest";
import { describeEngine } from "./engine";

describe("describeEngine", () => {
  it("names Real-ESRGAN", () => {
    expect(describeEngine("realesrgan")).toBe(
      "Enhanced with Real-ESRGAN (AI 4×)."
    );
  });

  it("mentions sharpened text", () => {
    expect(describeEngine("realesrgan+lettering")).toBe(
      "Enhanced with Real-ESRGAN (AI 4×), text sharpened."
    );
  });

  it("explains the fallback", () => {
    expect(describeEngine("fsrcnn")).toBe(
      "Enhanced with the basic 2× upscaler because Real-ESRGAN wasn't available."
    );
  });

  it("explains when AI upscaling wasn't needed", () => {
    expect(describeEngine("not-needed")).toContain("already large enough");
  });

  it("names engines it doesn't know", () => {
    expect(describeEngine("future-engine")).toBe(
      "Enhanced with future-engine."
    );
  });
});
