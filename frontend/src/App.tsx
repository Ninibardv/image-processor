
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
  { value: "natural", title: "ბუნებრივი", description: "მსუბუქი კორექცია" },
  { value: "balanced", title: "დაბალანსებული", description: "რეკომენდებული" },
  { value: "strong", title: "ძლიერი", description: "მეტი სიმკვეთრე" },
  { value: "ai", title: "AI გაუმჯობესება", description: "AI-ით 4× გადიდება" },
];
const formats: {
  value: OutputFormat;
  title: string;
  description: string;
}[] = [
  { value: "png", title: "PNG", description: "ხარისხის დანაკარგის გარეშე, ყველგან იხსნება" },
  { value: "webp", title: "WebP", description: "უფრო მცირე ფაილი" },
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
  const [format, setFormat] = useState<OutputFormat>("png");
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
      setError("აირჩიე JPG, PNG ან WebP ფაილი.");
      showFile(null);
      return;
    }

    if (selected.size > MAX_FILE_SIZE) {
      setError("ფაილი 10 MB-ზე მეტი არ უნდა იყოს.");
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
        err instanceof Error ? err.message : "მოულოდნელი შეცდომა."
      );
    } finally {
      setLoading(false);
    }
  }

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
                <img src={preview} alt="არჩეული პროდუქტი" />
              ) : (
                <div className="placeholder">
                  <span className="upload-icon">↑</span>
                  <strong>ატვირთე პროდუქტის ფოტო</strong>
                  <small>დააკლიკე, ჩააგდე ან ჩასვი · JPG, PNG ან WebP · მაქს. 10 MB</small>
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
                ? `${file.name} · სხვის ასარჩევად ფოტოზე დააკლიკე`
                : "ფოტო ჯერ არ არის არჩეული"}
            </p>
          </div>

          {/* Settings: the list scrolls when the window is short, the
              button below it stays in view */}
          <div className="settings-panel">
            <div className="settings-list">
              <div className="field">
                <label htmlFor="filename">ფაილის სახელი</label>
                <input
                  id="filename"
                  type="text"
                  placeholder="მაგ. CHAIR-102"
                  value={filename}
                  maxLength={85}
                  onChange={(event) => setFilename(event.target.value)}
                />
                {filename.trim() && !validName ? (
                  <small className="validation">
                    გამოიყენე ლათინური ასოები, ციფრები, - ან _
                  </small>
                ) : (
                  <small>
                    {cleanName
                      ? `შეინახება როგორც ${outputName}`
                      : "მიუთითე შესანახი ფაილის სახელი"}
                  </small>
                )}
              </div>

              <div className="field">
                <span className="field-label" id="size-label">
                  ზომა (px)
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
                    aria-label="სიგანე პიქსელებში"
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
                    aria-label="სიმაღლე პიქსელებში"
                  />
                  <button
                    type="button"
                    className="reset-button"
                    onClick={() => {
                      setWidth(String(DEFAULT_WIDTH));
                      setHeight(String(DEFAULT_HEIGHT));
                    }}
                    aria-label={`დაბრუნება ${DEFAULT_WIDTH} × ${DEFAULT_HEIGHT}-ზე`}
                    title={`დაბრუნება ${DEFAULT_WIDTH} × ${DEFAULT_HEIGHT}-ზე`}
                  >
                    ↻
                  </button>
                </div>
                {validDimensions ? (
                  <small>
                    ნაგულისხმევი {DEFAULT_WIDTH} × {DEFAULT_HEIGHT} · დასაშვები 200–3000
                  </small>
                ) : (
                  <small className="validation">
                    შეიყვანე მთელი რიცხვი 200-დან 3000-მდე.
                  </small>
                )}
              </div>

              <div className="field">
                <span className="field-label" id="format-label">
                  ფორმატი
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
                <small>{formatDescription}</small>
              </div>

              <div className="field">
                <div className="toggle-row">
                  <div>
                    <span className="field-label">ფონის მოშორება</span>
                    <small>პროდუქტი ამოიჭრება და გამჭვირვალე ფონით შეინახება</small>
                  </div>

                  <label className="switch">
                    <input
                      type="checkbox"
                      checked={transparent}
                      disabled={!backgroundInstalled}
                      onChange={(event) =>
                        setRemoveBackground(event.target.checked)
                      }
                      aria-label="ფონის მოშორება"
                    />
                    <span className="switch-slider" />
                  </label>
                </div>

                {!backgroundInstalled && (
                  <p className="ai-warning" role="status">
                    {backgroundWarning(online)}
                  </p>
                )}
              </div>

              {/* Image Enhancement */}
              <section className="enhancement">
                <div className="enhancement-heading">
                  <div>
                    <h3>ფოტოს გაუმჯობესება</h3>
                    <p>ხარისხისა და სიმკვეთრის გაზრდა</p>
                  </div>

                  <label className="switch">
                    <input
                      type="checkbox"
                      checked={enhance}
                      onChange={(event) => setEnhance(event.target.checked)}
                      aria-label="ფოტოს გაუმჯობესების ჩართვა"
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
                          AI გაუმჯობესება შენახვამდე ნეირონული ქსელით 4-ჯერ
                          ადიდებს ფოტოს. დამუშავებას მეტი დრო სჭირდება.
                        </p>
                      </div>
                    )}

                    {level === "ai" && status?.realesrgan === false && (
                      <p className="ai-warning" role="status">
                        {realesrganWarning(online, status?.aiLight === true)}
                      </p>
                    )}

                    {level === "ai" && status?.sharpenText !== false && (
                      <div className="sharpen-text">
                        <div className="enhancement-heading">
                          <div>
                            <h3>ტექსტისა და ლოგოების გამკვეთრება</h3>
                            <p>ავტომატურად პოულობს ტექსტს და სუფთად ხატავს</p>
                          </div>

                          <label className="switch">
                            <input
                              type="checkbox"
                              checked={sharpenText}
                              onChange={(event) =>
                                setSharpenText(event.target.checked)
                              }
                              aria-label="ტექსტისა და ლოგოების გამკვეთრება"
                            />
                            <span className="switch-slider" />
                          </label>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </section>
            </div>

            <div className="actions">
              {error && <p className="error" role="alert">{error}</p>}

              <button
                type="button"
                className="generate"
                disabled={!file || !validName || !validDimensions || loading}
                onClick={generateImage}
              >
                {loading
                  ? `მუშავდება... ${elapsed} წმ`
                  : "შექმნა და შენახვა ↓"}
              </button>

              {engine && !loading && (
                <p className="result-note" role="status">
                  {describeEngine(engine)}
                </p>
              )}
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}

export default App;
