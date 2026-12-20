import React,{useState,useRef,useEffect} from "react";

// Horizontal 360-degree navigation for a genuine equirectangular panorama.
// This is not 3D reconstruction; it wraps the real photo, not invented imagery.
function Panorama({src}) {
  const [yaw,setYaw]=useState(0), drag=useRef(null);
  return <div>
    <label>Panorama orientation <input type="range" min="0" max="360" value={yaw} onChange={e=>setYaw(+e.target.value)}/></label>
    <div role="img" aria-label="Interactive horizontal panorama" style={{height:260,maxWidth:520,overflow:"hidden",cursor:"grab",touchAction:"none",
      backgroundImage:"url("+src+")",backgroundSize:"auto 100%",backgroundRepeat:"repeat-x",backgroundPosition:(-yaw/360*520)+"px center"}}
      onPointerDown={e=>{drag.current=[e.clientX,yaw];e.currentTarget.setPointerCapture(e.pointerId)}}
      onPointerMove={e=>{if(drag.current)setYaw((drag.current[1]+(drag.current[0]-e.clientX)*.7+3600)%360)}}
      onPointerUp={()=>drag.current=null} onPointerCancel={()=>drag.current=null}/>
    <p>Horizontal panorama preview; no 3D movement or perspective reconstruction.</p>
  </div>
}

export default function ShoppingPreviewTester(){
  const [spatial,setSpatial]=useState(null),[planFile,setPlanFile]=useState(null),[photo,setPhoto]=useState(null);
  const [plan,setPlan]=useState(null),[item,setItem]=useState(""),[index,setIndex]=useState(0),[live,setLive]=useState(false),[fetchImages,setFetchImages]=useState(false);
  const [replace,setReplace]=useState(false),[products,setProducts]=useState([]),[picks,setPicks]=useState({}),[result,setResult]=useState(null);
  const [bundleResult,setBundleResult]=useState(null);
  const [message,setMessage]=useState(""),[busy,setBusy]=useState(false),[query,setQuery]=useState(""),[craftBudget,setCraftBudget]=useState(300),[panorama,setPanorama]=useState(null);
  useEffect(()=>()=>{if(panorama)URL.revokeObjectURL(panorama)},[panorama]);
  async function run(fn){setBusy(true);setMessage("");try{await fn()}catch(e){setMessage(e.message)}finally{setBusy(false)}}
  function form(){let f=new FormData();f.append("spatial_file",spatial);f.append("plan_file",planFile);return f}
  async function call(path,body,headers){const r=await fetch("/api/v1/"+path,{method:"POST",body,headers});let d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:JSON.stringify(d.detail));return d}
  async function search(){const f=form();f.append("item_id",item);f.append("requirement_index",String(index));f.append("allow_live",String(live));const d=await call("shopping/search",f);setProducts(d.products);setMessage(d.requests+" search requests; price snapshot, fit unverified.")}
  async function details(p){const f=form();f.append("item_id",item);f.append("asin",p.asin);f.append("requirement_index",String(index));f.append("allow_live",String(live));const d=await call("shopping/details",f);setMessage("Listing dimensions: "+(d.dimensions_text||"Unavailable")+"; "+d.requests+" requests. Physical fit unverified.")}
  async function autoSelect(){const f=form();f.append("check_image_suitability","true");f.append("allow_image_fetch",String(fetchImages));const d=await call("shopping/bundle",f);setBundleResult(d);setResult(null);setPicks(Object.fromEntries(d.picks.map(p=>[p.item_id,p.asin])));setMessage("Cache-only catalog selection: ₹"+d.total_inr+"; "+d.missing.length+" unavailable items.")}
  async function render(){const f=form();f.append("file",photo);f.append("request_json",JSON.stringify({picks:Object.entries(picks).map(([item_id,asin])=>({item_id,asin})),allow_image_fetch:fetchImages,allow_replacement:replace}));setResult(await call("visualization/render",f))}
  const items=plan?.items?.filter(x=>x.requirements.length)||[];const current=items.find(x=>x.item_id===item);
  return <section>
    <h2>Amazon products and room preview</h2>
    <label>Phase 3 spatial JSON <input type="file" accept=".json" onChange={e=>{setSpatial(e.target.files[0]);setPicks({});setResult(null);setProducts([]);setBundleResult(null)}}/></label>
    <div><label>Phase 5/6 design JSON <input type="file" accept=".json" onChange={e=>run(async()=>{const f=e.target.files[0];const d=JSON.parse(await f.text());const p=d.plan||d;setPlanFile(f);setPlan(p);setItem(p.items.find(i=>i.requirements.length)?.item_id||"");setIndex(0);setPicks({});setProducts([]);setResult(null);setBundleResult(null)})}/></label></div>
    <label>Original room photograph <input type="file" accept="image/*" onChange={e=>{setPhoto(e.target.files[0]);setResult(null)}}/></label>
    <div><label>Design item <select value={item} onChange={e=>{setItem(e.target.value);setIndex(0);setProducts([])}}>{items.map(i=><option key={i.item_id} value={i.item_id}>{i.title}</option>)}</select></label></div>
    <label>Requirement <select value={index} onChange={e=>{setIndex(+e.target.value);setProducts([])}}>{current?.requirements.map((r,i)=><option key={i} value={i}>{r.search_query}</option>)}</select></label>
    <div><label><input type="checkbox" checked={live} onChange={e=>setLive(e.target.checked)}/> Allow one live SerpApi request per click if cache misses</label></div>
    <button disabled={busy||!spatial||!planFile||!item} onClick={()=>run(search)}>Search Amazon India</button>
    <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(175px,1fr))",gap:12}}>
      {products.map(p=><article key={p.asin}>{fetchImages&&p.image_url&&<img src={p.image_url} loading="lazy" alt="" style={{width:"100%",height:130,objectFit:"contain"}}/>}<h4>{p.title}</h4><p>₹{p.price_inr} · {p.rating??"unrated"}</p><a href={p.url} target="_blank" rel="noreferrer">View on Amazon</a><div><button disabled={busy} onClick={()=>run(()=>details(p))}>Listing dimensions</button>{index===0&&["add","replace"].includes(current?.action)&&<button onClick={()=>{setPicks({...picks,[item]:p.asin});setResult(null)}}>Select for preview</button>}</div></article>)}
    </div>
    <button disabled={busy||!spatial||!planFile} onClick={()=>run(autoSelect)}>Auto-select preview-suitable products</button><p>{Object.keys(picks).length} selected.</p>
    {bundleResult&&<div>
      {bundleResult.missing.map(s=><div key={s.item_id}><p><strong>{items.find(i=>i.item_id===s.item_id)?.title||s.item_id}:</strong> {s.reason}</p>
      {(bundleResult.products_by_item?.[s.item_id]||[]).map(p=><div key={p.asin}><a href={p.url} target="_blank" rel="noreferrer">{p.title}</a> · ₹{p.price_inr} (cached listing, not preview verified)</div>)}</div>)}
    </div>}
    <button onClick={()=>{setPicks({});setResult(null);setBundleResult(null)}}>Clear selections</button>
    <div><label><input type="checkbox" checked={fetchImages} onChange={e=>setFetchImages(e.target.checked)}/> Allow Amazon CDN image downloads for rendering</label></div>
    <div><label><input type="checkbox" checked={replace} onChange={e=>setReplace(e.target.checked)}/> Allow conservative replacement previews</label></div>
    <button disabled={busy||!photo||!spatial||!planFile} onClick={()=>run(render)}>{Object.keys(picks).length?"Render room preview":"Show original room (no selection)"}</button>
    {result&&<>{result.preview_status==="no_safe_placement"&&<p role="status">No safe placement available. The original room is unchanged.</p>}<div style={{display:"grid",gridTemplateColumns:"1fr 1fr",gap:10}}>{["before","after"].map(k=><div key={k}><h3>{k}</h3><img alt={k+" room image"} style={{width:"100%"}} src={"data:image/png;base64,"+result[k+"_png"]}/></div>)}</div>{result.placed.length>0&&<a download="roomiq-preview.png" href={"data:image/png;base64,"+result.after_png}>Save preview PNG</a>}<p>Placed: {result.placed.length}; product total ₹{result.total_inr}. Fit unverified.</p>{result.skipped.map((s,i)=><p key={i}>{s.item_id}: {s.reason}</p>)}</>}
    <h3>DIY craft supplies</h3><input value={query} placeholder="e.g. jute twine" onChange={e=>setQuery(e.target.value)}/><input type="number" min="1" value={craftBudget} onChange={e=>setCraftBudget(+e.target.value)}/>
    <button disabled={busy||!query.trim()} onClick={()=>run(async()=>{let d=await call("shopping/craft",JSON.stringify({query,maximum_budget_inr:craftBudget,allow_live:live}),{"Content-Type":"application/json"});setMessage(d.products.map(p=>p.title+" ₹"+p.price_inr+" "+p.url).join("\n")||"No eligible results.")})}>Search supplies</button>
    <h3>360° panorama viewer (optional)</h3>
    <label>Upload a genuine complete 2:1 equirectangular panorama <input type="file" accept="image/*" onChange={e=>{const f=e.target.files[0];if(!f)return;const u=URL.createObjectURL(f),im=new Image();im.onload=()=>{if(Math.abs(im.width/im.height-2)<.03)setPanorama(u);else{URL.revokeObjectURL(u);setMessage("A complete 2:1 panoramic photo is required.")}};im.onerror=()=>URL.revokeObjectURL(u);im.src=u}}/></label>
    {panorama&&<Panorama src={panorama}/>}
    {message&&<pre style={{whiteSpace:"pre-wrap"}} role="status">{message}</pre>}
  </section>
}
