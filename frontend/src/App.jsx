import { useEffect, useState } from "react";
import * as THREE from "three";
import logo from "./assets/roomiq-logo.webp";
import {useTranslation} from "react-i18next";
import {LanguagePicker,VoiceHistory} from "./components/VoiceControls.jsx";
import DesignTester from "./components/DesignTester.jsx";
import ConsentNotice from "./components/ConsentNotice.jsx";
import RoomEditor from "./components/RoomEditor.jsx";
import SegmentationTester from "./components/SegmentationTester.jsx";
import DIYTester from "./components/DIYTester.jsx";
import ShoppingPreviewTester from "./components/ShoppingPreviewTester.jsx";

export default function App() {
  const {t,i18n}=useTranslation();
  const [health, setHealth] = useState(null);
  const [error, setError] = useState("");
  const [consentAck, setConsentAck] = useState(false);
  const [example,setExample]=useState(null),[spatial,setSpatial]=useState(null);
  useEffect(()=>{
    setSpatial(null);
    if(!example)return;
    const ctl=new AbortController();let active=true;
    fetch("/api/v1/editor/examples/"+example+"/spatial",{signal:ctl.signal})
      .then(r=>r.ok?r.json():null).then(d=>{if(active)setSpatial(d)}).catch(()=>{});
    return()=>{active=false;ctl.abort()};
  },[example]);

  useEffect(() => {
    fetch("/api/v1/health")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then(setHealth)
      .catch((err) => setError(err.message));
  }, []);

  return (
    <main className="container">
      <header className="hero">
        <img src={logo} alt="RoomIQ" style={{display:"block",width:"170px",height:"65px",objectFit:"cover",mixBlendMode:"multiply"}}/><a href="/">Open design studio</a>
        <LanguagePicker/>
        <p className="subtitle">
          Sustainable, Multilingual Agentic AI Interior Designer (Cloud-First)
        </p>
        <span className="badge">Interactive room editor · Three.js r{THREE.REVISION}</span>
      </header>

      <ConsentNotice acknowledged={consentAck} onAcknowledge={setConsentAck} />

      <section className="card">
        <h2>{t("backend")}</h2>
        {error && (
          <p className="status-warn">
            Backend not reachable ({error}). Start FastAPI on port 8000 to inspect live status.
          </p>
        )}
        {health && (
          <div className="status-grid">
            <div>
              <strong>Status:</strong> {health.status}
            </div>
            <div>
              <strong>Environment:</strong> {health.environment}
            </div>
            <div>
              <strong>Strict Free-Tier Only:</strong>{" "}
              {health.strict_free_tier_only ? "Enabled" : "Disabled"}
            </div>
            <div>
              <strong>Roboflow Configured:</strong>{" "}
              {health.providers_configured?.roboflow ? "Yes" : "No"}
            </div>
          </div>
        )}
      </section>

      <RoomEditor language={i18n.language} onExampleChange={setExample}/>
      <section aria-label={t("assistant")}>
        <DesignTester key={example||"manual"} spatialResult={spatial}/>
      </section>
      <section className="card"><DIYTester key={example||"manual"} spatialResult={spatial}/></section>
      <VoiceHistory/>
      <details><summary>{t("advanced")} · segmentation / replacement</summary>
      <SegmentationTester />
      </details>
      <details><summary>{t("advanced")} · shopping preview</summary>
      <ShoppingPreviewTester />
      </details>
    </main>
  );
}
