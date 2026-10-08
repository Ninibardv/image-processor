
import { useEffect, useState } from "react";
import "./App.css";

function App() {
  const [file, setFile] = useState<File | null>(null);
  const [filename, setFilename] = useState("");
  const [preview, setPreview] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }

    const url = URL.createObjectURL(file);
    setPreview(url);

    return () => URL.revokeObjectURL(url);
  }, [file]);

  async function processImage() {
    if (!file || !filename.trim() || loading) return;

    setLoading(true);
    setError("");

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("filename", filename.trim());

      const response = await fetch("http://localhost:8000/process", {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        const details = await response.json().catch(() => null);
        throw new Error(details?.detail || "Image processing failed");
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);

      const a = document.createElement("a");
      a.href = url;
      a.download = `${filename.trim().replace(/\.webp$/i, "")}.webp`;
      document.body.appendChild(a);
      a.click();
      a.remove();

      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="page">
      <section className="studio">
        <div className="heading">
          <span className="eyebrow">THE DESIGN MALL / TOOLS</span>
          <h1>Image Studio<span className="heading-dot">.</span></h1>
          <p>Prepare product images for your online catalog.</p>
        </div>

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
              const selected = event.target.files?.[0] ?? null;
              setFile(selected);
              setError("");
            }}
          />
        </label>

        <div className="field">
          <label htmlFor="filename">Output filename</label>
          <input
            id="filename"
            placeholder="e.g. CHAIR-102"
            value={filename}
            maxLength={80}
            onChange={(event) => setFilename(event.target.value)}
          />
          <small>
            Final file: {filename.trim() || "product"}.webp
          </small>
        </div>

        <div className="settings">
          <span>1200 × 1200 px</span>
          <span>White background</span>
          <span>WebP format</span>
        </div>

        {error && <p className="error">{error}</p>}

        <button
          className="generate"
          onClick={processImage}
          disabled={
            !file ||
            !/^[A-Za-z0-9_-]{1,80}(?:\.webp)?$/.test(filename.trim()) ||
            loading
          }
        >
          {loading ? "Processing..." : "Generate & Download ↓"}
        </button>

        <p className="footer-note">
          Product images, simplified.
        </p>
      </section>
    </main>
  );
}

export default App;
