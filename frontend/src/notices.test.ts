import { describe, expect, it } from "vitest";

import type { ServerStatus } from "./api";
import { backgroundWarning, isOnline, realesrganWarning } from "./notices";

const status: ServerStatus = {
  realesrgan: false,
  sharpenText: false,
  removeBackground: true,
  aiLight: true,
  maxUploadBytes: null,
};

describe("isOnline", () => {
  it("is false before the server answers", () => {
    expect(isOnline(null)).toBe(false);
  });

  it("is false on a computer, where uploads have no limit", () => {
    expect(isOnline({ ...status, maxUploadBytes: null })).toBe(false);
  });

  it("is true on Vercel, which limits uploads", () => {
    expect(isOnline({ ...status, maxUploadBytes: 4000000 })).toBe(true);
  });
});

describe("realesrganWarning", () => {
  it("tells a computer user how to install it", () => {
    expect(realesrganWarning(false, false)).toContain("npm run setup");
    expect(realesrganWarning(false, false)).toContain("2×");
  });

  it("points online users to the desktop app instead", () => {
    expect(realesrganWarning(true, false)).toContain("დესკტოპ აპლიკაცია");
    expect(realesrganWarning(true, false)).not.toContain("npm run setup");
  });

  it("says AI stays 4× with the light model", () => {
    expect(realesrganWarning(true, true)).toContain("მსუბუქ 4×");
    expect(realesrganWarning(true, true)).not.toContain("2×");
    expect(realesrganWarning(false, true)).toContain("მსუბუქ 4×");
    expect(realesrganWarning(false, true)).toContain("npm run setup");
  });
});

describe("backgroundWarning", () => {
  it("tells a computer user how to install it", () => {
    expect(backgroundWarning(false)).toContain("npm run setup");
  });

  it("says it's unavailable online, with no setup steps", () => {
    expect(backgroundWarning(true)).toContain("ონლაინ ვერსიაში ახლა მიუწვდომელია");
    expect(backgroundWarning(true)).not.toContain("npm run setup");
  });
});
