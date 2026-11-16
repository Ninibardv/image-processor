// The online version (Vercel) refuses uploads over 4.5 MB, so bigger
// photos are re-encoded, and only shrunk when that alone isn't enough.
// The backend scales products to at most 3000 px anyway

// Safari refuses canvases above about 16.7 million pixels
const MAX_CANVAS_PIXELS = 16_000_000;
const QUALITY = 0.95;
const STEP = 0.85;
const MAX_TRIES = 12;

// The image at this fraction of its size, as an image file
export type Encoder = (scale: number) => Promise<Blob>;

// The first encoding, from full size down, that fits in maxBytes
export async function shrinkToFit(
  encode: Encoder,
  maxBytes: number,
  startScale = 1
): Promise<Blob> {
  let scale = startScale;

  for (let tries = 0; tries < MAX_TRIES; tries++) {
    const blob = await encode(scale);

    if (blob.size <= maxBytes) return blob;

    scale *= STEP;
  }

  throw new Error("ფოტო ასატვირთად ძალიან დიდია. სცადე უფრო პატარა.");
}

function canvasEncoder(bitmap: ImageBitmap): Encoder {
  return async (scale) => {
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));

    const context = canvas.getContext("2d");
    if (!context) throw new Error("ფოტოს ატვირთვისთვის მომზადება ვერ მოხერხდა.");

    context.imageSmoothingQuality = "high";
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

    const encode = (type: string) =>
      new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, type, QUALITY)
      );

    // WebP keeps transparency; browsers that can't write it (Safari)
    // hand back a PNG, which is far too big, so use JPEG on white there
    const webp = await encode("image/webp");
    if (webp?.type === "image/webp") return webp;

    context.globalCompositeOperation = "destination-over";
    context.fillStyle = "#FFFFFF";
    context.fillRect(0, 0, canvas.width, canvas.height);

    const jpeg = await encode("image/jpeg");
    if (!jpeg) throw new Error("ფოტოს ატვირთვისთვის მომზადება ვერ მოხერხდა.");

    return jpeg;
  };
}

// The file itself when it fits in maxBytes (or there is no limit),
// otherwise a smaller copy
export async function fitUpload(
  file: File,
  maxBytes: number | null
): Promise<File> {
  if (maxBytes === null || file.size <= maxBytes) return file;

  let bitmap: ImageBitmap;

  try {
    bitmap = await createImageBitmap(file);
  } catch {
    // Not an image the browser can read: let the backend say so
    return file;
  }

  try {
    const pixels = bitmap.width * bitmap.height;
    const startScale = Math.min(1, Math.sqrt(MAX_CANVAS_PIXELS / pixels));
    const blob = await shrinkToFit(canvasEncoder(bitmap), maxBytes, startScale);
    const extension = blob.type === "image/webp" ? "webp" : "jpg";
    const name = file.name.replace(/\.[^.]*$/, "") || "photo";

    return new File([blob], `${name}.${extension}`, { type: blob.type });
  } finally {
    bitmap.close();
  }
}
