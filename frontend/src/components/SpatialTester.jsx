import DesignTester from "./DesignTester";
import { useEffect, useState } from "react";

export default function SpatialTester({ depthResult = null }) {
  const [depthFile,setDepthFile]=useState(null);
  const [photo,setPhoto]=useState(null);
  const [result,setResult]=useState(null);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(false);
  useEffect(()=>{setResult(null);setError("");},[depthFile,photo,depthResult]);
  async function run(e) {
    e.preventDefault();
    if (!depthFile && !depthResult) return;
    setLoading(true);setError("");setResult(null);
    try {
      const data=new FormData();
      data.append("depth_file",depthFile || new Blob([JSON.stringify(depthResult)],{type:"application/json"}),"depth_result.json");
      if(photo) data.append("file",photo);
      const res=await fetch("/api/v1/perception/spatial",{method:"POST",body:data});
      const body=await res.json();
      if(!res.ok) throw new Error(typeof body.detail==="string"?body.detail:`HTTP ${res.status}`);
      setResult(body);
    } catch(err) {setError(err.message);}
    finally {setLoading(false);}
  }
  const legend=[["#cd423e","Blocked / non-target"],["#64748b","Unknown"],["#e0a63c","Excluded visible surface"],["#249cac","Eligible, not selected"],["#23be5f","Candidate"]];
  return (
    <>
    <section className="card" aria-label="Phase 3 spatial analysis">
      <h2>Phase 3: Placement regions</h2>
      <p>Analyze a saved depth result locally. No cloud model requests.</p>
      <form className="seg-form" onSubmit={run}>
        <fieldset disabled={loading}>
          <label>Phase 2 depth result JSON <input type="file" accept=".json,application/json" onChange={e=>setDepthFile(e.target.files?.[0]||null)} /></label>
          {!depthFile && depthResult && <p>Using the current Phase 2 result.</p>}
          <label>Exact original photo (optional) <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setPhoto(e.target.files?.[0]||null)} /></label>
          <button type="submit" disabled={(!depthFile&&!depthResult)||loading}>{loading?"Analyzing...":"Detect placement regions"}</button>
        </fieldset>
      </form>
      {error && <p className="status-error" role="alert">{error}</p>}
      {result && <>
        <p>{result.region_details.length} candidate regions · {result.latency_ms} ms · {result.external_requests} new API requests</p>
        <div className="canvas-grid">
          <div><h3>Surface classification</h3><img className="preview-media" src={`data:image/png;base64,${result.classification_png}`} alt="Spatial classification showing occupied, uncertain, and candidate pixels" /></div>
          <div><h3>Candidate overlay ({result.overlay_source==="verified_canonical_photo"?"original photo":"depth map"})</h3><img className="preview-media" src={`data:image/png;base64,${result.overlay_png}`} alt="Numbered image-space candidate rectangles" /></div>
        </div>
        <div style={{display:"flex",gap:12,flexWrap:"wrap"}}>{legend.map(([color,label])=><span key={label}><span style={{background:color,display:"inline-block",width:12,height:12,marginRight:5}}/>{label}</span>)}</div>
        <p>Candidate regions are visible image-space suggestions, not confirmed empty 3D volume or physical fit. Pixel sizes are not centimetres.</p>
        <p>Unknown: {(100*result.coverage.unknown_pixels/result.coverage.total_pixels).toFixed(1)}% · Eligible: {(100*result.coverage.eligible_pixels/result.coverage.total_pixels).toFixed(1)}%</p>
        <table className="det-table"><thead><tr><th>#</th><th>Surface</th><th>Size (px)</th><th>Relative depth</th><th>Heuristic score</th></tr></thead>
          <tbody>{result.region_details.map((r,i)=><tr key={r.region_id}><td>{i+1}</td><td>{r.surface_type}</td><td>{r.width_px} × {r.height_px}</td><td>{r.depth_median.toFixed(3)}</td><td>{r.score.toFixed(3)}</td></tr>)}</tbody>
        </table>
        {!result.region_details.length && <p>No sufficiently large conservative region found.</p>}
        <button type="button" onClick={()=>{
          const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}));
          const a=document.createElement("a");a.href=url;a.download="room_spatial_result.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
        }}>Download spatial result JSON</button>
      </>}
    </section>
    <DesignTester spatialResult={result} />
    </>
  );
}
