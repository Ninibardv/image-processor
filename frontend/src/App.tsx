
import { useEffect, useEffectEvent, useRef, useState } from "react";
import {
  fetchStatus,
  processImage,
  type EnhancementLevel,
  type OutputFormat,
  type ServerStatus,
} from "./api";
import { describeEngine } from "./engine";
import { parseDimension, pastedFile, suggestFilename } from "./files";
import { backgroundWarning, isOnline, realesrganWarning } from "./notices";
import { chooseSaveLocation, saveImage } from "./save";
import { fitUpload } from "./upload";
import "./App.css";

const DEFAULT_WIDTH = 3000;
const DEFAULT_HEIGHT = 3000;
const MAX_FILE_SIZE = 10 * 1024 * 1024;
const STATUS_RETRY_MS = 2000;
const levels: {
  value: EnhancementLevel;
  title: string;
  description: string;
}[] = [
  { value: "natural", title: "Natural", description: "Light correction" },
  { value: "balanced", title: "Balanced", description: "Recommended" },
  { value: "strong", title: "Strong", description: "Extra sharpness" },
  { value: "ai", title: "AI", description: "AI 4× upscaling, slower" },
];
const OFF_DESCRIPTION = "Resized only, no correction";
const formats: {
  value: OutputFormat;
  title: string;
  description: string;
}[] = [
  { value: "webp", title: "WebP", description: "Smaller file" },
  { value: "png", title: "PNG", description: "Lossless, opens everywhere" },
];

function App() {
  const [file, setFile] = useState<File | null>(null);
  const [filename, setFilename] = useState("");
  const [preview, setPreview] = useState("");

  const [width, setWidth] = useState(String(DEFAULT_WIDTH));
  const [height, setHeight] = useState(String(DEFAULT_HEIGHT));

  const [enhance, setEnhance] = useState(true);
  const [level, setLevel] = useState<EnhancementLevel>("balanced");

  const [sharpenText, setSharpenText] = useState(true);
  const [removeBackground, setRemoveBackground] = useState(false);
  const [format, setFormat] = useState<OutputFormat>("webp");
  const previewUrl = useRef("");
  const suggestedName = useRef("");
  const [dragging, setDragging] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [status, setStatus] = useState<ServerStatus | null>(null);
  const [engine, setEngine] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);

  // Ask which engines are installed. The backend may still be starting
  // when the page opens, so retry quietly until it answers
  useEffect(() => {
    let active = true;
    let retry: number | undefined;

    async function check() {
      try {
        const next = await fetchStatus();
        if (active) setStatus(next);
      } catch {
        if (active) retry = window.setTimeout(check, STATUS_RETRY_MS);
      }
    }

    check();

    return () => {
      active = false;
      window.clearTimeout(retry);
    };
  }, []);

  useEffect(() => {
    if (!loading) return;

    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - started) / 1000));
    }, 1000);

    return () => window.clearInterval(timer);
  }, [loading]);

  const cleanName = filename.trim().replace(/\.(webp|png)$/i, "");
  const outputName = `${cleanName}.${format}`;
  const validName = /^[A-Za-z0-9_-]{1,80}$/.test(cleanName);

  const widthPx = parseDimension(width);
  const heightPx = parseDimension(height);
  const validDimensions = widthPx !== null && heightPx !== null;

  const online = isOnline(status);
  const backgroundInstalled = status?.removeBackground !== false;
  const transparent = removeBackground && backgroundInstalled;

  function showFile(next: File | null) {
    if (previewUrl.current) URL.revokeObjectURL(previewUrl.current);

    previewUrl.current = next ? URL.createObjectURL(next) : "";
    setFile(next);
    setPreview(previewUrl.current);
  }

  function selectFile(selected: File | null) {
    setError("");
    setEngine(null);

    if (!selected) {
      showFile(null);
      return;
    }

    if (!["image/jpeg", "image/png", "image/webp"].includes(selected.type)) {
      setError("Please choose a JPG, PNG or WebP file.");
      showFile(null);
      return;
    }

    if (selected.size > MAX_FILE_SIZE) {
      setError("Maximum file size is 10 MB.");
      showFile(null);
      return;
    }

    // Fill in the output name unless the user typed their own
    if (!filename.trim() || filename === suggestedName.current) {
      suggestedName.current = suggestFilename(selected.name);
      setFilename(suggestedName.current);
    }

    showFile(selected);
  }

  const onPaste = useEffectEvent((event: ClipboardEvent) => {
    const target = event.target as HTMLElement | null;
    const intoTextField =
      target !== null &&
      (target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.isContentEditable);

    const pasted = pastedFile(event.clipboardData, intoTextField);

    // Text pastes, e.g. into the filename, carry no file: leave them.
    // Spreadsheet/word processor pastes into a text field also carry a
    // picture of the copied cells alongside the text: leave those too
    if (pasted) {
      event.preventDefault();
      selectFile(pasted);
    }
  });

  useEffect(() => {
    const handlePaste = (event: ClipboardEvent) => onPaste(event);
    // A file dropped outside the upload area would replace the page
    const ignoreDrop = (event: DragEvent) => event.preventDefault();

    window.addEventListener("paste", handlePaste);
    window.addEventListener("dragover", ignoreDrop);
    window.addEventListener("drop", ignoreDrop);

    return () => {
      window.removeEventListener("paste", handlePaste);
      window.removeEventListener("dragover", ignoreDrop);
      window.removeEventListener("drop", ignoreDrop);
    };
  }, []);

  async function generateImage() {
    if (!file || !validName || widthPx === null || heightPx === null || loading) return;

    // First, while the click still counts: browsers only allow their
    // Save dialog right after one
    const target = await chooseSaveLocation(outputName);
    if (target === null) return;

    setElapsed(0);
    setLoading(true);
    setError("");
    setEngine(null);

    try {
      const upload = await fitUpload(file, status?.maxUploadBytes ?? null);
      const { image, engine: usedEngine } = await processImage({
        file: upload,
        filename: cleanName,
        width: widthPx,
        height: heightPx,
        enhance,
        level,
        sharpenText,
        removeBackground: transparent,
        format,
      });
      setEngine(usedEngine);
      // Processing is done; the timer shouldn't run while the Save dialog is open
      setLoading(false);

      await saveImage(image, outputName, target);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unexpected error."
      );
    } finally {
      setLoading(false);
    }
  }

  const levelDescription = enhance
    ? levels.find((option) => option.value === level)?.description
    : OFF_DESCRIPTION;
  const formatDescription = formats.find(
    (option) => option.value === format
  )?.description;

  return (
    <main className="page">
      <section className="studio">
        <header className="heading">
          <h1>
            Image Studio<span className="heading-dot">.</span>
          </h1>
          <span className="eyebrow">THE DESIGN MALL / TOOLS</span>
        </header>

        <div className="workspace">
          {/* Photo */}
          <div className="photo-column">
            <label
              className={`upload ${dragging ? "dragging" : ""}`}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={(event) => {
                const next = event.relatedTarget as Node | null;
                if (!event.currentTarget.contains(next)) setDragging(false);
              }}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);

                // Dropping text instead of a file keeps the current image
                const dropped = pastedFile(event.dataTransfer);
                if (dropped) selectFile(dropped);
              }}
            >
              {preview ? (
                <img src={preview} alt="Selected product" />
              ) : (
                <div className="placeholder">
                  <span className="upload-icon">↑</span>
                  <strong>Upload product image</strong>
                  <small>Click, drop or paste · JPG, PNG or WebP · Maximum 10 MB</small>
                </div>
              )}

              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="visually-hidden"
                onChange={(event) => {
                  selectFile(event.target.files?.[0] ?? null);
                  event.target.value = "";
                }}
              />
            </label>

            <p className="selected-file">
              {file
                ? `${file.name} · click the photo to choose another`
                : "No photo chosen yet"}
            </p>
          </div>

          {/* Settings */}
          <div className="settings-panel">
            <div className="field">
              <label htmlFor="filename">File name</label>
              <input
                id="filename"
                type="text"
                placeholder="e.g. CHAIR-102"
                value={filename}
                maxLength={85}
                onChange={(event) => setFilename(event.target.value)}
              />
              {filename.trim() && !validName ? (
                <small className="validation">
                  Use English letters, numbers, - or _
                </small>
              ) : (
                <small>
                  {cleanName
                    ? `Saved as ${outputName}`
                    : "Choose a name for the saved file"}
                </small>
              )}
            </div>

            <div className="field-row">
              <div className="field">
                <span className="field-label" id="size-label">
                  Size (px)
                </span>
                <div className="size-inputs" role="group" aria-labelledby="size-label">
                  <input
                    id="width"
                    type="number"
                    min="200"
                    max="3000"
                    step="1"
                    value={width}
                    onChange={(event) => setWidth(event.target.value)}
                    aria-label="Width in pixels"
                  />
                  <span aria-hidden="true">×</span>
                  <input
                    id="height"
                    type="number"
                    min="200"
                    max="3000"
                    step="1"
                    value={height}
                    onChange={(event) => setHeight(event.target.value)}
                    aria-label="Height in pixels"
                  />
                  <button
                    type="button"
                    className="reset-button"
                    onClick={() => {
                      setWidth(String(DEFAULT_WIDTH));
                      setHeight(String(DEFAULT_HEIGHT));
                    }}
                    aria-label={`Reset to ${DEFAULT_WIDTH} × ${DEFAULT_HEIGHT}`}
                    title={`Reset to ${DEFAULT_WIDTH} × ${DEFAULT_HEIGHT}`}
                  >
                    ↻
                  </button>
                </div>
              </div>

              <div className="field">
                <span className="field-label" id="format-label">
                  Format
                </span>
                <div className="segmented" role="group" aria-labelledby="format-label">
                  {formats.map((option) => (
                    <button
                      type="button"
                      key={option.value}
                      className={format === option.value ? "active" : ""}
                      onClick={() => setFormat(option.value)}
                      aria-pressed={format === option.value}
                    >
                      {option.title}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {validDimensions ? (
              <small className="hint">
                200–3000 px · {format === "png" ? "PNG" : "WebP"}: {formatDescription}
              </small>
            ) : (
              <small className="hint validation">
                Enter whole numbers between 200 and 3000.
              </small>
            )}

            <div className="toggle-row">
              <div>
                <span className="field-label">Remove Background</span>
                <small>Cut out the product, save it transparent</small>
              </div>

              <label className="switch">
                <input
                  type="checkbox"
                  checked={transparent}
                  disabled={!backgroundInstalled}
                  onChange={(event) =>
                    setRemoveBackground(event.target.checked)
                  }
                  aria-label="Remove background"
                />
                <span className="switch-slider" />
              </label>
            </div>

            <div className="field">
              <span className="field-label" id="enhancement-label">
                Enhancement
              </span>
              <div
                className="segmented"
                role="group"
                aria-labelledby="enhancement-label"
              >
                <button
                  type="button"
                  className={!enhance ? "active" : ""}
                  onClick={() => setEnhance(false)}
                  aria-pressed={!enhance}
                >
                  Off
                </button>
                {levels.map((option) => {
                  const active = enhance && level === option.value;

                  return (
                    <button
                      type="button"
                      key={option.value}
                      className={active ? "active" : ""}
                      onClick={() => {
                        setEnhance(true);
                        setLevel(option.value);
                      }}
                      aria-pressed={active}
                    >
                      {option.title}
                    </button>
                  );
                })}
              </div>
              <small>{levelDescription}</small>
            </div>

            {enhance && level === "ai" && status?.sharpenText !== false && (
              <div className="toggle-row">
                <div>
                  <span className="field-label">Sharpen Text &amp; Logos</span>
                  <small>Finds text and redraws it cleanly</small>
                </div>

                <label className="switch">
                  <input
                    type="checkbox"
                    checked={sharpenText}
                    onChange={(event) =>
                      setSharpenText(event.target.checked)
                    }
                    aria-label="Sharpen text and logos"
                  />
                  <span className="switch-slider" />
                </label>
              </div>
            )}

            <div className="notices">
              {!backgroundInstalled && (
                <p className="ai-warning" role="status">
                  {backgroundWarning(online)}
                </p>
              )}

              {enhance && level === "ai" && status?.realesrgan === false && (
                <p className="ai-warning" role="status">
                  {realesrganWarning(online)}
                </p>
              )}

              {error && <p className="error" role="alert">{error}</p>}

              {engine && !loading && (
                <p className="result-note" role="status">
                  {describeEngine(engine)}
                </p>
              )}
            </div>

            <button
              type="button"
              className="generate"
              disabled={!file || !validName || !validDimensions || loading}
              onClick={generateImage}
            >
              {loading
                ? `Processing image... ${elapsed}s`
                : "Generate & Save ↓"}
            </button>
          </div>
        </div>
      </section>
    </main>
  );
}

export default App;
