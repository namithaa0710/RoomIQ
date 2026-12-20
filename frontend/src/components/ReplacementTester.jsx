import {useEffect,useState} from "react";

export default function ReplacementTester({existingImage=null,existingScene=null}) {
  const [file,setFile]=useState(null),[photo,setPhoto]=useState(null),[targets,setTargets]=useState([]);
  const [target,setTarget]=useState(""),[budget,setBudget]=useState(5000),[style,setStyle]=useState("");
  const [confirm,setConfirm]=useState(false),[live,setLive]=useState(false),[images,setImages]=useState(false);
  const [products,setProducts]=useState([]),[asin,setAsin]=useState(""),[result,setResult]=useState(null);
  const [busy,setBusy]=useState(false),[message,setMessage]=useState("");
  const currentPhoto=photo||existingImage;
  const chosen=targets.find(t=>t.object_id===target);
  const resetResults=()=>{setProducts([]);setAsin("");setResult(null);setMessage("")};
  useEffect(()=>{setTargets([]);setTarget("");setConfirm(false);resetResults()},[file,existingScene,photo,existingImage]);
  function form(){
    const f=new FormData();
    if(file) f.append("scene_file",file);
    else if(existingScene) f.append("scene_file",new Blob([JSON.stringify(existingScene)],{type:"application/json"}),"scene.json");
    else throw Error("Analyze a photo or upload its saved scene JSON first.");
    return f;
  }
  function appendRequest(f){
    f.append("request_json",JSON.stringify({target_object_id:target,budget_inr:Number(budget),style,confirm_movable:confirm}));
    return f;
  }
  async function call(path,f){
    const r=await fetch("/api/v1/replacement/"+path,{method:"POST",body:f});
    const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:JSON.stringify(d.detail));return d;
  }
  async function run(fn){
    setBusy(true);setMessage("");try{await fn()}catch(e){setMessage(e.message)}finally{setBusy(false)}
  }
  async function inspect(){
    resetResults();const d=await call("targets",form());setTargets(d.targets);setTarget(d.targets.find(t=>t.eligible)?.object_id||"");setConfirm(false);
  }
  async function search(){
    resetResults();const f=appendRequest(form());f.append("allow_live",String(live));
    const d=await call("search",f);setProducts(d.products);
    setMessage(d.query+" · "+d.requests+" new catalog request(s) · "+d.products.length+" matching listings. Price snapshot; verify on Amazon.");
  }
  async function render(){
    setResult(null);const f=appendRequest(form());f.append("file",currentPhoto);
    if(asin) f.append("asin",asin);
    f.append("allow_image_fetch",String(images));
    setResult(await call("render",f));
  }
  return <section className="card">
    <h2>Replace an existing item</h2>
    <p>Choose a detected object, find an Amazon India alternative, and preview it in the same location. No new decorations are added.</p>
    <fieldset disabled={busy}>
      <label>Saved scene JSON (optional) <input type="file" accept=".json" onChange={e=>setFile(e.target.files?.[0]||null)}/></label>
      {!file&&existingScene&&<p>Using the current segmentation result.</p>}
      <label>Matching original photo (optional if already uploaded) <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setPhoto(e.target.files?.[0]||null)}/></label>
      <button disabled={!file&&!existingScene} onClick={()=>run(inspect)}>List existing objects</button>
      {targets.length>0&&<>
        <label>Object to replace <select value={target} onChange={e=>{setTarget(e.target.value);setConfirm(false);resetResults()}}>
          <option value="">Select object</option>
          {targets.filter(t=>t.eligible).map(t=><option key={t.object_id} value={t.object_id}>{t.category} — {t.object_id} ({Math.round(t.confidence*100)}%)</option>)}
        </select></label>
        {!targets.some(t=>t.eligible)&&<p>No sufficiently clear supported objects were detected.</p>}
        <details><summary>Other detections and reasons</summary>{targets.filter(t=>!t.eligible).map(t=><p key={t.object_id}>{t.category} ({t.object_id}): {t.reason}</p>)}</details>
        {chosen&&<>
          <label><input type="checkbox" checked={confirm} onChange={e=>{setConfirm(e.target.checked);resetResults()}}/> I confirm this object is movable/replaceable{chosen.requires_mobility_confirmation?" (model was uncertain)":""}.</label>
          <label>Maximum budget (₹) <input type="number" min="1" max="10000000" value={budget} onChange={e=>{setBudget(e.target.value);resetResults()}}/></label>
          <label>Preferred style (optional) <input value={style} maxLength="60" placeholder="e.g. modern wood" onChange={e=>{setStyle(e.target.value);resetResults()}}/></label>
          <label><input type="checkbox" checked={live} onChange={e=>setLive(e.target.checked)}/> Allow one SerpApi search if cache is missing (local caps still apply)</label>
          <button disabled={!confirm||!(Number(budget)>0)} onClick={()=>run(search)}>Find matching Amazon products</button>
        </>}
      </>}
      {products.length>0&&<>
        <p>Choose a listing, or automatically test up to three matching products.</p>
        <label><input type="radio" name="replacement-product" checked={!asin} onChange={()=>{setAsin("");setResult(null)}}/> Auto-select best mask fit</label>
        {products.map(p=><div key={p.asin}><label><input type="radio" name="replacement-product" checked={asin===p.asin} onChange={()=>{setAsin(p.asin);setResult(null)}}/> {p.title} · ₹{p.price_inr}</label> <a href={p.url} target="_blank" rel="noreferrer">Amazon listing</a></div>)}
        <label><input type="checkbox" checked={images} onChange={e=>setImages(e.target.checked)}/> Allow up to three Amazon CDN product image downloads (also requires server permission)</label>
        <button disabled={!currentPhoto||!confirm} onClick={()=>run(render)}>Preview replacement</button>
      </>}
    </fieldset>
    {busy&&<p role="status">Working...</p>}
    {message&&<p role="status">{message}</p>}
    {result&&<>
      <div className="canvas-grid">{["before","after"].map(k=><div key={k}><h3>{k==="before"?"Original":"Replacement preview"}</h3><img className="preview-media" alt={k+" room"} src={"data:image/png;base64,"+result[k+"_png"]}/></div>)}</div>
      {result.placed?<><p>{result.placed.title} · ₹{result.placed.price_inr} · Physical fit unverified.</p><a href={result.placed.url} target="_blank" rel="noreferrer">View actual Amazon product</a><p>{result.placed.background_estimated_pixels} estimated background pixels.</p><a download="roomiq-replacement.png" href={"data:image/png;base64,"+result.after_png}>Save preview</a></>:<p>No reliable replacement could be rendered. Original photo retained.</p>}
      {result.skipped.map((s,i)=><p key={i}>{s.asin||"Preview"}: {s.reason}</p>)}
      <p>Approximate 2D visualization, not actual size or a guaranteed view of the purchased product.</p>
    </>}
  </section>
}
