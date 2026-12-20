import {useEffect,useRef,useState} from "react";
import {hitObjects,imagePoint,toggleSelection,selectAllRemovable,selectionManifest} from "./editorGeometry.js";
import "./RoomEditor.css";
import {useTranslation} from "react-i18next";
import {VoiceInput} from "./VoiceControls.jsx";

const STATUS={removable:"Removable candidate",confirm:"Needs confirmation",protected:"Protected"};
async function request(path,options) {
  const response=await fetch("/api/v1"+path,options);
  const data=await response.json();
  if (!response.ok) throw Error(typeof data.detail==="string"?data.detail:data.message||"Request failed: "+response.status);
  return data;
}

export default function RoomEditor({language="en",onExampleChange}) {
  const {t}=useTranslation();
  const [examples,setExamples]=useState([]),[photo,setPhoto]=useState(null),[sceneFile,setSceneFile]=useState(null);
  const [scene,setScene]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const [selected,setSelected]=useState(new Set()),[confirmed,setConfirmed]=useState(new Set());
  const [hovered,setHovered]=useState(""),[hits,setHits]=useState([]),[pending,setPending]=useState("");
  const [outlines,setOutlines]=useState(true),[autoConfirm,setAutoConfirm]=useState(false),[filter,setFilter]=useState("all"),[query,setQuery]=useState("");
  const [autoDiscover,setAutoDiscover]=useState(true),[geminiConsent,setGeminiConsent]=useState(false),[liveConsent,setLiveConsent]=useState(false);
  const [source,setSource]=useState(null),[removal,setRemoval]=useState(null),[modelStatus,setModelStatus]=useState(null);
  const [expandPx,setExpandPx]=useState(5),[allowOverlap,setAllowOverlap]=useState(false);
  const [fluxConsent,setFluxConsent]=useState(false),[fluxLive,setFluxLive]=useState(false),[productMode,setProductMode]=useState("remove"),[productFile,setProductFile]=useState(null),[catalogLive,setCatalogLive]=useState(false),[imageFetch,setImageFetch]=useState(false),[budget,setBudget]=useState(5000),[style,setStyle]=useState(""),[products,setProducts]=useState([]),[asin,setAsin]=useState("");
  const [backgroundPrompt,setBackgroundPrompt]=useState(""),[seed,setSeed]=useState(42);
  const canvas=useRef(null);
  function refreshModel(){request("/editor/flux/status").then(setModelStatus).catch(e=>setError(e.message))}
  useEffect(()=>{refreshModel()},[]);
  useEffect(()=>{request("/editor/examples").then(setExamples).catch(e=>setError(e.message))},[]);
  function clearSelections(){setBackgroundPrompt("");setRemoval(null);setFluxConsent(false);setFluxLive(false);setProducts([]);setAsin("");setProductFile(null);setProductMode("remove");setCatalogLive(false);setImageFetch(false);setSelected(new Set());setConfirmed(new Set());setPending("");setHits([]);setHovered("")}
  function reset(){onExampleChange?.(null);setScene(null);setSource(null);setRemoval(null);clearSelections();setError("");setQuery("");setFilter("all")}
  function load(data,origin){reset();setScene(data);setSource(origin);onExampleChange?.(origin.example||null)}
  async function run(fn){setBusy(true);setError("");try{await fn()}catch(e){setError(e.message)}finally{setBusy(false);setFluxLive(false);setCatalogLive(false);setImageFetch(false)}}
  async function prepare(raw,file){
    const form=new FormData();form.append("scene_file",raw,"scene.json");form.append("file",file);
    return request("/editor/prepare",{method:"POST",body:form});
  }
  async function detect(){
    const form=new FormData();form.append("file",photo);form.append("auto_discover",String(autoDiscover));form.append("gemini_consent",String(autoDiscover&&geminiConsent));
    const data=await request("/perception/segment",{method:"POST",body:form});
    const raw=new Blob([JSON.stringify(data)],{type:"application/json"});
    load(await prepare(raw,photo),{raw,photo});
    setLiveConsent(false);
  }
  function choose(o){
    if(busy)return;
    if(o.status==="protected") return;
    if(o.status==="confirm"&&!confirmed.has(o.id)&&!selected.has(o.id)){
      if(autoConfirm){setConfirmed(prev=>new Set([...prev,o.id]));setSelected(prev=>new Set([...prev,o.id]));setPending("");return;}
      setPending(o.id);return;
    }
    setSelected(prev=>toggleSelection(prev,o,confirmed));setPending("");
  }
  function confirmPending(){
    if(busy)return;
    const o=scene.objects.find(o=>o.id===pending);
    if(!o || o.status!=="confirm") return;
    setConfirmed(prev=>new Set([...prev,o.id]));setSelected(prev=>new Set([...prev,o.id]));setPending("");
  }
  function point(e){return scene&&imagePoint(e.clientX,e.clientY,e.currentTarget.getBoundingClientRect(),scene.width,scene.height)}
  function move(e){
    const p=point(e);if(!p)return;
    const h=hitObjects(scene.objects,p.x,p.y);
    const id=h[0]?.id||"";
    setHovered(prev=>prev===id?prev:id);
  }
  function click(e){
    if(busy)return;
    const p=point(e);if(!p)return;
    const h=hitObjects(scene.objects,p.x,p.y);
    setHits(h.map(o=>o.id));setPending("");
    if(h.length===1)choose(h[0]);
  }
  useEffect(()=>{
    if(!scene||!canvas.current)return;
    const ctx=canvas.current.getContext("2d");
    ctx.clearRect(0,0,scene.width,scene.height);
    for(const o of scene.objects){
      const active=selected.has(o.id),hover=hovered===o.id;
      if(!outlines&&!active&&!hover)continue;
      if(o.status==="protected"&&!hover)continue;
      for(const ring of o.polygons_px){
        if(ring.length<3)continue;
        ctx.beginPath();ring.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.closePath();
        ctx.strokeStyle=active?"#4de6c0":hover?"#fff":o.status==="confirm"?"#ffa755":"#e4f380";
        ctx.lineWidth=active||hover?Math.max(2,scene.width/320):Math.max(1,scene.width/650);
        ctx.fillStyle=active?"rgba(50,230,190,.28)":hover?"rgba(255,255,255,.18)":"rgba(0,0,0,0)";
        ctx.fill();ctx.stroke();
      }
    }
  },[scene,selected,hovered,outlines]);
  useEffect(()=>{setRemoval(null)},[selected,confirmed,expandPx,allowOverlap,backgroundPrompt,seed]);
  function editForm(){
    if(!source||!selected.size)throw Error("Select an object first.");
    const f=new FormData();
    if(source.example) f.append("example_id",source.example);
    else {f.append("scene_file",source.raw,"scene.json");f.append("file",source.photo);}
    const manifest=selectionManifest(scene,selected,confirmed);
    f.append("selection_json",JSON.stringify({image_sha256:scene.image_sha256,
      selected_ids:manifest.objects.map(o=>o.id),confirmed_ids:manifest.objects.filter(o=>o.user_confirmed).map(o=>o.id),
      expand_px:Number(expandPx),allow_containing_overlap:allowOverlap,background_prompt:backgroundPrompt,seed:Number(seed)}));
    return f;
  }
  useEffect(()=>{setProducts([]);setAsin("");setRemoval(null)},[selected,confirmed,expandPx,allowOverlap,scene,budget,style,productMode]);
  async function findProducts(){
    setProducts([]);setAsin("");setRemoval(null);
    const f=editForm();f.append("budget_inr",String(budget));f.append("style",style);f.append("allow_live",String(catalogLive));
    const data=await request("/editor/flux/search",{method:"POST",body:f});
    setProducts(data.products);
    if(!data.products.length)setError("No matching products. Change budget or style, or upload a product photo.");
  }
  async function remove(maskOnly){
    setRemoval(null);
    const f=editForm();
    if(maskOnly){f.append("mask_only","true");setRemoval(await request("/editor/removal",{method:"POST",body:f}));return;}
    f.append("allow_live",String(fluxLive));f.append("cloudflare_consent",String(fluxConsent));
    if(productMode==="upload"){
      if(!productFile)throw Error("Choose a product photograph.");
      f.append("product_file",productFile);
    }
    if(productMode==="amazon"){
      if(!asin)throw Error("Choose an Amazon listing.");
      f.append("asin",asin);f.append("budget_inr",String(budget));f.append("style",style);
      f.append("allow_image_fetch",String(imageFetch));
    }
    setRemoval(await request("/editor/flux/render",{method:"POST",body:f}));
    setFluxLive(false);refreshModel();
  }
  function save(){
    const blob=new Blob([JSON.stringify(selectionManifest(scene,selected,confirmed),null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="roomiq-selection.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  const entries=scene?.objects||[];
  const visible=entries.filter(o=>(filter==="all"||filter===o.status||(filter==="selected"&&selected.has(o.id)))&&o.category.toLowerCase().includes(query.toLowerCase()));
  const pendingObject=entries.find(o=>o.id===pending);
  const hoverObject=entries.find(o=>o.id===hovered);
  return <section className="room-editor" aria-label="Room editor">
    <header className="editor-intro"><div><h2>{t("roomEditor")}</h2><p>Select objects to remove or replace using Cloudflare FLUX. Your source photograph is kept unchanged.</p></div></header>
    <div className="editor-start">
      <div><h3>{t("savedRoom")}</h3><p>Open a previously analyzed photo without using any API credits.</p>
        <div className="editor-actions">{examples.map(ex=><button key={ex.id} disabled={busy} onClick={()=>run(async()=>load(await request("/editor/examples/"+ex.id),{example:ex.id}))}>{ex.label}</button>)}</div>
      </div>
      <div><h3>{t("ownRoom")}</h3><label>{t("roomPhoto")}<input disabled={busy} type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>{setPhoto(e.target.files?.[0]||null);setSceneFile(null);setLiveConsent(false);setGeminiConsent(false);reset()}}/></label>
        <label>Saved scene JSON (optional)<input key={photo?.name||"none"} disabled={busy||!photo} type="file" accept=".json" onChange={e=>setSceneFile(e.target.files?.[0]||null)}/></label>
        <button disabled={busy||!photo||!sceneFile} onClick={()=>run(async()=>load(await prepare(sceneFile,photo),{raw:sceneFile,photo}))}>{t("openScene")}</button>
        <details><summary>Analyze a new photo</summary>
          <label className="inline-check"><input type="checkbox" disabled={busy} checked={autoDiscover} onChange={e=>{setAutoDiscover(e.target.checked);setGeminiConsent(false)}}/> Discover additional objects with Gemini</label>
          {autoDiscover&&<label className="inline-check"><input type="checkbox" disabled={busy} checked={geminiConsent} onChange={e=>setGeminiConsent(e.target.checked)}/> Consent to Google Gemini processing (free-tier data may be used to improve its products).</label>}
          <label className="inline-check"><input type="checkbox" disabled={busy} checked={liveConsent} onChange={e=>setLiveConsent(e.target.checked)}/> Allow segmentation API requests if the cache misses.</label>
          <button disabled={busy||!photo||!liveConsent||(autoDiscover&&!geminiConsent)} onClick={()=>run(detect)}>{t("analyze")}</button>
        </details>
      </div>
    </div>
    {busy&&<p role="status">Processing room… Cloudflare editing may take up to three minutes.</p>}{error&&<p role="alert" className="status-error">{error}</p>}
    {scene&&<div className="editor-workspace" aria-busy={busy}>
      <div className="editor-photo">
        <div className="editor-toolbar"><span>{selected.size} selected · {entries.length} object groups</span><label className="inline-check"><input type="checkbox" checked={outlines} onChange={e=>setOutlines(e.target.checked)}/> Outlines</label><label className="inline-check"><input type="checkbox" disabled={busy} checked={autoConfirm} onChange={e=>setAutoConfirm(e.target.checked)}/> Auto-confirm uncertain</label></div>
        <div className="editor-stage">
          <img src={"data:image/jpeg;base64,"+scene.image_base64} alt="Canonical room photograph"/>
          <canvas ref={canvas} width={scene.width} height={scene.height} onPointerMove={move} onPointerLeave={()=>setHovered("")} onClick={click} aria-label="Click an object in the photo to select it. Use the object list for keyboard selection."/>
          {hoverObject&&<span className="editor-hover">{hoverObject.category} · {STATUS[hoverObject.status]}</span>}
        </div>
        <div className="editor-legend"><span><i className="legend-removable"/> Removable candidate</span><span><i className="legend-confirm"/> Needs confirmation</span><span><i className="legend-selected"/> Selected</span></div>
        {hits.length>1&&<div className="editor-picker"><strong>Objects at this point</strong>{hits.map(id=>{const o=entries.find(x=>x.id===id);return <button key={id} disabled={o.status==="protected"||busy} onMouseEnter={()=>setHovered(id)} onMouseLeave={()=>setHovered("")} onClick={()=>choose(o)}>{selected.has(id)?"Deselect":"Select"} {o.category} ({o.id}) · {STATUS[o.status]}</button>})}<button onClick={()=>setHits([])}>Close</button></div>}
        {hits.length===1&&entries.find(o=>o.id===hits[0])?.status==="protected"&&<p>That object is protected from editing.</p>}
        {pendingObject&&<div className="editor-picker"><strong>Confirm {pendingObject.category}</strong><p>This object may be attached or fixed. Only confirm if it is suitable for removal from the visualization.</p><button disabled={busy} onClick={confirmPending}>Confirm and select</button><button onClick={()=>setPending("")}>Cancel</button></div>}
      </div>
      <div className="editor-sidebar">
        <h3>{t("objects")}</h3><p>{scene.duplicate_count} duplicate detections grouped. {scene.protected_surface_ids.length} surface detections protected.</p>
        <div className="editor-actions"><button disabled={busy} onClick={()=>setSelected(prev=>selectAllRemovable(prev,entries))}>{t("selectAll")}</button><button disabled={busy} onClick={clearSelections}>{t("clear")}</button></div>
        <label>{t("findObjects")}<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="e.g. chair"/></label>
        <label>Filter<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All objects</option><option value="selected">Selected</option><option value="removable">Removable candidates</option><option value="confirm">Needs confirmation</option><option value="protected">Protected</option></select></label>
        <div className="editor-list">{visible.map(o=><button className={selected.has(o.id)?"editor-object active":"editor-object"} key={o.id} disabled={o.status==="protected"||busy} aria-pressed={selected.has(o.id)} onMouseEnter={()=>setHovered(o.id)} onMouseLeave={()=>setHovered("")} onFocus={()=>setHovered(o.id)} onBlur={()=>setHovered("")} onClick={()=>choose(o)}><span>{o.category}<small>{o.id} · {Math.round(o.confidence*100)}%</small></span><small>{STATUS[o.status]}{o.source_ids.length>1?" · "+o.source_ids.length+" detections":""}</small></button>)}{!visible.length&&<p>No matching objects.</p>}</div>
        <div className="editor-removal-controls">
          <h3>{t("editObjects")}</h3>
          <label>Mask edge expansion ({expandPx}px)<input disabled={busy} type="range" min="0" max="20" value={expandPx} onChange={e=>setExpandPx(+e.target.value)}/></label>
          <label className="inline-check"><input disabled={busy} type="checkbox" checked={allowOverlap} onChange={e=>setAllowOverlap(e.target.checked)}/> Allow editing inside a much larger overlapping non-fixed object mask (e.g. pillow on bed).</label>
          <p>{modelStatus?.live_configured?"Cloudflare FLUX configured. Live calls require your permission.":"Cloudflare live editing disabled. Configure verified Free plan and attempt limits in .env. Cache and mask previews remain available."}</p>
          <label>{t("action")}<select disabled={busy} value={productMode} onChange={e=>{setProductMode(e.target.value);setRemoval(null);setFluxLive(false)}}><option value="remove">{t("remove")}</option><option value="amazon">{t("replace")}</option><option value="upload">{t("uploadProduct")}</option></select></label>
          {productMode==="remove"&&<><label>Reconstruct as (optional)<textarea rows="3" maxLength="450" disabled={busy} value={backgroundPrompt} onChange={e=>setBackgroundPrompt(e.target.value)} placeholder="Automatic from selected object"/></label><VoiceInput language={language} onText={setBackgroundPrompt} disabled={busy} maxLength={450}/></>}
          {productMode!=="remove"&&selected.size!==1&&<p>Select exactly one object to replace.</p>}
          {productMode==="upload"&&<label>Product reference photo<input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={e=>{setProductFile(e.target.files?.[0]||null);setRemoval(null)}}/></label>}
          {productMode==="amazon"&&<>
            <label>{t("budget")}<input type="number" min="1" max="10000000" value={budget} disabled={busy} onChange={e=>setBudget(e.target.value)}/></label>
            <label>Style (optional, English search keywords)<input maxLength="60" value={style} disabled={busy} onChange={e=>setStyle(e.target.value)}/></label><VoiceInput language="en" onText={setStyle} disabled={busy} maxLength={60}/>
            <label className="inline-check"><input type="checkbox" checked={catalogLive} disabled={busy} onChange={e=>setCatalogLive(e.target.checked)}/> Allow one SerpApi search on cache miss.</label>
            <button disabled={busy||selected.size!==1||Number(budget)<1} onClick={()=>run(findProducts)}>Find Amazon products</button>
            {products.map(p=><div key={p.asin}><label className="inline-check"><input type="radio" name="flux-asin" checked={asin===p.asin} disabled={busy} onChange={()=>{setAsin(p.asin);setRemoval(null)}}/>{p.title} · ₹{p.price_inr}</label><a target="_blank" rel="noreferrer" href={p.url}>Amazon listing</a></div>)}
            <label className="inline-check"><input type="checkbox" checked={imageFetch} disabled={busy} onChange={e=>setImageFetch(e.target.checked)}/> Allow one Amazon CDN image download if missing.</label>
          </>}
          <label>Seed<input disabled={busy} type="number" min="0" max="2147483647" value={seed} onChange={e=>setSeed(Math.max(0,Math.min(2147483647,Math.floor(+e.target.value||0))))}/></label>
          <button disabled={busy} onClick={refreshModel}>Check configuration</button>
          <div className="editor-actions"><button disabled={!selected.size||busy} onClick={()=>run(()=>remove(true))}>{t("maskPreview")}</button></div>
          <p>FLUX uses a visual mask reference, not a hard edit boundary. Review the mask before generating; unselected geometry and colors may change.</p>
          <label className="inline-check"><input type="checkbox" checked={fluxConsent} disabled={busy} onChange={e=>setFluxConsent(e.target.checked)}/> I consent to sending the full room, selection mask and any product reference to Cloudflare.</label>
          <label className="inline-check"><input type="checkbox" checked={fluxLive} disabled={busy} onChange={e=>setFluxLive(e.target.checked)}/> Allow one live FLUX request if cache misses.</label>
          <button className="editor-primary" disabled={!selected.size||busy||(fluxLive&&(!fluxConsent||!modelStatus?.live_configured))||(productMode!=="remove"&&selected.size!==1)||(productMode==="upload"&&!productFile)||(productMode==="amazon"&&!asin)} onClick={()=>run(()=>remove(false))}>{fluxLive?t("generate"):t("cached")}</button>
          <button disabled={!selected.size||busy} onClick={save}>Save selection JSON</button>
        </div>
      </div>
    </div>}
    {removal&&<section className="editor-removal-result">
      <h3>{removal.output_base64?"Direct FLUX model output":"Edit mask preview"}</h3>
      <p>{(removal.coverage*100).toFixed(1)}% of image selected. {removal.preserved_overlap_pixels} overlapping pixels excluded from the reference mask. {removal.cache_hit?"Cached result.":""}</p>
      {removal.model&&<p>{removal.model} · {Math.round(removal.latency_ms/1000)}s · {removal.external_requests} new requests · {removal.estimated_neurons} estimated neurons</p>}
      {removal.output_base64?<><img style={{maxWidth:"100%"}} alt="Direct model output" src={"data:"+removal.output_mime+";base64,"+removal.output_base64}/>
        <p>Requested {removal.original_dimensions.join(" × ")}; received {removal.output_dimensions.join(" × ")}. {removal.dimensions_match_original?"Dimensions match.":"Dimensions differ; output has not been resized."}</p>
        {removal.outside_mask_changed_fraction!==null&&<p>Outside-mask pixels changed: {(removal.outside_mask_changed_fraction*100).toFixed(2)}%. Mean absolute RGB error: {removal.outside_mask_mean_absolute_rgb_error.toFixed(2)}.</p>}
        <p>AI-generated visualization. Geometry, physical fit and product identity are not guaranteed. No compositing or output resizing.</p>
        {removal.product&&<p><a href={removal.product.url} target="_blank" rel="noreferrer">{removal.product.title}</a> · ₹{removal.product.price_inr} (catalog snapshot)</p>}
        <a download={"roomiq-flux."+({"image/jpeg":"jpg","image/png":"png","image/webp":"webp"}[removal.output_mime]||"img")} href={"data:"+removal.output_mime+";base64,"+removal.output_base64}>Save direct model output</a>
        <details><summary>View selection mask</summary><img className="editor-result-mask" alt="Selection mask" src={"data:image/png;base64,"+removal.mask_png}/></details>
      </>:<img className="editor-result-mask" alt="White pixels requested for editing" src={"data:image/png;base64,"+removal.mask_png}/>}
      {removal.prompt&&<details><summary>Model prompt</summary><p>{removal.prompt}</p></details>}
      <button onClick={()=>setRemoval(null)}>Close preview</button>
    </section>}
  </section>
}
