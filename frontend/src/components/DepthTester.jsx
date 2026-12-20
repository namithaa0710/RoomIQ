import SpatialTester from "./SpatialTester";
import { useEffect, useState } from "react";

export default function DepthTester({ existingImage = null, existingScene = null }) {
  const [image, setImage] = useState(null);
  const [sceneFile, setSceneFile] = useState(null);
  const [allowLive, setAllowLive] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const photo = image || existingImage;
  const [photoUrl, setPhotoUrl] = useState("");
  useEffect(() => {
    setResult(null); setError(""); setAllowLive(false);
  }, [photo, sceneFile, existingScene]);
  useEffect(() => {
    if (!photo) { setPhotoUrl(""); return; }
    const url = URL.createObjectURL(photo);
    setPhotoUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);
  async function run(e) {
    e.preventDefault();
    if (!photo || (!sceneFile && !existingScene)) return;
    setLoading(true); setError(""); setResult(null);
    try {
      const data = new FormData();
      data.append("file", photo);
      data.append("scene_file", sceneFile || new Blob([JSON.stringify(existingScene)], {type:"application/json"}), "scene.json");
      data.append("allow_live", String(allowLive));
      const res = await fetch("/api/v1/perception/depth", {method: "POST", body: data});
      const body = await res.json();
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`);
      setResult(body);
    } catch (err) { setError(err.message); }
    finally { setLoading(false); setAllowLive(false); }
  }
  const items = result ? [...result.scene.surfaces.map(s=>({...s,label:s.type})), ...result.scene.objects.map(o=>({...o,label:o.category}))] : [];
  return (
    <>
    <section className="card" aria-label="Phase 2 relative depth tester">
      <h2>Phase 2: Relative depth</h2>
      <p>Reuse an existing segmentation result. No Gemini or SAM 3 requests are made here.</p>
      <form className="seg-form" onSubmit={run}>
        <fieldset disabled={loading}>
          <label>Original room image <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setImage(e.target.files?.[0] || null)} /></label>
          {photo && <p>Selected: {photo.name}</p>}
          <label>Saved Phase 1B result JSON <input type="file" accept=".json,application/json" onChange={e=>setSceneFile(e.target.files?.[0] || null)} /></label>
          {!sceneFile && existingScene && <p>Using the current segmentation result.</p>}
          <label className="inline-check"><input type="checkbox" checked={allowLive} onChange={e=>setAllowLive(e.target.checked)} /> Allow one new Roboflow request if no cached depth exists</label>
          <button type="submit" disabled={!photo || (!sceneFile && !existingScene) || loading}>{loading ? "Estimating depth..." : "Load / estimate relative depth"}</button>
        </fieldset>
      </form>
      {error && <p className="status-error" role="alert">{error}</p>}
      {result && <>
        <p>Depth requests: {result.depth_requests}; estimated credits: {result.estimated_credits}; cache: {result.cache_hit ? "hit" : "miss"}</p>
        <div className="canvas-grid">
          <div><h3>Room image</h3><img className="preview-media" src={photoUrl} alt="Original room" /></div>
          <div><h3>Relative depth</h3><img className="preview-media" src={`data:image/png;base64,${result.heatmap_png}`} alt="Depth heatmap, blue far and red near" /></div>
        </div>
        <div style={{height:12, background:"linear-gradient(90deg,#232d96,#25aadc,#f5d742,#dc302a)"}} />
        <p>0 — farther &nbsp; | &nbsp; 1 — nearer. Relative values within this photo, not physical distances.</p>
        <table className="det-table">
          <thead><tr><th>Entity</th><th>Median</th><th>P10–P90</th><th>Mask pixels</th></tr></thead>
          <tbody>{items.map(item=><tr key={item.id}><td>{item.label} ({item.id})</td><td>{item.depth_relative == null ? "Unknown" : item.depth_relative.toFixed(3)}</td><td>{item.depth_stats ? `${item.depth_stats.p10.toFixed(3)}–${item.depth_stats.p90.toFixed(3)}` : "—"}</td><td>{item.depth_stats?.pixel_count ?? "—"}</td></tr>)}</tbody>
        </table>
        <button type="button" onClick={()=>{
          const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}));
          const a=document.createElement("a"); a.href=url; a.download="room_depth_result.json"; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
        }}>Download depth result JSON</button>
      </>}
    </section>
    <SpatialTester depthResult={result} />
    </>
  );
}
