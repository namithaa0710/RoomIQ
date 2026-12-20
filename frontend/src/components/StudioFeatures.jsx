import {useState, useEffect} from "react";

const tokenKey="roomiq-studio-token",emailKey="roomiq-studio-email";
export const currentAccount=()=>{try{return sessionStorage.getItem(tokenKey)?sessionStorage.getItem(emailKey)||"My account":""}catch{return ""}};
export function forgetAccount(){try{sessionStorage.removeItem(tokenKey);sessionStorage.removeItem(emailKey)}catch{}}
export async function authFetch(url,opts={}){
 const token=sessionStorage.getItem(tokenKey);
 const headers=new Headers(opts.headers||{});
 if(token)headers.set("Authorization","Bearer "+token);
 const controller=new AbortController();
 const timeout=setTimeout(()=>controller.abort(),330000);
 try{
  const response=await fetch(url,{...opts,headers,signal:controller.signal});
  if(token&&sessionStorage.getItem(tokenKey)!==token)throw Error("Your session changed. Sign in again.");
  if(response.status===401 && token && !url.includes("/auth/")){
   forgetAccount();window.dispatchEvent(new Event("studio-signed-out"));
  }
  return response;
 }catch(e){
  if(e.name==="AbortError")throw Error("The request took too long. Try again.");
  throw e;
 }finally{clearTimeout(timeout)}
}
export async function studioApi(path,opts={}){
 const r=await authFetch("/api/v1/studio"+path,opts);
 const d=await r.json().catch(()=>({}));
 if(!r.ok)throw Object.assign(Error(r.status>=500&&!(path.startsWith("/auth/")&&typeof d.detail==="string")?"This service is temporarily unavailable. Please try again.":typeof d.detail==="string"?d.detail:d.message||"Unable to complete that request."),{status:r.status});
 return d;
}
export function AccountGate({onLogin,logo,expired=false}){
 const [mode,setMode]=useState("login"),[name,setName]=useState(""),[email,setEmail]=useState("");
 const [password,setPassword]=useState(""),[confirmPassword,setConfirmPassword]=useState("");
 const [code,setCode]=useState(""),[challengeId,setChallengeId]=useState(""),[resetToken,setResetToken]=useState("");
 const [config,setConfig]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(""),[info,setInfo]=useState("");
 const [resendAt,setResendAt]=useState(0),[seconds,setSeconds]=useState(0);
 const verification=mode==="register_otp"||mode==="reset_otp";
 const needsPassword=mode==="login"||mode==="register"||mode==="reset_password";
 const needsConfirmation=mode==="register"||mode==="reset_password";
 const purpose=mode==="reset_otp"?"reset":"register";
 async function loadConfig(){
  setError("");
  try{setConfig(await studioApi("/config"))}
  catch{setError("Sign-in is temporarily unavailable. Please try again.")}
 }
 useEffect(()=>{loadConfig()},[]);
 useEffect(()=>{
  if(!verification)return;
  const tick=()=>setSeconds(Math.max(0,Math.ceil((resendAt-Date.now())/1000)));
  tick();const interval=setInterval(tick,1000);return()=>clearInterval(interval);
 },[verification,resendAt]);
 function changeMode(next){
  setMode(next);setCode("");setChallengeId("");setResetToken("");setPassword("");setConfirmPassword("");
  setError("");setInfo("");setResendAt(0);setSeconds(0);
 }
 async function request(action){
  if(busy)return;
  if(["register","reset_password"].includes(action)&&password!==confirmPassword){
   setError("Passwords do not match.");return
  }
  setBusy(true);setError("");setInfo("");
  try{
   const payload={email};
   if(action==="login")Object.assign(payload,{password});
   if(action==="register")Object.assign(payload,{name,password,confirm_password:confirmPassword});
   if(action==="verify_otp")Object.assign(payload,{password,code,challenge_id:challengeId});
   if(action==="resend_otp")Object.assign(payload,{purpose,challenge_id:challengeId});
   if(action==="verify_reset")Object.assign(payload,{code,challenge_id:challengeId});
   if(action==="reset_password")Object.assign(payload,{password,confirm_password:confirmPassword,reset_token:resetToken});
   const d=await studioApi("/auth/"+action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
   if(d.otp_required){
    setChallengeId(d.challenge_id);setCode("");
    setMode(action==="forgot_password"||purpose==="reset"?"reset_otp":"register_otp");
    setResendAt(Date.now()+(d.resend_after||60)*1000);
    if(action==="resend_otp")setInfo("A new code has been requested.");
    return
   }
   if(d.reset_verified){
    setResetToken(d.reset_token);setCode("");setPassword("");setConfirmPassword("");setMode("reset_password");return
   }
   if(d.password_reset){
    forgetAccount();changeMode("login");setInfo("Password updated. Sign in with your new password.");return
   }
   if(!d.token||!d.email)throw Error("Unable to sign in. Please try again.");
   sessionStorage.setItem(tokenKey,d.token);sessionStorage.setItem(emailKey,d.email);onLogin(d.email);
  }catch(e){setError(e.message)}finally{setBusy(false)}
 }
 const title={
  login:"Welcome back",register:"Create your account",forgot:"Forgot password?",
  register_otp:"Verify your email",reset_otp:"Check your email",reset_password:"Choose a new password"
 }[mode];
 const subtitle=verification?(purpose==="reset"?"If this email is registered, a verification code has been sent.":"Enter the six-digit verification code sent to "+email+"."):
  mode==="forgot"?"Enter your registered email to reset your password.":mode==="reset_password"?"Choose a password with at least eight characters.":"Use your email to access your private design studio.";
 const action={login:"login",register:"register",forgot:"forgot_password",register_otp:"verify_otp",reset_otp:"verify_reset",reset_password:"reset_password"}[mode];
 const label={login:"Sign in",register:"Create account",forgot:"Send verification code",register_otp:"Verify & create account",reset_otp:"Verify code",reset_password:"Reset password"}[mode];
 return <main className="account-page"><section className="panel account-card">{logo}<h1>{title}</h1><p>{subtitle}</p>
 {expired&&mode==="login"&&<p className="simple-meta" role="status">Your session expired. Sign in to continue.</p>}
 <form className="studio-form" onSubmit={e=>{e.preventDefault();request(action)}}>
 {mode==="register"&&<label>Full name<input type="text" autoComplete="name" value={name} onChange={e=>setName(e.target.value)} maxLength={100} required disabled={busy}/></label>}
 {["login","register","forgot"].includes(mode)&&<label>Email<input type="email" autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} maxLength={254} required disabled={busy}/></label>}
 {needsPassword&&<label>{mode==="reset_password"?"New password":"Password"}<input type="password" autoComplete={mode==="login"?"current-password":"new-password"} value={password} onChange={e=>setPassword(e.target.value)} minLength={mode==="login"?undefined:8} maxLength={128} required disabled={busy}/></label>}
 {needsConfirmation&&<label>Confirm password<input type="password" autoComplete="new-password" value={confirmPassword} onChange={e=>setConfirmPassword(e.target.value)} minLength={8} maxLength={128} required disabled={busy}/></label>}
 {verification&&<label>Verification code<input type="password" className="otp-input" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={e=>setCode(e.target.value.replace(/[^0-9]/g,""))} required disabled={busy} autoFocus/></label>}
 <button className="btn-primary" disabled={busy||!config}>{busy?"Please wait...":label}</button>
 </form>
 {info&&<p className="simple-meta" role="status">{info}</p>}{error&&<p className="simple-error" role="alert">{error}</p>}
 {!config&&<button type="button" className="btn-secondary" disabled={busy} onClick={loadConfig}>Try again</button>}
 {config?.email_ready===false&&["register","forgot"].includes(mode)&&<p className="simple-meta" role="status">Email delivery is currently unavailable.</p>}
 {verification&&<button type="button" className="text-button" disabled={busy||seconds>0} onClick={()=>request("resend_otp")}>{seconds>0?`Resend code in ${seconds}s`:"Resend code"}</button>}
 {mode==="login"&&<><button type="button" className="text-button" disabled={busy} onClick={()=>changeMode("forgot")}>Forgot password?</button><button type="button" className="text-button" disabled={busy} onClick={()=>changeMode("register")}>Create an account</button></>}
 {mode!=="login"&&<button type="button" className="text-button" disabled={busy} onClick={()=>changeMode("login")}>Back to sign in</button>}
 </section></main>
}
export const defaultPrefs={mode:"everyday",theme:"Let AI decide",budget:5000,palette:"Let AI decide",goal:"Comfort and appearance",scope:"Replace selected items only",comfort:"",weather:null};
const THEMES=["Cozy Winter","Scandinavian","Modern Luxury","Festive","Traditional Indian","Minimalist","Let AI decide"];
const PALETTES=["Warm neutrals","Festive","Cool modern","Earthy","Let AI decide"];
const GOALS=["Maximum warmth","Comfort and appearance","Energy-conscious makeover","Festive appearance"];
export function PreferencePanel({value,onChange,disabled,onApply}){
 const set=(k,v)=>onChange({...value,[k]:v});
 const choices=(label,key,vals)=><fieldset disabled={disabled} className="pref-group"><legend>{label}</legend><div className="simple-pills">{vals.map(v=><button key={v} type="button" aria-pressed={value[key]===v} className={"pill "+(value[key]===v?"active-pref":"")} onClick={()=>set(key,v)}>{v}</button>)}</div></fieldset>;
 return <section className="panel preferences-panel">
 <div className="panel-heading"><h2>Design preferences</h2></div>
 <div className="mode-switch">{[["winter","❄ Winter makeover"],["everyday","Everyday makeover"]].map(([id,label])=><button key={id} type="button" className={value.mode===id?"btn-primary":"btn-secondary"} aria-pressed={value.mode===id} disabled={disabled} onClick={()=>onChange({...value,mode:id})}>{label}</button>)}</div>
 <details><summary>Customize your makeover</summary>
 {choices("Preferred theme","theme",THEMES)}
 <label className="pref-budget">Maximum budget (INR)<input type="number" min="1" step="1" inputMode="numeric" value={value.budget||""} disabled={disabled} onChange={e=>set("budget",Number(e.target.value))}/></label>
 {choices("Colour palette","palette",PALETTES)}
 {value.mode==="winter"&&choices("What matters most?","goal",GOALS)}
 {choices("Redesign scope","scope",["Replace selected items only","Suggest changes throughout the room"])}
 {value.mode==="winter"&&<div className="weather-panel">
 <label>How does your room feel?<input value={value.comfort} maxLength={160} placeholder="e.g. cold floor at night" disabled={disabled} onChange={e=>set("comfort",e.target.value)}/></label>
 </div>}
 <button type="button" className="btn-primary" disabled={disabled||!Number.isSafeInteger(value.budget)||value.budget<1||value.budget>10000000} onClick={onApply}>Discuss my preferences</button>
 </details>
 </section>
}
export function CompareView({before,after}){
 const [split,setSplit]=useState(50),[ratio,setRatio]=useState("4 / 3");
 if(!before||!after)return null;
 return <div className="compare-wrap"><div className="compare-photo" style={{aspectRatio:ratio}}><img src={after} alt="Redesigned room" onLoad={e=>setRatio(e.currentTarget.naturalWidth+" / "+e.currentTarget.naturalHeight)}/><img className="compare-original" src={before} alt="Original room" style={{clipPath:`inset(0 ${100-split}% 0 0)`}}/><span className="compare-label compare-left">Before</span><span className="compare-label compare-right">After</span><div className="compare-line" style={{left:split+"%"}}><span>↔</span></div><input aria-label="Drag to compare before and after" type="range" min="0" max="100" value={split} onChange={e=>setSplit(Number(e.target.value))}/></div><div className="range-labels"><span>Drag to compare</span><span>{split}% original</span></div></div>
}
export const imageData=(base64,mime)=>"data:"+(mime||(base64.startsWith("iVBOR")?"image/png":base64.startsWith("UklG")?"image/webp":"image/jpeg"))+";base64,"+base64;
export function SavedDesigns({onClose,onResume,onNew,resuming=false}){
 const [items,setItems]=useState([]),[data,setData]=useState(null),[index,setIndex]=useState(0),[busy,setBusy]=useState(true),[error,setError]=useState(""),[confirmDelete,setConfirmDelete]=useState(false);
 async function list(){setBusy(true);setError("");try{setItems(await studioApi("/designs"));setData(null)}catch(e){setError(e.message)}finally{setBusy(false)}}
 useEffect(()=>{list()},[]);
 async function open(id){setBusy(true);setError("");setConfirmDelete(false);try{const d=await studioApi("/designs/"+id);setData(d);setIndex(Math.max(0,d.versions.length-1))}catch(e){setError(e.message)}finally{setBusy(false)}}
 async function remove(){setBusy(true);try{await studioApi("/designs/"+data.id,{method:"DELETE"});await list()}catch(e){setError(e.message)}finally{setBusy(false);setConfirmDelete(false)}}
 const v=data?.versions[index];
 const products=v?.products||data?.selected||[];
 return <section className="panel history-panel"><div className="panel-heading"><h1>My designs</h1><button className="text-button" disabled={resuming} onClick={onClose}>Back to studio</button></div>
 {error&&<p className="simple-error" role="alert">{error}</p>}{busy&&<p role="status">Loading your designs…</p>}
 {!data&&!busy&&error&&<button className="btn-secondary" onClick={list}>Retry loading designs</button>}
 {!data&&!busy&&!error&&<>{items.length===0?<p>Your saved rooms will appear here once you start a conversation.</p>:<div className="history-grid">{items.map(i=><button key={i.id} className="history-item" onClick={()=>open(i.id)}><strong>{i.title}</strong><span>{new Date(i.updated*1000).toLocaleString()}</span><span>Open design →</span></button>)}</div>}<button className="btn-primary" onClick={onNew}>Start a new design</button></>}
 {data&&<><button className="text-button" disabled={busy||resuming} onClick={list}>← All designs</button><h2>{data.title}</h2>
 {v?<><CompareView before={imageData(data.original)} after={imageData(v.image,v.mime)}/><div className="history-versions"><button className="btn-secondary" disabled={index===0} onClick={()=>setIndex(v=>v-1)}>Previous version</button><span>Version {index+1} of {data.versions.length}</span><button className="btn-secondary" disabled={index===data.versions.length-1} onClick={()=>setIndex(v=>v+1)}>Next version</button></div><button className="btn-primary" disabled={busy||resuming} onClick={()=>onResume(data,v)}>Continue from this version</button></>:<img className="simple-output" src={imageData(data.current.image)} alt="Saved room"/>}
 <button className="btn-secondary" disabled={busy||resuming} onClick={()=>onResume(data,data.versions.find(v=>v.id===data.latest_render)||null)}>Continue saved conversation</button>
 {products.length>0&&<div className="shopping-list"><h3>Saved shopping list</h3>{products.map((p,i)=><div key={i} className="shopping-line"><a href={p.url} target="_blank" rel="noreferrer">{p.title}</a><strong>₹{Number(p.price_inr).toLocaleString("en-IN")}</strong></div>)}<p>Total ₹{products.reduce((a,p)=>a+Number(p.price_inr||0),0).toLocaleString("en-IN")}</p></div>}
 <details><summary>Conversation history</summary><div className="chat-log">{(v?.messages||data.messages||[]).map((m,i)=><div key={i} className={"chat-message "+m.role}><small>{m.role==="user"?"You":"Design assistant"}</small><p>{m.text}</p></div>)}</div></details>
 {confirmDelete?<div className="simple-pills"><button className="btn-secondary" disabled={busy||resuming} onClick={remove}>Yes, delete this design</button><button className="btn-secondary" onClick={()=>setConfirmDelete(false)}>Cancel</button></div>:<button className="text-button" disabled={busy||resuming} onClick={()=>setConfirmDelete(true)}>Delete saved design</button>}
 </>}
 </section>
}
