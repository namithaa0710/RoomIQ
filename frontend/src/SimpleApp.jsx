import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { LanguagePicker, toWav } from "./components/VoiceControls.jsx";
import { locales } from "./i18n.js";
import { hitObjects, imagePoint } from "./components/editorGeometry.js";
import {AccountGate, PreferencePanel, CompareView, SavedDesigns, defaultPrefs, currentAccount, forgetAccount, authFetch, studioApi, imageData} from "./components/StudioFeatures.jsx";
import logo from "./assets/roomiq-logo.webp";
import living from "./assets/living_room.jpeg";
import bedroom from "./assets/bed_room.jpeg";
import study from "./assets/study_room.jpeg";

const photos={living_room:living,bed_room:bedroom,study_room:study};
const consentKey="roomiq-studio-privacy-v1";
function hasConsent(){try{return sessionStorage.getItem(consentKey)==="yes"}catch{return false}}
function Logo({large=false}){return <div className={"brand-mark"+(large?" brand-large":"")}><img src={logo} alt="RoomIQ"/></div>}
function Icon({name,size=20}){
 const paths={camera:<><path d="M4 6h4l2-3h4l2 3h4a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z"/><circle cx="12" cy="13" r="4"/></>,upload:<><path d="M12 16V3m-5 5 5-5 5 5M4 16v4h16v-4"/></>,mic:<><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-4 0h8"/></>,send:<><path d="m3 3 19 9-19 9 4-9-4-9zm4 9h15"/></>,stop:<rect x="6" y="6" width="12" height="12" rx="2"/>,sound:<><path d="M3 9h4l5-4v14l-5-4H3zM16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14"/></>,arrow:<path d="M3 12h17m-6-6 6 6-6 6"/>,check:<path d="m5 12 4 4L19 6"/>,plus:<path d="M12 5v14M5 12h14"/>,download:<path d="M12 3v13m-5-5 5 5 5-5M4 18v3h16v-3"/>,chat:<path d="M20 11a8 8 0 1 1-15 4L3 21l6-2a8 8 0 0 0 11-8Z"/>};
 return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>
}
function PrivacyNote(){return <details className="privacy-note"><summary>How your information is used</summary><p>Photos, messages and recordings are sent to AI services to analyze your room, answer questions, search products and generate edits or speech. These services include Gemini, Groq, Roboflow, Cloudflare and SerpApi; Amazon product images may be loaded from Amazon; Amazon Polly may be used for speech if configured. Some AI providers may use submitted information to improve their services. After signing in, room photographs, chat text, preferences and selected products are saved privately to your account; you can delete them in My designs. Temporary AI and voice artifacts may be cached for up to 24 hours. Use only non-sensitive images and recordings. Your consent applies to this browser session and can be withdrawn in Privacy settings. No purchases are made for you.</p></details>}
async function normalizePhoto(file){
 if(!file)throw Error("Choose a room photograph.");
 if(file.size>40*1024*1024)throw Error("Choose a photo smaller than 40 MB.");
 const url=URL.createObjectURL(file);
 try{
  const im=new Image();im.src=url;await im.decode();
  const longest=Math.max(im.naturalWidth,im.naturalHeight),shortest=Math.min(im.naturalWidth,im.naturalHeight);
  if(shortest<256||shortest/longest<0.2)throw Error("Choose a room photo with both sides at least 256 pixels and a normal aspect ratio.");
  if(["image/jpeg","image/png","image/webp"].includes(file.type)&&file.size<=10*1024*1024&&im.naturalWidth*im.naturalHeight<=25000000)return file;
  const scale=Math.min(1,1600/longest);
  const c=document.createElement("canvas");c.width=Math.max(1,Math.round(im.naturalWidth*scale));c.height=Math.max(1,Math.round(im.naturalHeight*scale));
  const ctx=c.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(im,0,0,c.width,c.height);
  const blob=await new Promise(resolve=>c.toBlob(resolve,"image/jpeg",0.9));
  if(!blob)throw Error("Could not prepare the photograph.");
  return new File([blob],"room.jpg",{type:"image/jpeg"});
 }catch(e){if(e.message?.startsWith("Choose a room photo"))throw e;throw Error("This photograph could not be opened. Try a JPEG, PNG or WebP image.")}finally{URL.revokeObjectURL(url)}
}
function readableError(message){
 const m=String(message||"");
 if(/quota|429|rate.limit|attempt limit|exhausted/i.test(m))return "The service is busy right now. Please try again in a moment.";
 if(/consent|permission|verified|configured|api.key|503|502|HTTP 5/i.test(m))return "This service is temporarily unavailable. Please try again later.";
 if(/failed to fetch|network|unexpected token/i.test(m))return "Unable to connect. Check your internet connection and try again.";
 return m||"Something went wrong. Please try again.";
}

async function api(path, form) {
  const res = await authFetch("/api/v1" + path, form ? {method:"POST",body:form} : undefined);
  const data = await res.json().catch(()=>({}));
  if (!res.ok) throw Object.assign(Error(res.status>=500?"This service is temporarily unavailable. Please try again.":typeof data.detail === "string" ? data.detail : data.message||"Unable to complete the request."),{status:res.status});
  return data;
}

// Prefer the script actually used in a reply; do not read Tamil with an English voice.
function scriptLanguage(text, fallback) {
  const scripts=[["ta",/[\u0B80-\u0BFF]/],["hi",/[\u0900-\u097F]/],["te",/[\u0C00-\u0C7F]/],["kn",/[\u0C80-\u0CFF]/],["ml",/[\u0D00-\u0D7F]/],["bn",/[\u0980-\u09FF]/]];
  return scripts.find(([,re])=>re.test(text))?.[0]||fallback;
}

function ReplyAudio({text,language,disabled,consented}) {
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[audio,setAudio]=useState(null);
  const player=useRef(null),active=useRef(true);
  const lang=scriptLanguage(text,language);
  useEffect(()=>{active.current=true;return()=>{active.current=false;player.current?.pause()};},[]);
  useEffect(()=>{if(audio&&player.current)player.current.play().catch(()=>{});},[audio]);
  useEffect(()=>{if(disabled)player.current?.pause();},[disabled]);
  useEffect(()=>{setAudio(null);setError("");},[text]);
  async function listen(){
    if(audio&&player.current){player.current.currentTime=0;await player.current.play().catch(()=>setError("Press play on the audio control."));return;}
    setBusy(true);setError("");
    try{
      const synth=window.speechSynthesis,locale=locales[lang]||"en-IN";
      const voice=synth?.getVoices().find(v=>v.localService&&v.lang.toLowerCase()===locale.toLowerCase())||
        synth?.getVoices().find(v=>v.localService&&v.lang.toLowerCase().split("-")[0]===locale.split("-")[0]);
      if(voice){const u=new SpeechSynthesisUtterance(text);u.voice=voice;u.lang=voice.lang;synth.cancel();synth.speak(u);return;}
      const status=await api("/voice/status");
      const provider=["en","hi"].includes(lang)&&status.polly?"polly":status.gemini?"gemini":status.espeak?"espeak":null;
      if(!provider)throw Error("Audio playback is not available for this language right now.");
      const external=provider!=="espeak";
      if(external&&!consented)throw Error("Please accept the privacy notice to listen.");
      const res=await authFetch("/api/v1/voice/synthesize",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text,language:lang,provider,consent:external,allow_live:external})});
      const d=await res.json();
      if(!res.ok||!d.audio_base64)throw Error(typeof d.detail==="string"?d.detail:"Speech unavailable. No automatic provider retry.");
      if(active.current)setAudio("data:"+d.mime_type+";base64,"+d.audio_base64);
    }catch(e){if(active.current)setError(readableError(e.message));}
    finally{if(active.current)setBusy(false);}
  }
  return <div className="reply-audio"><button type="button" className="text-button" disabled={disabled||busy} onClick={listen}><Icon name="sound" size={17}/>{busy?"Preparing audio…":(lang==="ta"?"கேட்க":"Listen")}</button>
    {audio&&<audio ref={player} controls src={audio}/>}
    {error&&<p role="alert" className="simple-meta">{error}</p>}</div>;
}

function editedPhoto(result) {
  const mime=result.output_mime;
  const ext={"image/png":"png","image/jpeg":"jpg","image/webp":"webp"}[mime];
  if(!ext||!result.output_base64)throw Error("The generated image is unavailable.");
  const bytes=Uint8Array.from(atob(result.output_base64),c=>c.charCodeAt(0));
  return new File([bytes],"edited_room."+ext,{type:mime});
}

export default function SimpleApp() {
  const {i18n} = useTranslation();
  const [account,setAccount]=useState(currentAccount),[historyOpen,setHistoryOpen]=useState(false),[expired,setExpired]=useState(false);
  const [prefs,setPrefs]=useState(defaultPrefs),[designId,setDesignId]=useState(""),[saveNotice,setSaveNotice]=useState(""),[original,setOriginal]=useState(null);
  const [voiceStatus,setVoiceStatus]=useState({}),[productSort,setProductSort]=useState("recommended");
  const newId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");

  useEffect(()=>{const logout=()=>{setExpired(true);setAccount("");newRoom();};window.addEventListener("studio-signed-out",logout);return()=>window.removeEventListener("studio-signed-out",logout);},[]);
  const [examples,setExamples]=useState([]), [examplesFailed,setExamplesFailed]=useState(false), [exampleId,setExampleId]=useState(""), [scene,setScene]=useState(null);
  const [photo,setPhoto]=useState(null),[sceneFile,setSceneFile]=useState(null),[roomPickerVersion,setRoomPickerVersion]=useState(0);
  const [recording,setRecording]=useState(false),[transcript,setTranscript]=useState("");
  const [live,setLive]=useState(hasConsent),[busy,setBusy]=useState(false),[error,setError]=useState(""),[step,setStep]=useState("");
  const [resolved,setResolved]=useState(null),[preview,setPreview]=useState(null);
  const [result,setResult]=useState(null);
  const roomInput=useRef(null),cameraInput=useRef(null),actionRef=useRef(null),chatPanel=useRef(null),chatLog=useRef(null),canvas=useRef(null),recorder=useRef(null),timer=useRef(null),stream=useRef(null);
  const busyRef=useRef(false),pendingRequest=useRef(null);
  const locked=busy||recording;
  const canRecord=Boolean(voiceStatus.groq&&navigator.mediaDevices?.getUserMedia&&window.MediaRecorder);
  const finished=resolved?.stage==="done"&&!!result;
  useEffect(()=>{if(chatLog.current)chatLog.current.scrollTop=chatLog.current.scrollHeight;},[resolved?.revision]);
  function enter(){try{sessionStorage.setItem(consentKey,"yes")}catch{}setLive(true);}
  function withdraw(){setDesignId("");setOriginal(null);setSaveNotice("");setHistoryOpen(false);window.speechSynthesis?.cancel();try{sessionStorage.removeItem(consentKey)}catch{}setLive(false);invalidate();setScene(null);setPhoto(null);setSceneFile(null);setExampleId("");setTranscript("");}
  function newRoom(){setDesignId("");setOriginal(null);setSaveNotice("");setHistoryOpen(false);window.speechSynthesis?.cancel();invalidate();setScene(null);setPhoto(null);setSceneFile(null);setExampleId("");setTranscript("");setRoomPickerVersion(v=>v+1);window.scrollTo({top:0,behavior:"smooth"});}
  async function pickPhoto(file){
    if(!file||!live||locked)return;
    await task("Preparing your photograph…",async()=>{
      const prepared=await normalizePhoto(file);
      invalidate();setScene(null);setExampleId("");setPhoto(prepared);setSceneFile(null);setTranscript("");
      setStep("Looking at your room…");
      await analyzePhoto(prepared);
    });
  }
  async function analyzePhoto(input){
    const f=new FormData();f.append("file",input);f.append("auto_discover","true");f.append("gemini_consent",String(live));
    const d=await api("/perception/segment",f);
    const file=new File([JSON.stringify(d)],"detected_scene.json",{type:"application/json"});
    const prep=new FormData();prep.append("file",input);prep.append("scene_file",file);
    const data=await api("/editor/prepare",prep);
    setPhoto(input);setSceneFile(file);setScene(data);setExampleId("");setOriginal(imageData(data.image_base64));setDesignId(newId());
  }
  function clearSelection(){setPreview(null);setResult(null);}
  function invalidate(){pendingRequest.current=null;setResolved(null);clearSelection();setError("");setStep("");}
  useEffect(()=>{
    if(!account){setExamples([]);setVoiceStatus({});return;}
    let active=true;
    api("/editor/examples").then(items=>{if(active){setExamples(items);setExamplesFailed(false)}}).catch(()=>{if(active)setExamplesFailed(true)});
    api("/voice/status").then(status=>{if(active)setVoiceStatus(status)}).catch(()=>{});
    return()=>{active=false};
  },[account]);
  // Language changes do not discard completed conversational decisions.
  useEffect(()=>()=>{clearTimeout(timer.current);stream.current?.getTracks().forEach(t=>t.stop());},[]);
  async function task(label,fn){
    if(busyRef.current)return;
    busyRef.current=true;setBusy(true);setError("");setStep(label);
    try{await fn();}
    catch(e){setError(readableError(e.message));}
    finally{busyRef.current=false;setBusy(false);setStep("");}
  }
  function sourceForm(){
    const f=new FormData();
    if(exampleId)f.append("example_id",exampleId);
    else{if(!photo||!sceneFile)throw Error("Choose the original photo and matching scene JSON.");f.append("file",photo);f.append("scene_file",sceneFile);}
    return f;
  }
  async function persist(d,id=designId,form=sourceForm(),copy=false){
    if(!account||!id||!d?.session_id)return;
    form.append("session_id",d.session_id);form.append("revision",String(d.revision));
    form.append("title", (prefs.mode==="winter"?"Winter · ":"")+ (examples.find(e=>e.id===exampleId)?.label||"My room"));
    form.append("preferences",JSON.stringify(prefs));
    if(copy)form.append("save_as_copy","true");
    setSaveNotice("");
    try{await studioApi("/designs/"+id,{method:"POST",body:form});setDesignId(id);setSaveNotice("");}
    catch(e){setSaveNotice(e.status===409?"Not saved. This design changed in another session. Save a copy to keep your work.":"Not saved. Please retry.");}
  }
  async function signOut(){
    if(busyRef.current)return;
    await task("Signing out...",async()=>{
      try{await studioApi("/logout",{method:"POST"});}finally{forgetAccount();setExpired(false);setAccount("");newRoom();}
    });
  }
  function applyPreferences(){
    reply(`Let's plan a ${prefs.mode==="winter"?"winter":"general"} room makeover. Theme: ${prefs.theme}; budget INR ${prefs.budget}; colours: ${prefs.palette}; priority: ${prefs.mode==="winter"?prefs.goal:"Appearance and comfort"}; scope: ${prefs.scope}. ${prefs.comfort||""} Assess my room and discuss practical options before searching or rendering.`);
  }
  async function resumeDesign(saved,version){
    await task("Opening saved room…",async()=>{
      const v=version||saved.current;
      const raw=Uint8Array.from(atob(v.image),c=>c.charCodeAt(0));
      const mime=version?.mime||(raw[0]===137?"image/png":raw[0]===82?"image/webp":"image/jpeg");
      const next=new File([raw],"saved_room."+ (mime==="image/png"?"png":mime==="image/webp"?"webp":"jpg"),{type:mime});
      let sf;
      if(version){
        const form=new FormData();form.append("file",next);form.append("auto_discover","true");form.append("gemini_consent",String(live));
        const d=await api("/perception/segment",form);
        sf=new File([JSON.stringify(d)],"saved_scene.json",{type:"application/json"});
      }else sf=new File([JSON.stringify(saved.current.scene)],"saved_scene.json",{type:"application/json"});
      const form=new FormData();form.append("file",next);form.append("scene_file",sf);
      const prepared=await api("/editor/prepare",form);
      form.append("version",version?.id||"current");
      const d=await studioApi("/designs/"+saved.id+"/resume",{method:"POST",body:form});
      setPhoto(next);setSceneFile(sf);setScene(prepared);setExampleId("");setResolved(d);setPreview(null);setResult(null);
      setOriginal(imageData(saved.original));setDesignId(saved.id);setPrefs({...defaultPrefs,...saved.preferences,weather:null});setHistoryOpen(false);setTranscript("");setSaveNotice("Saved design opened. New changes require confirmation.");
    });
  }
  async function sendChat(event,text=""){
    const f=sourceForm();
    f.append("event",event);f.append("text",text);f.append("language",i18n.language);
    f.append("consent",String(live));f.append("allow_live",String(live));f.append("studio_preferences",JSON.stringify(prefs));
    const fingerprint=JSON.stringify([resolved?.session_id,resolved?.revision,event,text,i18n.language,prefs]);
    const requestId=pendingRequest.current?.fingerprint===fingerprint?pendingRequest.current.id:newId();
    pendingRequest.current={fingerprint,id:requestId};f.append("request_id",requestId);
    if(resolved){f.append("session_id",resolved.session_id);f.append("revision",String(resolved.revision));}
    const d=await api("/voice/designer/chat",f);
    pendingRequest.current=null;setResolved(d);setPreview(d.stage==="done"?null:d.mask_png||null);
    setResult(d.result||null);
    const id=designId||newId();if(!designId)setDesignId(id);
    await persist(d,id);
    return d;
  }
  function restartChat(){
    setDesignId(newId());setSaveNotice("");
    window.speechSynthesis?.cancel();invalidate();setTranscript("");
    if(finished){setScene(null);setExampleId("");setPhoto(null);setSceneFile(null);setRoomPickerVersion(v=>v+1);}
  }
  async function continueEditing(){
    if(!finished||locked||!live)return;
    await task("Detecting objects in your edited room…",async()=>{
      const nextPhoto=editedPhoto(result);
      const form=new FormData();form.append("file",nextPhoto);form.append("auto_discover","true");form.append("gemini_consent","true");
      const detection=await api("/perception/segment",form);
      const nextSceneFile=new File([JSON.stringify(detection)],"edited_scene.json",{type:"application/json"});
      const prep=new FormData();prep.append("file",nextPhoto);prep.append("scene_file",nextSceneFile);
      const nextScene=await api("/editor/prepare",prep);
      prep.append("session_id",resolved.session_id);prep.append("revision",String(resolved.revision));prep.append("language",i18n.language);
      const d=await api("/voice/designer/continue",prep);
      // Commit only after both fresh detection and server validation succeed.
      setExampleId("");setPhoto(nextPhoto);setSceneFile(nextSceneFile);setScene(nextScene);
      setResolved(d);setPreview(null);setResult(null);setTranscript("");
      const saveForm=new FormData();saveForm.append("file",nextPhoto);saveForm.append("scene_file",nextSceneFile);await persist(d,designId,saveForm);
    });
  }
  async function loadRoom(id){
    invalidate();setScene(null);setExampleId("");setPhoto(null);setSceneFile(null);
    await task("Loading room...",async()=>{const d=await api("/editor/examples/"+id);setExampleId(id);setScene(d);setDesignId(newId());setOriginal(imageData(d.image_base64));});
  }
  async function detectCustom(){if(photo&&live&&!locked)await task("Looking at your room…",()=>analyzePhoto(photo));}
  useEffect(()=>{
    if(!scene||!canvas.current)return;
    const ctx=canvas.current.getContext("2d");
    ctx.clearRect(0,0,scene.width,scene.height);
    let active=true;
    if(preview){
      const im=new Image();
      im.onload=()=>{if(!active)return;ctx.drawImage(im,0,0,scene.width,scene.height);
        const pixels=ctx.getImageData(0,0,scene.width,scene.height);
        for(let i=0;i<pixels.data.length;i+=4){const a=pixels.data[i]>128?115:0;pixels.data[i]=20;pixels.data[i+1]=184;pixels.data[i+2]=166;pixels.data[i+3]=a;}
        ctx.putImageData(pixels,0,0);drawOptions();};
      im.src="data:image/png;base64,"+preview;
    }
    function drawOptions(){
      for(const opt of (resolved?.options||[])){
        const b=opt.bbox;ctx.strokeStyle="#14b8a6";ctx.lineWidth=3;ctx.strokeRect(b.x_min,b.y_min,b.x_max-b.x_min,b.y_max-b.y_min);
      }
    }
    if(!preview)drawOptions();
    return ()=>{active=false;};
  },[scene,resolved,preview]);
  function choose(id){if(id&&!locked)task("Selecting object...",()=>sendChat("object",id));}
  function onCanvas(e){
    if(locked||!resolved?.options?.length)return;
    const p=imagePoint(e.clientX,e.clientY,e.currentTarget.getBoundingClientRect(),scene.width,scene.height);
    if(!p)return;
    const hits=hitObjects(scene.objects,p.x,p.y);
    const opts=resolved.options.filter(o=>hits.some(h=>o.id===h.id));
    if(opts.length===1)choose(opts[0].id);
    else if(opts.length>1)setError("Several items overlap. Choose one from the list.");
  }
  async function startRec(){
    if(busyRef.current||!canRecord)return;
    busyRef.current=true;window.speechSynthesis?.cancel();setTranscript("");setBusy(true);
    try {
      if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error("Microphone recording needs HTTPS and a supported browser.");
      const s=await navigator.mediaDevices.getUserMedia({audio:true});stream.current=s;
      const r=new MediaRecorder(s);recorder.current=r;const chunks=[];
      r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
      r.onstop=async()=>{clearTimeout(timer.current);s.getTracks().forEach(t=>t.stop());setRecording(false);
        await transcribeAudio(new Blob(chunks,{type:r.mimeType}));};
      r.start();setRecording(true);timer.current=setTimeout(()=>{if(r.state==="recording")r.stop();},28000);
    }catch(e){stream.current?.getTracks().forEach(t=>t.stop());setError(readableError(e.message));}finally{busyRef.current=false;setBusy(false);}
  }
  async function transcribeAudio(blob){
    await task("Transcribing your reply…",async()=>{
      const wav=await toWav(blob);
      const f=new FormData();f.append("file",wav,"speech.wav");
      const preferred=i18n.language;
      // A selected regional language helps Whisper retain the native script;
      // English and mixed-language modes still auto-detect spoken language.
      f.append("language",["ta","hi","te","kn","ml","bn"].includes(preferred)?preferred:"auto");
      f.append("consent",String(live));f.append("allow_live",String(live));
      const d=await api("/voice/transcribe",f);
      setTranscript(d.text);
      const codes={tamil:"ta",hindi:"hi",telugu:"te",kannada:"kn",malayalam:"ml",bengali:"bn",english:"en",ta:"ta",hi:"hi",te:"te",kn:"kn",ml:"ml",bn:"bn",en:"en"};
      const detected=scriptLanguage(d.text,codes[String(d.detected_language).toLowerCase()]||preferred);
      if(!["tanglish","hinglish"].includes(preferred)&&detected!==preferred)await i18n.changeLanguage(detected);
    });
  }
  async function reply(text=transcript){
    if(!live||!scene||finished||!text.trim()||locked)return;
    await task("Understanding your reply...",async()=>{await sendChat("message",text.trim());setTranscript("");});
  }
  function search(){task("Finding suitable products…",()=>sendChat("search"));}
  function selectProduct(target,id){task("Checking selected listing...",()=>sendChat("product",target+"|"+id));}
  function render(){task("Creating your new room…",()=>sendChat("render"));}
  const edits=resolved?.edits||[];
  const products=resolved?.products||{};
  const chosen=resolved?.chosen||{};
  const sortedProducts=target=>{const list=[...(products[target]||[])];if(productSort==="price")list.sort((a,b)=>a.price_inr-b.price_inr);if(productSort==="rating")list.sort((a,b)=>(b.rating||0)-(a.rating||0));return list;};
  const needed=edits.filter(e=>e.action==="replace");
  const total=Object.entries(chosen).reduce((sum,[id,asin])=>sum+(products[id]?.find(p=>p.asin===asin)?.price_inr||0),0);
  const stage=resolved?.stage;
  useEffect(()=>{
    if(["review","products","product_review","done"].includes(stage)&&window.matchMedia("(max-width: 820px)").matches)
      actionRef.current?.scrollIntoView({behavior:"smooth",block:"start"});
  },[stage]);
  if(!live)return <main className="welcome">
    <div className="welcome-copy">
      <div className="welcome-brand"><Logo large/><p className="tagline">Your interior companion</p></div>
      <h1>Make room for<br/><em>a home you love.</em></h1>
      <p className="welcome-description">Imagine a new look for your space. Talk through ideas, find furniture you love, and see the changes in your own room.</p>
      <button className="btn-primary welcome-cta" onClick={enter}>Start designing <Icon name="arrow"/></button>
      <p className="simple-meta">By continuing, you agree to AI processing of your room photos and messages.</p><PrivacyNote/>
      <div className="welcome-language"><LanguagePicker/></div>
    </div>
    <div className="welcome-visual"><img src={bedroom} alt="A thoughtfully furnished bedroom"/></div>
  </main>;
  if(!account)return <AccountGate onLogin={email=>{setExpired(false);setAccount(email)}} expired={expired} logo={<Logo large/>}/>;
  return <div className="studio">
    <header className="studio-header"><div className="header-inner">
      <button type="button" className="home-brand" onClick={newRoom} disabled={locked} aria-label="RoomIQ home"><Logo/></button>
      <div className="header-actions"><fieldset disabled={locked}><LanguagePicker/></fieldset>{scene&&<button className="btn-secondary new-room" aria-label="New room" onClick={newRoom} disabled={locked}><Icon name="plus" size={17}/><span>New room</span></button>}</div>
    </div></header>
    <nav className="studio-nav" aria-label="Your account"><button className="text-button" aria-current={!historyOpen?"page":undefined} disabled={locked} onClick={()=>setHistoryOpen(false)}>Studio</button><button className="text-button" aria-current={historyOpen?"page":undefined} disabled={locked} onClick={()=>setHistoryOpen(true)}>My designs</button><span className="nav-spacer"/><button className="text-button" disabled={locked} onClick={signOut}>Sign out</button></nav>
    <main className="studio-main">
      {error&&<div className="simple-error" role="alert">{error}<button type="button" onClick={()=>setError("")} aria-label="Dismiss message">×</button></div>}
      {historyOpen?<SavedDesigns onClose={()=>setHistoryOpen(false)} onResume={resumeDesign} onNew={newRoom} resuming={busy}/>:!scene?<section className="room-entry">
        <div className="entry-heading"><h1>Let's start with your room.</h1><p>Take a photo, upload one, or explore an example.</p></div>
        <div className="upload-card"><div className="upload-illustration"><img src={living} alt="A living room ready to redesign"/></div>
          <div className="upload-copy"><h2>Add a room photo</h2><p>Use a well-lit photo that shows the room and the furniture you want to change.</p>
            <input ref={roomInput} key={"upload"+roomPickerVersion} type="file" accept="image/*" className="hidden-input" aria-label="Choose room photo" disabled={busy} onChange={e=>{const f=e.target.files?.[0];e.target.value="";pickPhoto(f)}}/>
            <input ref={cameraInput} key={"camera"+roomPickerVersion} type="file" accept="image/*" capture="environment" className="hidden-input" aria-label="Take room photo" disabled={busy} onChange={e=>{const f=e.target.files?.[0];e.target.value="";pickPhoto(f)}}/>
            <div className="photo-actions"><button className="btn-primary" disabled={locked} onClick={()=>cameraInput.current?.click()}><Icon name="camera"/>Take photo</button><button className="btn-secondary" disabled={locked} onClick={()=>roomInput.current?.click()}><Icon name="upload"/>Upload photo</button></div>
            {busy&&<p className="work-status" role="status"><span className="spinner"/>{step}</p>}
            {!busy&&photo&&!scene&&<button className="text-button" onClick={detectCustom}>Try analyzing this photo again <Icon name="arrow" size={16}/></button>}
          </div>
        </div>
        {examplesFailed&&<button className="text-button" disabled={locked} onClick={()=>task("Loading examples...",async()=>{setExamples(await api("/editor/examples"));setExamplesFailed(false)})}>Retry loading sample rooms</button>}
        {examples.length>0&&<section className="examples"><h2>Explore a sample room</h2><div className="example-grid">{examples.map(e=><button className="example-card" key={e.id} disabled={locked} onClick={()=>loadRoom(e.id)}><img src={photos[e.id]||living} alt=""/><span>{e.label}<Icon name="arrow" size={19}/></span></button>)}</div></section>}
      </section>:<>
        <div className="workspace-title"><h1>Design studio</h1><button className="text-button jump-chat" onClick={()=>chatPanel.current?.scrollIntoView({behavior:"smooth"})}><Icon name="chat"/>Go to chat</button></div>
        <div className="workspace">
          <div className="visual-column">
            {!finished&&<section className="panel room-panel">
              <div className="panel-heading"><h2>Room photo</h2><button className="text-button" disabled={locked} onClick={newRoom}>Change photo</button></div>
              <div className="simple-stage"><img src={"data:image/jpeg;base64,"+scene.image_base64} alt="Current room"/><canvas ref={canvas} width={scene.width} height={scene.height} onClick={onCanvas} aria-label="Highlighted objects in your room"/></div>
              {resolved?.options?.length>0&&<div className="room-options"><p>Which item did you mean? Tap a highlighted object or choose below.</p><div className="simple-pills">{resolved.options.map((o,i)=><button key={o.id} className="pill" disabled={locked} onClick={()=>choose(o.id)}>{o.category} {i+1}</button>)}</div></div>}
              {preview&&!resolved?.options?.length&&<p className="simple-meta">Highlighted areas show what will change.</p>}
              {resolved?.keep_ids?.length>0&&<p className="simple-meta">Keeping: {resolved.keep_ids.map(id=>scene.objects.find(o=>o.id===id)?.category||"selected item").join(", ")}</p>}
            </section>}
            {!finished&&<PreferencePanel value={prefs} onChange={setPrefs} disabled={locked} onApply={applyPreferences}/>}
            {result&&<section className="panel result-panel" ref={actionRef}><div className="panel-heading"><h2>Your new look</h2><a className="text-button" download={"redesigned-room."+({"image/jpeg":"jpg","image/png":"png","image/webp":"webp"}[result.output_mime]||"png")} href={"data:"+result.output_mime+";base64,"+result.output_base64}><Icon name="download" size={17}/>Save image</a></div>
              <CompareView before={original||imageData(scene.image_base64)} after={imageData(result.output_base64,result.output_mime)}/>
              <p className="simple-meta">AI preview. Nearby details and physical fit may vary.</p>
              {result.products?.length>0&&<div className="shopping-list"><h3>Your shopping list</h3>{result.products.map(p=><div className="shopping-line" key={p.target_id}><a href={p.url} target="_blank" rel="noreferrer">{p.title}</a><b>₹{p.price_inr.toLocaleString("en-IN")}</b></div>)}<p className="budget-line">Selected total <b>₹{result.products.reduce((a,p)=>a+p.price_inr,0).toLocaleString("en-IN")}</b></p></div>}
              {finished&&<div className="next-actions"><button className="btn-primary" disabled={locked} onClick={continueEditing}>Continue with this room <Icon name="arrow"/></button><button className="btn-secondary" disabled={locked} onClick={newRoom}>Start new chat</button><button className="text-button" disabled={locked} onClick={()=>setHistoryOpen(true)}>View saved versions</button></div>}
            </section>}
            {!finished&&edits.length>0&&<section className="panel plan-panel" ref={stage==="review"?actionRef:null}><h2>Your design plan</h2>
              {edits.map(e=><div className="plan-summary" key={e.target_id}><div><small>Change</small><strong>{e.label}</strong><span>{e.action==="remove"?"Remove":"Replace with "+(e.category||"a new item")}</span></div>{e.preferences&&<div><small>Style</small><span>{e.preferences}</span></div>}{e.budget&&<div><small>Budget</small><strong>₹{e.budget.toLocaleString("en-IN")}</strong></div>}</div>)}
              {resolved.total_budget!=null&&<p className="budget-line">Total budget <strong>₹{resolved.total_budget.toLocaleString("en-IN")}</strong></p>}
              {stage==="review"&&preview&&(needed.length?<button className="btn-primary" disabled={locked} onClick={search}>Find matching products <Icon name="arrow"/></button>:<button className="btn-primary" disabled={locked} onClick={render}>Preview these changes <Icon name="arrow"/></button>)}
            </section>}
            {!finished&&Object.keys(products).length>0&&<section className="panel products-panel" ref={["products","product_review"].includes(stage)?actionRef:null}><h2>Matching products</h2><p className="simple-meta">Compare matching products by price and rating, or ask for alternatives in the chat.</p>
              <label className="product-sort">Sort alternatives<select value={productSort} onChange={e=>setProductSort(e.target.value)}><option value="recommended">Recommended</option><option value="price">Lowest price first</option><option value="rating">Highest rating first</option></select></label>
              {needed.map(e=><div key={e.target_id}><h3>{e.category||e.label}</h3>{!products[e.target_id]?.length&&<p>No matching products. Try a different style or budget in the chat.</p>}
                <div className="chat-products">{sortedProducts(e.target_id).map(p=><article className={"chat-product "+(chosen[e.target_id]===p.asin?"chosen":"")} key={p.asin}>
                  {p.image_url&&<img src={p.image_url} alt={p.title} loading="lazy" referrerPolicy="no-referrer" onError={e=>{e.currentTarget.hidden=true}}/>}
                  <div className="chat-product-info"><strong>{p.title}</strong><b>₹{p.price_inr.toLocaleString("en-IN")}</b>{p.rating!=null&&<small>★ {p.rating} / 5</small>}
                    <a href={p.url} target="_blank" rel="noreferrer">View on Amazon ↗</a><button className={chosen[e.target_id]===p.asin?"btn-primary":"btn-secondary"} disabled={locked||!["products","product_review"].includes(stage)} onClick={()=>selectProduct(e.target_id,p.asin)}>{chosen[e.target_id]===p.asin?<><Icon name="check" size={17}/>Selected</>:"Choose product"}</button>
                  </div></article>)}</div></div>)}
              {stage==="product_review"&&<div className="next-actions"><h3>Ready to see your room?</h3>{needed.map(e=><p key={e.target_id}>{products[e.target_id]?.find(p=>p.asin===chosen[e.target_id])?.title}</p>)}<p className="budget-line">Selected total <strong>₹{total.toLocaleString("en-IN")}</strong></p><button className="btn-primary" disabled={locked} onClick={render}>Create room preview <Icon name="arrow"/></button></div>}
            </section>}
          </div>
          <section ref={chatPanel} className="panel chat-card">
            <div className="panel-heading"><div><h2>Design assistant</h2></div><button className="text-button" disabled={locked||!resolved} onClick={restartChat}>New chat</button></div>
            <div ref={chatLog} className="chat-log" role="log" aria-live="polite">
              {!resolved&&<div className="chat-message assistant"><p>Welcome! How would you like your room to feel? Tell me what you want to change, or ask for ideas.</p></div>}
              {resolved?.messages.map((m,i)=><div key={i+":"+m.role+":"+m.text} className={"chat-message "+m.role}><span className="message-author">{m.role==="user"?"You":"Design assistant"}</span><p>{m.text}</p>{m.role==="assistant"&&<ReplyAudio text={m.text} language={i18n.language} disabled={locked} consented={live}/>}</div>)}
            </div>
            {!resolved&&<div className="simple-pills suggestions">{["Suggest a theme","Make it more modern","Affordable upgrades"].map(t=><button key={t} className="pill" disabled={locked} onClick={()=>reply(t)}>{t}</button>)}</div>}
            {!finished&&resolved?.suggestions?.length>0&&<div className="simple-pills suggestions">{resolved.suggestions.map((t,i)=><button className="pill" key={i} disabled={locked} onClick={()=>reply(t)}>{t}</button>)}</div>}
            {busy&&<p className="work-status" role="status"><span className="spinner"/>{step||"Working…"}</p>}
            {!finished&&<div className="chat-composer"><label className="sr-only" htmlFor="room-message">Message</label><textarea id="room-message" value={transcript} maxLength={2000} rows={2} disabled={locked} onChange={e=>setTranscript(e.target.value)} placeholder="What would you like to change?" onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing&&!locked&&transcript.trim()){e.preventDefault();reply();}}}/>
              <div className="composer-actions">{canRecord&&<button className={recording?"btn-record recording":"btn-record"} disabled={busy} aria-label={recording?"Stop recording":"Record voice"} onClick={recording?()=>{if(recorder.current?.state==="recording")recorder.current.stop()}:startRec}><Icon name={recording?"stop":"mic"}/>{recording?"Stop":"Record"}</button>}
                <button className="btn-primary send-button" disabled={locked||!transcript.trim()} onClick={()=>reply()}>Send <Icon name="send" size={17}/></button></div>
              {recording&&<p className="simple-meta">Recording… tap Stop to transcribe.</p>}
            </div>}
            {finished&&<p className="simple-meta">Your preview is ready. Choose what to do next in your room preview.</p>}
            {saveNotice&&<div className="save-notice" role="status">{saveNotice}{saveNotice.startsWith("Not saved")&&resolved&&<button className="text-button" disabled={locked} onClick={()=>task("Saving design...",()=>persist(resolved))}>Retry save</button>}{saveNotice.includes("another session")&&resolved&&<button className="text-button" disabled={locked} onClick={()=>task("Saving a copy...",()=>persist(resolved,newId(),sourceForm(),true))}>Save a copy</button>}</div>}
          </section>
        </div>
      </>}
    </main>
    <footer className="studio-footer"><button type="button" className="text-button" disabled={locked} onClick={withdraw}>Privacy settings</button></footer>
  </div>;
}
