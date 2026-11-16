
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
  { value: "ai", title: "AI Enhance", description: "AI 4× upscaling" },
];
const formats: {
  value: OutputFormat;
  title: string;
  description: string;
}[] = [
  { value: "webp", title: "WebP", description: "Smaller file" },
  { value: "png", title: "PNG", description: "Lossless, works everywhere" },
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

  return (
    <main className="page">
      <section className="studio">
        <header className="heading">
          <span className="eyebrow">THE DESIGN MALL / TOOLS</span>
          <h1>
            Image Studio<span className="heading-dot">.</span>
          </h1>
          <p>Prepare and enhance product images for your catalog.</p>
        </header>

        {/* Image Upload */}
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

        {file && <p className="selected-file">{file.name}</p>}

        {/* Filename */}
        <div className="field">
          <label htmlFor="filename">Output filename</label>
          <input
            id="filename"
            type="text"
            placeholder="e.g. CHAIR-102"
            value={filename}
            maxLength={85}
            onChange={(event) => setFilename(event.target.value)}
          />
          <small>
            {cleanName
              ? `Final file: ${outputName}`
              : "Choose a name for the saved file"}
          </small>

          {filename.trim() && !validName && (
            <small className="validation">
              Use English letters, numbers, - or _
            </small>
          )}
        </div>

        {/* File Format */}
        <div className="field">
          <span className="field-label" id="format-label">
            File format
          </span>
          <div className="format-options" role="group" aria-labelledby="format-label">
            {formats.map((option) => (
              <button
                type="button"
                key={option.value}
                className={`level-option ${
                  format === option.value ? "active" : ""
                }`}
                onClick={() => setFormat(option.value)}
                aria-pressed={format === option.value}
              >
                <strong>{option.title}</strong>
                <small>{option.description}</small>
              </button>
            ))}
          </div>
        </div>

        {/* Custom Dimensions */}
        <section className="dimensions">
          <div className="section-header">
            <div>
              <h3>Output Dimensions</h3>
              <p>Choose your preferred image size</p>
            </div>

            <button
              type="button"
              className="reset-button"
              onClick={() => {
                setWidth(String(DEFAULT_WIDTH));
                setHeight(String(DEFAULT_HEIGHT));
              }}
            >
              ↻ Reset
            </button>
          </div>

          <div className="dimension-fields">
            <div className="field">
              <label htmlFor="width">Width (px)</label>
              <input
                id="width"
                type="number"
                min="200"
                max="3000"
                step="1"
                value={width}
                onChange={(event) => setWidth(event.target.value)}
              />
            </div>

            <div className="field">
              <label htmlFor="height">Height (px)</label>
              <input
                id="height"
                type="number"
                min="200"
                max="3000"
                step="1"
                value={height}
                onChange={(event) => setHeight(event.target.value)}
              />
            </div>
          </div>

          <p className="dimension-hint">
            Default: 3000 × 3000 px · Allowed: 200–3000 px
          </p>

          {!validDimensions && (
            <p className="validation">
              Enter whole numbers between 200 and 3000.
            </p>
          )}
        </section>

        {/* Background */}
        <section className="background-option">
          <div className="enhancement-heading">
            <div>
              <h3>Remove Background</h3>
              <p>Cut out the product and save it transparent</p>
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

          {!backgroundInstalled && (
            <p className="ai-warning" role="status">
              Background removal isn't installed. To install it, start
              Image Studio with its launcher while online, or run npm run
              setup.
            </p>
          )}
        </section>

        {/* Image Enhancement */}
        <section className="enhancement">
          <div className="enhancement-heading">
            <div>
              <h3>Image Enhancement</h3>
              <p>Improve image quality and clarity</p>
            </div>

            <label className="switch">
              <input
                type="checkbox"
                checked={enhance}
                onChange={(event) =>
                  setEnhance(event.target.checked)
                }
                aria-label="Enable image enhancement"
              />
              <span className="switch-slider" />
            </label>
          </div>

          {enhance && (
            <>
              <div className="enhancement-options">
                {levels.map((option) => (
                  <button
                    type="button"
                    key={option.value}
                    className={`level-option ${
                      level === option.value ? "active" : ""
                    }`}
                    onClick={() => setLevel(option.value)}
                    aria-pressed={level === option.value}
                  >
                    <strong>{option.title}</strong>
                    <small>{option.description}</small>
                  </button>
                ))}
              </div>

              {level === "ai" && (
                <div className="ai-notice">
                  <span>✦</span>
                  <p>
                    AI Enhance uses a neural network to upscale
                    your image 4× before exporting. This may
                    take longer to process.
                  </p>
                </div>
              )}

              {level === "ai" && status?.realesrgan === false && (
                <p className="ai-warning" role="status">
                  Real-ESRGAN isn't installed, so AI Enhance will use the
                  basic 2× upscaler. To install it, start Image Studio
                  with its launcher while online, or run npm run setup.
                </p>
              )}

              {level === "ai" && status?.sharpenText !== false && (
                <div className="sharpen-text">
                  <div className="enhancement-heading">
                    <div>
                      <h3>Sharpen Text &amp; Logos</h3>
                      <p>Finds text automatically and redraws it cleanly</p>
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
                </div>
              )}
            </>
          )}
        </section>

        {/* Output Summary */}
        <div className="settings">
          <span>
            {validDimensions
              ? `${widthPx} × ${heightPx} px`
              : "Invalid dimensions"}
          </span>
          <span>
            {transparent ? "Transparent background" : "White background"}
          </span>
          <span>{format === "png" ? "PNG" : "WebP"}</span>
        </div>

        {error && <p className="error" role="alert">{error}</p>}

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

        {engine && !loading && (
          <p className="result-note" role="status">
            {describeEngine(engine)}
          </p>
        )}

        <p className="footer-note">Product images, simplified.</p>
      </section>
    </main>
  );
}

export default App;
