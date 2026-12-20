import {useEffect,useRef,useState} from "react";
import {useTranslation} from "react-i18next";
import {languages,locales} from "../i18n.js";
import "./VoiceControls.css";

async function api(path,body){
  const res=await fetch("/api/v1/voice/"+path,{method:"POST",...(body instanceof FormData?{body}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
  const data=await res.json();
  if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:data.message||"Voice request failed: "+res.status);
  return data;
}
export function LanguagePicker({language,onChange}){
  const {t,i18n}=useTranslation();
  return <label className="voice-language">{t("language")} <select value={language||i18n.language} onChange={e=>onChange?onChange(e.target.value):i18n.changeLanguage(e.target.value)}>{languages.map(([code,name])=><option value={code} key={code}>{name}</option>)}</select></label>;
}
export function useVoiceStatus(){
  const [status,setStatus]=useState({});
  useEffect(()=>{let active=true;fetch("/api/v1/voice/status").then(r=>r.ok?r.json():{}).then(s=>{if(active)setStatus(s)}).catch(()=>{});return()=>{active=false}},[]);
  return status;
}
// Decode locally; send only bounded PCM WAV to avoid trusting user-supplied duration.
export async function toWav(blob){
  if(!blob||blob.size>8*1024*1024)throw Error("Choose an audio file smaller than 8 MB.");
  const Ctx=window.AudioContext||window.webkitAudioContext;
  if(!Ctx)throw Error("Audio decoding is not available in this browser.");
  const context=new Ctx();
  try{
    const decoded=await context.decodeAudioData(await blob.arrayBuffer());
    if(decoded.duration>30||decoded.duration<0.1)throw Error("Audio must be 0.1–30 seconds.");
    const n=Math.floor(decoded.duration*16000);
    const offline=new OfflineAudioContext(1,n,16000);
    const source=offline.createBufferSource();source.buffer=decoded;source.connect(offline.destination);source.start();
    const samples=(await offline.startRendering()).getChannelData(0);
    const buf=new ArrayBuffer(44+samples.length*2),d=new DataView(buf);
    const word=(p,s)=>{for(let i=0;i<s.length;i++)d.setUint8(p+i,s.charCodeAt(i))};
    word(0,"RIFF");d.setUint32(4,36+samples.length*2,true);word(8,"WAVE");word(12,"fmt ");d.setUint32(16,16,true);
    d.setUint16(20,1,true);d.setUint16(22,1,true);d.setUint32(24,16000,true);d.setUint32(28,32000,true);d.setUint16(32,2,true);d.setUint16(34,16,true);
    word(36,"data");d.setUint32(40,samples.length*2,true);
    samples.forEach((x,i)=>{x=Math.min(1,Math.max(-1,x));d.setInt16(44+i*2,x<0?x*32768:x*32767,true)});
    return new Blob([buf],{type:"audio/wav"});
  }finally{await context.close()}
}

export function VoiceInput({language,onText,disabled=false,maxLength=2000}){
  const {t}=useTranslation(),status=useVoiceStatus();
  const [audio,setAudio]=useState(null),[text,setText]=useState(""),[info,setInfo]=useState(""),[error,setError]=useState("");
  const [recording,setRecording]=useState(false),[busy,setBusy]=useState(false),[consent,setConsent]=useState(false),[live,setLive]=useState(false);
  const [auto,setAuto]=useState(true),[archiveConsent,setArchiveConsent]=useState(false),[withAudio,setWithAudio]=useState(false);
  const recorder=useRef(null),stream=useRef(null),timer=useRef(null),active=useRef(true);
  useEffect(()=>{active.current=true;return()=>{active.current=false;clearTimeout(timer.current);if(recorder.current?.state==="recording")recorder.current.stop();stream.current?.getTracks().forEach(x=>x.stop())}},[]);
  async function convert(blob){
    setBusy(true);setError("");setInfo("");setAudio(null);setText("");
    try{const wav=await toWav(blob);if(active.current)setAudio(wav)}catch(e){if(active.current)setError(e.message)}finally{if(active.current)setBusy(false)}
  }
  async function start(){
    setError("");setInfo("");setAudio(null);setText("");setBusy(true);
    try{
      if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error("Microphone unavailable. Allow microphone access in your browser.");
      const s=await navigator.mediaDevices.getUserMedia({audio:true});
      if(!active.current){s.getTracks().forEach(x=>x.stop());return}
      stream.current=s;
      const r=new MediaRecorder(s);recorder.current=r;const chunks=[];
      r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
      r.onstop=()=>{clearTimeout(timer.current);s.getTracks().forEach(x=>x.stop());if(!active.current)return;setRecording(false);convert(new Blob(chunks,{type:r.mimeType}))};
      r.start();setRecording(true);timer.current=setTimeout(()=>{if(r.state==="recording")r.stop()},28500);
    }catch(e){stream.current?.getTracks().forEach(x=>x.stop());setError(e.message)}finally{setBusy(false)}
  }
  async function transcribe(){
    setBusy(true);setError("");setInfo("");
    try{
      const f=new FormData();f.append("file",audio,"speech.wav");f.append("language",auto?"auto":language);f.append("consent",String(consent));f.append("allow_live",String(live));
      const d=await api("transcribe",f);setText(d.text);setInfo(d.detected_language+" · "+d.duration_seconds.toFixed(1)+"s · "+d.model_used+" · "+d.requests+" request(s)"+(d.cache_hit?" · cache":""));
    }catch(e){setError(e.message)}finally{setBusy(false);setLive(false)}
  }
  async function archive(){
    setBusy(true);setError("");
    try{const f=new FormData();f.append("text",text);f.append("language",language);f.append("kind","instruction");f.append("consent",String(archiveConsent));if(withAudio&&audio)f.append("file",audio,"speech.wav");const d=await api("archive",f);setInfo(t("saved")+" · "+d.record_id)}catch(e){setError(e.message)}finally{setBusy(false);setArchiveConsent(false)}
  }
  return <details className="voice-control"><summary>{t("voiceInput")}</summary><fieldset disabled={disabled||busy}>
    <div className="voice-row"><button type="button" disabled={recording} onClick={start}>{t("record")}</button><button type="button" disabled={!recording} onClick={()=>recorder.current?.stop()}>{t("stop")}</button>{recording&&<span role="status">● 30s max</span>}</div>
    {audio&&<p>WAV · {Math.round(audio.size/1024)} KB</p>}
    <label className="inline-check"><input type="checkbox" checked={auto} onChange={e=>setAuto(e.target.checked)}/> {t("autoDetect")}</label>
    <label className="inline-check"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>{t("consentSTT")}</label>
    <label className="inline-check"><input type="checkbox" checked={live} disabled={!status.groq} onChange={e=>setLive(e.target.checked)}/>{t("live")}</label>
    <button type="button" disabled={!audio||!consent||recording} onClick={transcribe}>{t("transcribe")}</button>
    <label>{t("transcript")}<textarea rows={3} maxLength={2000} value={text} onChange={e=>setText(e.target.value)}/></label>
    <p className="voice-note">{t("textHint")}</p>
    <button type="button" disabled={!text.trim()||text.length>maxLength} onClick={()=>onText(text.trim())}>{t("apply")}</button>
    {status.archive&&<details><summary>{t("archive")}</summary><label className="inline-check"><input type="checkbox" checked={archiveConsent} onChange={e=>setArchiveConsent(e.target.checked)}/>{t("archiveConsent")}</label><label className="inline-check"><input type="checkbox" checked={withAudio} disabled={!audio} onChange={e=>setWithAudio(e.target.checked)}/> Include recorded audio</label><button type="button" disabled={!archiveConsent||!text.trim()} onClick={archive}>{t("archive")}</button></details>}
    </fieldset>{busy&&<p role="status">{t("waiting")}</p>}{info&&<p role="status">{info}</p>}{error&&<p role="alert" className="status-error">{error}</p>}</details>;
}

export function SpeakText({text,language}){
  const {t}=useTranslation(),status=useVoiceStatus();
  const [provider,setProvider]=useState("browser"),[consent,setConsent]=useState(false),[live,setLive]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[audio,setAudio]=useState(null),[info,setInfo]=useState(""),[archiveConsent,setArchiveConsent]=useState(false);
  const manual=useRef(false);
  useEffect(()=>{if(!manual.current)setProvider(["en","hi"].includes(language)&&status.polly?"polly":status.gemini?"gemini":status.espeak?"espeak":"browser")},[language,status.polly,status.gemini,status.espeak]);
  useEffect(()=>{setAudio(null);setConsent(false);setLive(false);setError("");setInfo("")},[text,language,provider]);
  function speakLocal(){
    const synth=window.speechSynthesis;
    if(!synth)throw Error(t("localVoiceMissing"));
    const locale=locales[language]||"en-IN";
    const matched=synth.getVoices().filter(v=>v.localService&&v.lang.toLowerCase().split("-")[0]===locale.split("-")[0]);
    const voice=matched.find(v=>v.lang.toLowerCase()===locale.toLowerCase())||matched[0];
    if(!voice)throw Error(t("localVoiceMissing"));
    const u=new SpeechSynthesisUtterance(text);u.lang=voice.lang;u.voice=voice;synth.cancel();synth.speak(u);
  }
  async function listen(){
    setBusy(true);setAudio(null);setError("");setInfo("");
    try{
      if(provider==="browser"){speakLocal();return}
      const d=await api("synthesize",{text,language,provider,consent,allow_live:live});
      if(d.use_browser_fallback)speakLocal();
      else{setAudio("data:"+d.mime_type+";base64,"+d.audio_base64);setInfo(d.provider_used+" · "+d.requests+" request(s)")}
    }catch(e){setError(e.message)}finally{setBusy(false);setLive(false)}
  }
  async function archive(){
    setBusy(true);setError("");
    try{const f=new FormData();f.append("text",text);f.append("language",language);f.append("kind","response");f.append("consent",String(archiveConsent));const d=await api("archive",f);setInfo(t("saved")+" · "+d.record_id)}catch(e){setError(e.message)}finally{setBusy(false);setArchiveConsent(false)}
  }
  if(!text?.trim())return null;
  const external=["polly","gemini"].includes(provider);
  return <details className="voice-control"><summary>{t("listen")}</summary><fieldset disabled={busy}>
    <label>{t("provider")}<select value={provider} onChange={e=>{manual.current=true;setProvider(e.target.value)}}>
      <option value="browser">{t("browser")}</option><option value="polly" disabled={!["en","hi"].includes(language)}>Amazon Polly (EN/HI)</option><option value="gemini">Gemini TTS</option><option value="espeak">eSpeak NG</option>
    </select></label>
    {external&&<><label className="inline-check"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>{t("consentTTS")}</label><label className="inline-check"><input type="checkbox" checked={live} disabled={!status[provider]} onChange={e=>setLive(e.target.checked)}/>{t("live")}{!status[provider]?" (not configured)":""}</label></>}
    <button type="button" disabled={text.length>2000||(external&&!consent)} onClick={listen}>{t("listen")}</button>
    {audio&&<audio controls src={audio}/>}
    {status.archive&&<><label className="inline-check"><input type="checkbox" checked={archiveConsent} onChange={e=>setArchiveConsent(e.target.checked)}/>{t("archiveConsent")}</label><button type="button" disabled={!archiveConsent||text.length>2000} onClick={archive}>{t("archive")}</button></>}
    </fieldset>{busy&&<p>{t("waiting")}</p>}{info&&<p role="status">{info}</p>}{error&&<p className="status-error" role="alert">{error}</p>}</details>;
}

export function VoiceHistory(){
  const status=useVoiceStatus(),{t}=useTranslation();
  const [entries,setEntries]=useState(null),[consent,setConsent]=useState(false),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  if(!status.archive)return null;
  async function read(){
    setBusy(true);setError("");
    try{const f=new FormData();f.append("consent",String(consent));const d=await api("history",f);setEntries(d.entries)}catch(e){setError(e.message)}finally{setBusy(false);setConsent(false)}
  }
  return <section className="card"><h2>AWS voice history</h2><p>Only entries explicitly saved to the private archive.</p><label className="inline-check"><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/>Allow one DynamoDB history read</label><button type="button" onClick={read} disabled={!consent||busy}>Load latest saved entries</button>{entries?.map(e=><article key={e.record_id}><p><small>{e.kind} · {e.language} · {e.created_at}</small></p><p>{e.text}</p><SpeakText text={e.text} language={e.language}/></article>)}{entries?.length===0&&<p>No saved entries.</p>}{busy&&<p>{t("waiting")}</p>}{error&&<p role="alert" className="status-error">{error}</p>}</section>
}
