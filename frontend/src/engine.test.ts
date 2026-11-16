import { describe, expect, it } from "vitest";
import { describeEngine } from "./engine";

describe("describeEngine", () => {
  it("names the light model", () => {
    expect(describeEngine("light")).toContain("მსუბუქი");
  });

  it("names Real-ESRGAN", () => {
    expect(describeEngine("realesrgan")).toBe(
      "გაუმჯობესდა Real-ESRGAN-ით (AI 4×)."
    );
  });

  it("mentions sharpened text", () => {
    expect(describeEngine("realesrgan+lettering")).toBe(
      "გაუმჯობესდა Real-ESRGAN-ით (AI 4×), ტექსტი გამკვეთრდა."
    );
  });

  it("explains the fallback", () => {
    expect(describeEngine("fsrcnn")).toBe(
      "გაუმჯობესდა მარტივი 2× გამადიდებლით, რადგან Real-ESRGAN ხელმისაწვდომი არ იყო."
    );
  });

  it("explains when AI upscaling wasn't needed", () => {
    expect(describeEngine("not-needed")).toContain("უკვე საკმარისად დიდია");
  });

  it("names engines it doesn't know", () => {
    expect(describeEngine("future-engine")).toBe(
      "გაუმჯობესდა: future-engine."
    );
  });
});
