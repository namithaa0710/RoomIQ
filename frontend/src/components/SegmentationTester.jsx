import DepthTester from "./DepthTester";
import ReplacementTester from "./ReplacementTester.jsx";
import { useEffect, useRef, useState } from "react";

const CATEGORY_COLORS = {
  wall: "#38bdf8",
  floor: "#f59e0b",
  ceiling: "#a78bfa",
  window: "#22d3ee",
  door: "#fb923c",
  sofa: "#10b981",
  table: "#34d399",
  chair: "#4ade80",
  bed: "#ec4899",
  cabinet: "#84cc16",
  desk: "#14b8a6",
  television: "#ef4444",
  lamp: "#facc15",
  plant: "#22c55e",
  rug: "#f472b6",
  outlet: "#f87171",
};

function colorFor(label) {
  return CATEGORY_COLORS[label] || "#60a5fa";
}

export default function SegmentationTester() {
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [concepts, setConcepts] = useState("");
  const [autoDiscover, setAutoDiscover] = useState(false);
  const [geminiConsent, setGeminiConsent] = useState(false);
  const [minConfidence, setMinConfidence] = useState(0.25);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [showMasks, setShowMasks] = useState(true);
  const [showBoxes, setShowBoxes] = useState(true);
  const canvasRef = useRef(null);

  useEffect(() => {
    if (!selectedFile) return;
    const url = URL.createObjectURL(selectedFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [selectedFile]);

  useEffect(() => {
    if (!previewUrl || !canvasRef.current) return;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    const img = new Image();
    img.onload = () => {
      const targetW = result?.scene?.image_width || img.naturalWidth;
      const targetH = result?.scene?.image_height || img.naturalHeight;
      canvas.width = targetW;
      canvas.height = targetH;
      ctx.clearRect(0, 0, targetW, targetH);
      ctx.drawImage(img, 0, 0, targetW, targetH);

      if (!result?.scene) return;
      const items = [
        ...(result.scene.surfaces || []).map((s) => ({ ...s, label: s.type })),
        ...(result.scene.objects || []).map((o) => ({ ...o, label: o.category })),
      ];

      items.forEach((item) => {
        const col = colorFor(item.label);
        if (showMasks) {
          for (const ring of (item.polygons_px?.length ? item.polygons_px : [item.polygon_px || []])) {
          if (ring.length < 3) continue;
          ctx.save();
          ctx.beginPath();
          ring.forEach((pt, idx) => {
            if (idx === 0) ctx.moveTo(pt.x, pt.y);
            else ctx.lineTo(pt.x, pt.y);
          });
          ctx.closePath();
          ctx.fillStyle = `${col}44`;
          ctx.fill();
          ctx.lineWidth = 2;
          ctx.strokeStyle = col;
          ctx.stroke();
          ctx.restore();
          }
        }

        if (showBoxes && item.bbox) {
          const { x_min, y_min, x_max, y_max } = item.bbox;
          ctx.save();
          ctx.strokeStyle = col;
          ctx.lineWidth = 2;
          ctx.setLineDash([6, 4]);
          ctx.strokeRect(x_min, y_min, x_max - x_min, y_max - y_min);
          ctx.setLineDash([]);
          const tag = `${item.label} (${Math.round(item.confidence * 100)}%)`;
          ctx.font = "bold 14px Inter, sans-serif";
          const tw = ctx.measureText(tag).width + 10;
          ctx.fillStyle = col;
          ctx.fillRect(x_min, Math.max(0, y_min - 20), tw, 20);
          ctx.fillStyle = "#0f172a";
          ctx.fillText(tag, x_min + 5, Math.max(14, y_min - 5));
          ctx.restore();
        }
      });
    };
    img.src = previewUrl;
  }, [previewUrl, result, showMasks, showBoxes]);

  async function handleRunSegmentation(e) {
    e.preventDefault();
    if (!selectedFile) return;
    setLoading(true);
    setError("");
    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      if (!autoDiscover && concepts.trim()) formData.append("concepts", concepts.trim());
      formData.append("auto_discover", String(autoDiscover));
      formData.append("gemini_consent", String(autoDiscover && geminiConsent));
      formData.append("min_confidence", String(minConfidence));

      const res = await fetch("/api/v1/perception/segment", {
        method: "POST",
        body: formData,
      });
      const body = await res.json();
      if (!res.ok) {
        throw new Error(body.detail || body.message || `HTTP ${res.status}`);
      }
      setResult(body);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
    <section className="card" aria-label="Phase 1 SAM 3 Segmentation Tester">
      <h2>Phase 1: Roboflow SAM 3 Segmentation Tester</h2>
      <form className="seg-form" onSubmit={handleRunSegmentation}>
        <div className="form-row">
          <label>
            Room Photo (JPEG / PNG / WEBP):
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={(e) => {
                setSelectedFile(e.target.files?.[0] || null);
                setResult(null);
                setGeminiConsent(false);
                setError("");
              }}
            />
          </label>
        </div>

        <div className="form-row two-col">
          <label>
            Custom Concepts (optional, comma-separated, max 16):
            <input
              type="text"
              placeholder="wall, floor, sofa, table, lamp..."
              disabled={autoDiscover}
              value={concepts}
              onChange={(e) => setConcepts(e.target.value)}
            />
          </label>
          <label>
            Min Confidence ({minConfidence}):
            <input
              type="range"
              min="0.1"
              max="0.9"
              step="0.05"
              value={minConfidence}
              onChange={(e) => setMinConfidence(parseFloat(e.target.value))}
            />
          </label>
        </div>

        <div className="form-row">
          <label className="inline-check">
            <input type="checkbox" checked={autoDiscover} onChange={(e) => {
              setAutoDiscover(e.target.checked); setGeminiConsent(false);
            }} />
            Discover additional objects using Gemini
          </label>
          {autoDiscover && (
            <label className="inline-check">
              <input type="checkbox" checked={geminiConsent} onChange={(e) => setGeminiConsent(e.target.checked)} />
              I consent to sending this photo to Google Gemini. Free-tier content may be used to improve Google products. Without consent, only fixed SAM 3 detection runs.
            </label>
          )}
        </div>
        <div className="form-actions">
          <button type="submit" disabled={!selectedFile || loading}>
            {loading ? "Running SAM 3..." : "Run SAM 3 Segmentation"}
          </button>
          <label className="inline-check">
            <input
              type="checkbox"
              checked={showMasks}
              onChange={(e) => setShowMasks(e.target.checked)}
            />
            Masks
          </label>
          <label className="inline-check">
            <input
              type="checkbox"
              checked={showBoxes}
              onChange={(e) => setShowBoxes(e.target.checked)}
            />
            Bounding Boxes
          </label>
        </div>
      </form>

      {error && <p className="status-error">Error: {error}</p>}

      {previewUrl && (
        <div className="canvas-grid">
          <div>
            <h3>Original Image</h3>
            <img src={previewUrl} alt="Original room" className="preview-media" />
          </div>
          <div>
            <h3>SAM 3 Overlay</h3>
            <canvas ref={canvasRef} className="preview-media" />
          </div>
        </div>
      )}

      {result && (
        <div className="results-panel">
          <div className="status-grid">
            <div>
              <strong>Cache Hit:</strong> {result.cache_hit ? "Yes (0 credits)" : "No"}
            </div>
            <div>
              <strong>Latency:</strong> {result.latency_ms} ms
            </div>
            <div>
              <strong>Est. Credits:</strong> {result.estimated_credits}
            </div>
            <div>
              <strong>Dimensions:</strong> {result.scene.image_width} x {result.scene.image_height}
            </div>
          </div>

          {result.scene.discovery && (
            <div>
              <h3>Object discovery</h3>
              <p>Source: {result.scene.discovery.source} {result.scene.discovery.fallback_reason || ""}</p>
              <p>Candidate concepts: {result.scene.discovery.candidate_concepts.join(", ") || "None"}</p>
              <p>Unsegmented candidates: {result.scene.discovery.unsegmented_candidates.join(", ") || "None"}</p>
              <p>Not prompted: {result.scene.discovery.not_prompted.join(", ") || "None"}</p>
              <p>Live Gemini requests: {result.discovery_requests}; Gemini tokens reported: {result.discovery_tokens}; live SAM 3 requests: {result.sam3_requests}</p>
              <p>Discovery candidates are not confirmed geometry or available placement space.</p>
            </div>
          )}
          <h3>
            Detected Surfaces ({result.scene.surfaces.length}) &amp; Objects (
            {result.scene.objects.length})
          </h3>
          <table className="det-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Category</th>
                <th>Kind</th>
                <th>Confidence</th>
                <th>Flags</th>
              </tr>
            </thead>
            <tbody>
              {result.scene.surfaces.map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td>
                  <td>{s.type}</td>
                  <td>Surface</td>
                  <td>{(s.confidence * 100).toFixed(1)}%</td>
                  <td>scale: {result.scene.scale_status}</td>
                </tr>
              ))}
              {result.scene.objects.map((o) => (
                <tr key={o.id}>
                  <td>{o.id}</td>
                  <td>{o.category}</td>
                  <td>Object</td>
                  <td>{(o.confidence * 100).toFixed(1)}%</td>
                  <td>
                    {o.movable === null || o.movable === undefined
                      ? "uncertain"
                      : o.movable
                        ? "movable"
                        : "fixed"}
                    {o.obstacle ? ", obstacle" : ""}
                    {o.is_decoration ? ", decoration" : ""}
                    {o.polygons_px?.length > 1 ? `, ${o.polygons_px.length} parts` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <details>
            <summary>View Canonical RoomScene JSON</summary>
            <pre className="json-pre">{JSON.stringify(result, null, 2)}</pre>
          </details>
        </div>
      )}
    </section>
    <ReplacementTester existingImage={selectedFile} existingScene={result?.scene || null} />
    <details><summary>Advanced analysis and previous design tools</summary>
    <DepthTester existingImage={selectedFile} existingScene={result?.scene || null} />
    </details>
    </>
  );
}
