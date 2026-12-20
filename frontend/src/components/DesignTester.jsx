import {useEffect,useState} from "react";
import {useTranslation} from "react-i18next";
import {LanguagePicker,VoiceInput,SpeakText} from "./VoiceControls.jsx";

export default function DesignTester({spatialResult=null}) {
  const {t,i18n}=useTranslation();
  const [spatialFile,setSpatialFile]=useState(null);
  const [photo,setPhoto]=useState(null);
  const [instruction,setInstruction]=useState("Suggest two small minimalist additions and reuse existing items.");
  const [budget,setBudget]=useState("5000");
  const [style,setStyle]=useState("minimalist");
  const [language,setLanguage]=useState(i18n.language);
  const [consent,setConsent]=useState(false);
  const [groqConsent,setGroqConsent]=useState(false);
  const [cloudflareConsent,setCloudflareConsent]=useState(false);
  const [allowThird,setAllowThird]=useState(false);
  const [provider,setProvider]=useState("auto");
  const [allowFallback,setAllowFallback]=useState(false);
  const [allowLive,setAllowLive]=useState(false);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState("");
  const [result,setResult]=useState(null);
  const [previous,setPrevious]=useState(null);
  const [locks,setLocks]=useState([]);
  useEffect(()=>setLanguage(i18n.language),[i18n.language]);
  useEffect(()=>{setResult(null);setPrevious(null);setLocks([]);setConsent(false);setGroqConsent(false);setCloudflareConsent(false);setAllowFallback(false);setAllowThird(false);setAllowLive(false);setError("");},[spatialFile,spatialResult,photo]);
  async function run(e) {
    e.preventDefault();
    setLoading(true);setError("");
    try {
      const number=Number(budget);
      if(!Number.isInteger(number)||number<0||budget.trim()==="")throw new Error("Enter a valid INR budget.");
      const data=new FormData();
      data.append("spatial_file",spatialFile||new Blob([JSON.stringify(spatialResult)],{type:"application/json"}),"spatial_result.json");
      if(photo)data.append("file",photo);
      data.append("request_json",JSON.stringify({instruction,budget_inr:number,style,language,previous_plan:previous,locked_item_ids:locks,consent,groq_consent:groqConsent,cloudflare_consent:cloudflareConsent,provider,allow_live:allowLive,allow_live_fallback:allowLive&&allowFallback&&eligibleCount>=2&&provider==="auto",allow_third_live_call:allowLive&&allowFallback&&allowThird&&eligibleCount===3&&provider==="auto"}));
      const res=await fetch("/api/v1/design/reason",{method:"POST",body:data});
      const body=await res.json();
      if(!res.ok)throw new Error(typeof body.detail==="string"?body.detail:body.detail?.message||`HTTP ${res.status}`);
      setResult(body);if(body.plan){setPrevious(body.plan);setLocks(body.plan.locked_item_ids);}
    }catch(e){setError(e.message);}finally{setLoading(false);setAllowLive(false);setAllowFallback(false);setAllowThird(false); }
  }
  async function loadPlan(file) {
    if(!file)return;
    try {
      if(file.size>256000)throw new Error("Plan file too large.");
      const data=JSON.parse(await file.text());
      const p=data.plan||data;
      if(!p.plan_id||!Array.isArray(p.items))throw new Error("Invalid design plan.");
      setPrevious(p);setLocks(p.locked_item_ids||[]);setBudget(String(p.budget_inr));setStyle(p.style);setLanguage(p.language);setResult(null);
    }catch(e){setError(e.message);}
  }
  const eligibleCount=[consent,groqConsent,cloudflareConsent].filter(Boolean).length;
  const displayed=previous;
  return <section className="card" aria-label="Phase 6 design reasoning">
    <h2>{t("design")}</h2>
    <p>Generate design ideas and generic Amazon search requirements. No real products or prices are fetched.</p>
    <form className="seg-form" onSubmit={run}>
      <fieldset disabled={loading}>
        <label>{t("spatialFile")} <input type="file" accept=".json,application/json" onChange={e=>setSpatialFile(e.target.files?.[0]||null)}/></label>
        {!spatialFile&&spatialResult&&<p>Using current spatial result.</p>}
        <label>Exact original photo (optional; Gemini only; Groq and Cloudflare use text evidence) <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setPhoto(e.target.files?.[0]||null)}/></label>
        <label>Resume saved design plan (optional) <input type="file" accept=".json,application/json" onChange={e=>loadPlan(e.target.files?.[0])}/></label>
        <label>{t("instruction")} <textarea rows={3} maxLength={2000} value={instruction} onChange={e=>setInstruction(e.target.value)}/></label>
        <VoiceInput language={language} onText={setInstruction} disabled={loading}/>
        <label>{t("budget")} <input type="number" min={0} max={10000000} step={1} value={budget} onChange={e=>setBudget(e.target.value)}/></label>
        <label>{t("style")} <input value={style} maxLength={120} onChange={e=>setStyle(e.target.value)}/></label>
        <LanguagePicker language={language} onChange={setLanguage}/>
        <label className="inline-check"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> Consent to Gemini processing room data and optional photo, including use of cached results</label>
        <label>Reasoning provider <select value={provider} onChange={e=>{setProvider(e.target.value);setAllowLive(false);setAllowFallback(false);setAllowThird(false); }}><option value="auto">Automatic (Gemini initial / Groq edits / Cloudflare fallback)</option><option value="gemini">Gemini only</option><option value="groq">Groq only</option><option value="cloudflare">Cloudflare only</option></select></label>
        <label className="inline-check"><input type="checkbox" checked={groqConsent} onChange={e=>setGroqConsent(e.target.checked)}/> Consent to Groq processing compact room data and cached outputs (no photo)</label>
        <label className="inline-check"><input type="checkbox" checked={cloudflareConsent} onChange={e=>setCloudflareConsent(e.target.checked)}/> Consent to Cloudflare processing compact room data and cached outputs (no photo)</label>
        <label className="inline-check"><input type="checkbox" checked={allowLive} onChange={e=>{setAllowLive(e.target.checked);if(!e.target.checked){setAllowFallback(false);setAllowThird(false);}}}/> Allow one new provider call if cache miss</label>
        {provider==="auto"&&<label className="inline-check"><input type="checkbox" checked={allowFallback} disabled={!allowLive||eligibleCount<2} onChange={e=>{setAllowFallback(e.target.checked);if(!e.target.checked)setAllowThird(false);}}/> Also authorize one fallback call if first provider fails (maximum two total)</label>}
        {provider==="auto"&&<label className="inline-check"><input type="checkbox" checked={allowThird} disabled={!allowLive||!allowFallback||eligibleCount!==3} onChange={e=>setAllowThird(e.target.checked)}/> Separately authorize a third outbound attempt if both prior providers fail (maximum three total)</label>}
        <button type="submit" disabled={loading||(!spatialFile&&!spatialResult)||!(provider==="gemini"?consent:provider==="groq"?groqConsent:provider==="cloudflare"?cloudflareConsent:eligibleCount>0)||!instruction.trim()}>{loading?t("waiting"):previous?t("designEdit"):t("designGenerate")}</button>
        {previous&&<button type="button" onClick={()=>{setPrevious(null);setResult(null);setLocks([]);}}>Start a new plan</button>}
      </fieldset>
    </form>
    {error&&<p className="status-error" role="alert">{error}</p>}
    {result&&<><p>{result.message}</p><SpeakText text={result.message} language={result.plan?.language||language}/><p>Provider: {result.provider||result.source} · Model: {result.model||"none"} · Attempts: {result.requests} · Tokens reported: {result.tokens} · Cloudflare Neurons (local estimate): {result.cloudflare_neurons??0} · Cache: {String(result.cache_hit)} · Fallback: {String(result.fallback_used)} · Amazon calls: 0</p></>}
    {displayed&&<>
      {!result&&<p>Imported plan is unverified until server validation. Start a new plan if the legacy plan is rejected.</p>}
      <h3>Revision {displayed.revision} — allocated ₹{displayed.allocated_budget_inr} / ₹{displayed.budget_inr}</h3>
      {displayed.items.map(i=><div key={i.item_id} className="status-grid">
        <div><strong>{i.action}: {i.title}</strong><p>{i.rationale}</p>{i.requires_mobility_confirmation&&<p>Confirm that this existing object can be moved or modified.</p>}<p>{i.item_id}{i.target_object_id?` · ${i.target_object_id}`:""}{i.region_id?` · ${i.region_id}`:""}</p></div>
        <label><input type="checkbox" disabled={loading} checked={locks.includes(i.item_id)} onChange={e=>setLocks(old=>e.target.checked?[...old,i.item_id]:old.filter(x=>x!==i.item_id))}/> {t("keepIdea")}</label>
        {i.requirements.map((r,n)=><p key={n}>Amazon.in search idea: {r.search_query} — maximum allocation ₹{r.maximum_budget_inr} (not a quoted price)</p>)}
      </div>)}
      <p>All physical fit and unknown movability remain unverified.</p>
      <button type="button" disabled={!result||result.clarification_needed} onClick={()=>{
        const url=URL.createObjectURL(new Blob([JSON.stringify(result||{plan:displayed},null,2)],{type:"application/json"}));
        const a=document.createElement("a");a.href=url;a.download="room_design_result.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
      }}>Download design intentions JSON</button>
    </>}
  </section>;
}
