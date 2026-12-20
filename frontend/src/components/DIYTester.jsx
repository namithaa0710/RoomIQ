import React, {useEffect,useState} from "react";
import {useTranslation} from "react-i18next";
import {LanguagePicker,VoiceInput,SpeakText} from "./VoiceControls.jsx";

export default function DIYTester({spatialResult=null}) {
  const {t,i18n}=useTranslation();
  const [file,setFile]=useState(null),[budget,setBudget]=useState(500);
  const [materials,setMaterials]=useState(""),[instruction,setInstruction]=useState("Suggest DIY ideas using available items");
  const [language,setLanguage]=useState(i18n.language),[consent,setConsent]=useState(false),[live,setLive]=useState(false);
  const [result,setResult]=useState(null),[history,setHistory]=useState([]),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  useEffect(()=>setLanguage(i18n.language),[i18n.language]);
  async function call(path,options) {
    const r=await fetch("/api/v1/diy/"+path,options);
    const data=await r.json();
    if(!r.ok) throw new Error(typeof data.detail==="string"?data.detail:JSON.stringify(data.detail));
    return data;
  }
  async function run(fn) {
    setBusy(true);setError("");
    try {await fn()} catch(e){setError(e.message)} finally{setBusy(false)}
  }
  async function refresh(){setHistory((await call("history")).completed)}
  async function generate(){
    setResult(null);
    const f=new FormData();
    f.append("spatial_file",file||new Blob([JSON.stringify(spatialResult)],{type:"application/json"}),"spatial_result.json");
    f.append("request_json",JSON.stringify({budget_inr:Number(budget),language,instruction,
      available_materials:materials.split(",").map(s=>s.trim()).filter(Boolean),groq_consent:consent,allow_live:live}));
    try{setResult({...await call("generate",{method:"POST",body:f}),displayLanguage:language});}finally{setLive(false)}
  }
  async function complete(idea){
    await call("complete",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({scene_key:result.scene_key,idea})});
    setResult(prev=>({...prev,ideas:prev.ideas.filter(x=>x!==idea)}));
    await refresh();
  }
  return <section className="diy-tester">
    <h2>{t("diy")}</h2>
    <label>{t("spatialFile")} <input type="file" accept=".json,application/json" onChange={e=>setFile(e.target.files[0]||null)}/></label>
    {!file&&spatialResult&&<p>Using current saved room spatial result.</p>}
    <div><label>{t("budget")} <input type="number" min="0" max="100000" value={budget} onChange={e=>setBudget(e.target.value)}/></label></div>
    <div><label>{t("materials")} <input value={materials} placeholder="paper, fabric, frame" onChange={e=>setMaterials(e.target.value)}/></label></div>
    <div><label>Request <input value={instruction} onChange={e=>setInstruction(e.target.value)}/></label></div>
    <VoiceInput language={language} onText={setInstruction} disabled={busy} maxLength={500}/>
    <LanguagePicker language={language} onChange={setLanguage}/>
    <div><label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> I consent to sending compact room information and DIY history labels to Groq.</label></div>
    <div><label><input type="checkbox" checked={live} onChange={e=>setLive(e.target.checked)}/> Allow one live request if cache misses</label></div>
    <button disabled={busy||(!file&&!spatialResult)||!consent} onClick={()=>run(generate)}>{t("diyGenerate")}</button>{" "}
    <button disabled={busy} onClick={()=>run(refresh)}>{t("history")}</button>
    {busy&&<p>Working…</p>}{error&&<p role="alert">{error}</p>}
    {result&&<div><p>{result.source} · {result.requests} requests · {result.tokens} reported tokens</p>
      {result.notes.map(n=><p key={n}>{n}</p>)}
      {!result.ideas.length&&<p>No new validated suggestions.</p>}
      {result.ideas.map((idea,i)=><article key={i}>
        <h3>{idea.title}</h3><p>Estimated ₹{idea.cost_inr} · {idea.minutes} minutes · {idea.difficulty}</p>
        <p>Materials: {idea.materials.join(", ")}</p><p>Placement: {idea.region_id||idea.target_object_id||"Not assigned"}</p>
        <ol>{idea.steps.map((s,j)=><li key={j}>{s}</li>)}</ol>
        <SpeakText text={[idea.title,...idea.steps].join(". ").slice(0,2000)} language={result.displayLanguage||language}/>
        <button disabled={busy} onClick={()=>run(()=>complete(idea))}>{t("complete")}</button>
      </article>)}
    </div>}
    <h3>Completed projects</h3>
    {history.length?<ul>{history.map(r=><li key={r.id}>{r.idea.title}</li>)}</ul>:<p>No completed projects loaded.</p>}
  </section>;
}
