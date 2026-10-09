
import { useEffect, useRef, useState } from "react";
import {
  fetchStatus,
  processImage,
  type EnhancementLevel,
  type ServerStatus,
} from "./api";
import { describeEngine } from "./engine";
import "./App.css";

const DEFAULT_WIDTH = 800;
const DEFAULT_HEIGHT = 1000;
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

function App() {
  const [file, setFile] = useState<File | null>(null);
  const [filename, setFilename] = useState("");
  const [preview, setPreview] = useState("");

  const [width, setWidth] = useState(DEFAULT_WIDTH);
  const [height, setHeight] = useState(DEFAULT_HEIGHT);

  const [enhance, setEnhance] = useState(true);
  const [level, setLevel] = useState<EnhancementLevel>("balanced");

  const [sharpenText, setSharpenText] = useState(true);
  const previewUrl = useRef("");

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

  const cleanName = filename.trim().replace(/\.webp$/i, "");
  const validName = /^[A-Za-z0-9_-]{1,80}$/.test(cleanName);

  const validDimensions =
    Number.isInteger(width) &&
    Number.isInteger(height) &&
    width >= 200 &&
    width <= 3000 &&
    height >= 200 &&
    height <= 3000;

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

    showFile(selected);
  }

  async function generateImage() {
    if (!file || !validName || !validDimensions || loading) return;

    setElapsed(0);
    setLoading(true);
    setError("");
    setEngine(null);

    try {
      const { image, engine: usedEngine } = await processImage({
        file,
        filename: cleanName,
        width,
        height,
        enhance,
        level,
        sharpenText,
      });
      setEngine(usedEngine);

      const url = URL.createObjectURL(image);

      const link = document.createElement("a");
      link.href = url;
      link.download = `${cleanName}.webp`;

      document.body.appendChild(link);
      link.click();
      link.remove();

      setTimeout(() => URL.revokeObjectURL(url), 1000);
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
        <label className="upload">
          {preview ? (
            <img src={preview} alt="Selected product" />
          ) : (
            <div className="placeholder">
              <span className="upload-icon">↑</span>
              <strong>Upload product image</strong>
              <small>JPG, PNG or WebP · Maximum 10 MB</small>
            </div>
          )}

          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            hidden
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
          <small>Final file: {cleanName || "product"}.webp</small>

          {filename.trim() && !validName && (
            <small className="validation">
              Use English letters, numbers, - or _
            </small>
          )}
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
                setWidth(DEFAULT_WIDTH);
                setHeight(DEFAULT_HEIGHT);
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
                onChange={(event) =>
                  setWidth(Number(event.target.value))
                }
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
                onChange={(event) =>
                  setHeight(Number(event.target.value))
                }
              />
            </div>
          </div>

          <p className="dimension-hint">
            Default: 800 × 1000 px · Allowed: 200–3000 px
          </p>

          {!validDimensions && (
            <p className="validation">
              Enter whole numbers between 200 and 3000.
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
              ? `${width} × ${height} px`
              : "Invalid dimensions"}
          </span>
          <span>White background</span>
          <span>WebP</span>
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
            : "Generate & Download ↓"}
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
