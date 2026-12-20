"""Download the public ONNX model once after the operator requests setup."""
import sys,urllib.request,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.editor.lama import MODEL_PATH,MODEL_SHA256,MODEL_URL,file_sha
if MODEL_PATH.exists() and file_sha(MODEL_PATH)==MODEL_SHA256:
    print("Verified model already installed.");sys.exit(0)
MODEL_PATH.parent.mkdir(parents=True,exist_ok=True)
tmp=MODEL_PATH.with_suffix(".download")
try:
    with urllib.request.urlopen(MODEL_URL,timeout=120) as response,tmp.open("wb") as f:
        total=0
        while chunk:=response.read(1024*1024):
            total+=len(chunk)
            if total>250*1024*1024:raise RuntimeError("Model exceeds expected size.")
            f.write(chunk)
            if total//(10*1024*1024)!=(total-len(chunk))//(10*1024*1024):print(f"Downloaded {total/1024/1024:.0f} MiB",flush=True)
    if file_sha(tmp)!=MODEL_SHA256:raise RuntimeError("Checksum mismatch. Model not installed.")
    os.replace(tmp,MODEL_PATH)
    print("LaMa model installed and checksum verified.")
finally:
    tmp.unlink(missing_ok=True)
