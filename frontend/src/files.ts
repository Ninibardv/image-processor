const MIN_SIZE = 200;
const MAX_SIZE = 3000;
const MAX_NAME_LENGTH = 80;

// Whole pixels within the range the backend accepts, else null
export function parseDimension(text: string): number | null {
  const value = text.trim();

  if (!/^\d+$/.test(value)) return null;

  const pixels = Number(value);

  return pixels >= MIN_SIZE && pixels <= MAX_SIZE ? pixels : null;
}

// Output name from an uploaded file name, using only what the backend
// allows: English letters, digits, - and _
export function suggestFilename(fileName: string): string {
  return fileName
    .replace(/\.[^.]*$/, "")
    .replace(/[^A-Za-z0-9_-]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^[-_]+/, "")
    .slice(0, MAX_NAME_LENGTH)
    .replace(/[-_]+$/, "");
}

// The file in a paste or drop, or null for text
export function pastedFile(
  data: Pick<DataTransfer, "files"> | null
): File | null {
  return data?.files[0] ?? null;
}
