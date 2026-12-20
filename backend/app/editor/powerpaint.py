"""Local PowerPaint V2 adapter; inference runs in an isolated Python environment."""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
ENV = ROOT / ".venv_powerpaint"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODEL_HOME = ROOT / "models" / "powerpaint"
READY = MODEL_HOME / "ready.json"
WORKER = ROOT / "scripts" / "powerpaint_worker.py"
MODEL_ID = "powerpaint-v2-iopaint-1.6.0-sd15"
_LOCK = threading.Lock()

class ModelUnavailable(RuntimeError):
    pass

def status():
    try:
        manifest = json.loads(READY.read_text(encoding="utf-8"))
        ready = PYTHON.is_file() and WORKER.is_file() and manifest.get("model") == MODEL_ID and manifest.get("smoke_test") is True
    except (OSError, ValueError, AttributeError):
        manifest, ready = {}, False
    return {"model": MODEL_ID, "ready": ready, "runtime_present": PYTHON.is_file(),
            "weights_present": ready, "device": manifest.get("device"), "fingerprint": manifest.get("fingerprint"),
            "note": "Run SETUP_POWERPAINT.cmd once. Setup performs a real local smoke test. No paid API calls."}

def worker_env():
    # Do not forward RoomIQ credentials or any provider tokens.
    names = {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","USERPROFILE","HOME","LOCALAPPDATA","APPDATA",
             "PROGRAMDATA","SYSTEMDRIVE","COMSPEC","PATHEXT","NUMBER_OF_PROCESSORS","CUDA_PATH","CUDA_VISIBLE_DEVICES",
             "LD_LIBRARY_PATH","LANG","LC_ALL"}
    out = {k:v for k,v in os.environ.items() if k.upper() in names}
    out.update(HF_HOME=str(MODEL_HOME/"hf"), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1", PYTHONUTF8="1")
    return out

def prepare_inputs(image, mask, resolution=512):
    image = image.convert("RGB").resize((resolution,resolution),Image.Resampling.LANCZOS)
    mask = mask.convert("L").resize((resolution,resolution),Image.Resampling.BOX).point(lambda v: 255 if v else 0)
    return image, mask

def run_powerpaint(image, mask, *, prompt, negative_prompt, seed=42, steps=28, resolution=512, task="object-remove"):
    with _LOCK:
        info = status()
        if not info["ready"]:
            raise ModelUnavailable("PowerPaint not ready. Run SETUP_POWERPAINT.cmd and wait for its smoke test to pass.")
        image, mask = prepare_inputs(image, mask, resolution)
        with tempfile.TemporaryDirectory(prefix="roomiq_powerpaint_") as directory:
            d = Path(directory)
            image.save(d/"image.png")
            mask.save(d/"mask.png")
            (d/"request.json").write_text(json.dumps({"prompt":prompt,"negative_prompt":negative_prompt,
                       "seed":seed,"steps":steps,"task":task,"device":info["device"]}),encoding="utf-8")
            try:
                completed = subprocess.run([str(PYTHON), str(WORKER), "--job",str(d)],cwd=ROOT,env=worker_env(),
                                           capture_output=True, timeout=1800, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ModelUnavailable("PowerPaint exceeded the 30-minute local timeout. Try fewer steps or a larger GPU.") from exc
            except OSError as exc:
                raise ModelUnavailable("PowerPaint environment could not start. Re-run setup.") from exc
            if completed.returncode != 0:
                # Worker emits a sanitized short reason file; never send raw logs or secrets.
                reason="Local PowerPaint inference failed. Run setup again or check RAM/VRAM."
                if (d/"error.json").is_file():
                    try: reason=json.loads((d/"error.json").read_text(encoding="utf-8"))["message"]
                    except (ValueError,KeyError,OSError): pass
                raise ModelUnavailable(reason)
            try:
                with Image.open(d/"output.png") as out:
                    if out.size!=(resolution,resolution): raise ValueError("Wrong output size")
                    return out.convert("RGB")
            except (OSError,ValueError) as exc:
                raise ModelUnavailable("PowerPaint returned an invalid image.") from exc
