import "./i18n.js";
import { StrictMode, Component } from "react";
import { createRoot } from "react-dom/client";
import SimpleApp from "./SimpleApp.jsx";
import "./SimpleApp.css";

class StudioBoundary extends Component {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){
    if(this.state.failed)return <main className="account-page"><section className="panel account-card"><h1>Let's get back on track</h1><p>The studio encountered a problem. Reload to continue from your saved rooms.</p><button className="btn-primary" onClick={()=>window.location.reload()}>Reload studio</button></section></main>;
    return this.props.children;
  }
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <StudioBoundary><SimpleApp /></StudioBoundary>
  </StrictMode>
);
