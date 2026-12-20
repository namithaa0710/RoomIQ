"""Local-only LaMa ONNX runner. Model weights are explicitly installed, never downloaded here."""
import hashlib
import importlib.util
import threading
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
MODEL_PATH = ROOT / "models" / "lama_fp32.onnx"
MODEL_SHA256 = "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6"
MODEL_URL = "https://huggingface.co/sapienkit/LaMa-ONNX/resolve/main/lama_fp32.onnx"
MODEL_ID = "lama-onnx-512-fp32"
_LOCK = threading.Lock()
_SESSION = None

class ModelUnavailable(RuntimeError):
    pass

def file_sha(path):
    sha = hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            sha.update(chunk)
    return sha.hexdigest()

def status():
    present = MODEL_PATH.is_file()
    runtime = importlib.util.find_spec("onnxruntime") is not None
    return {"model":MODEL_ID,"weights_present":present,"runtime_present":runtime,
            "ready":present and runtime,
            "note":"Local CPU inference. Model checksum is verified before loading."}

def _session():
    global _SESSION
    if _SESSION is not None: return _SESSION
    if not MODEL_PATH.is_file():
        raise ModelUnavailable("LaMa weights missing. Run SETUP_LAMA.cmd from the project folder.")
    if file_sha(MODEL_PATH)!=MODEL_SHA256:
        raise ModelUnavailable("LaMa weights failed checksum verification. Run SETUP_LAMA.cmd again.")
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise ModelUnavailable("ONNX Runtime missing. Run SETUP_LAMA.cmd.") from exc
    opt=ort.SessionOptions()
    opt.intra_op_num_threads=4
    opt.inter_op_num_threads=1
    try:
        s=ort.InferenceSession(str(MODEL_PATH),sess_options=opt,providers=["CPUExecutionProvider"])
        inputs = {x.name: list(x.shape) for x in s.get_inputs()}
        img_shape = inputs.get("image")
        msk_shape = inputs.get("mask")
        if (
            not img_shape
            or not msk_shape
            or img_shape[0] not in (1, "batch", None)
            or msk_shape[0] not in (1, "batch", None)
            or img_shape[1:] != [3, 512, 512]
            or msk_shape[1:] != [1, 512, 512]
        ):
            raise ModelUnavailable("Installed model input contract does not match the verified LaMa export.")
        if not any(x.name=="output" for x in s.get_outputs()):
            raise ModelUnavailable("Installed model output contract does not match LaMa.")
    except ModelUnavailable:
        raise
    except Exception as exc:
        raise ModelUnavailable("ONNX Runtime could not load LaMa. Check installation and available RAM.") from exc
    _SESSION=s
    return s

def model_inputs(image,mask):
    """Square 512 contract, RGB /255, mask 1 = erase. Caller supplies square crop."""
    a=np.asarray(image.convert("RGB").resize((512,512),Image.Resampling.LANCZOS),dtype=np.float32)/255.0
    # BOX conservatively carries small mask regions when reducing resolution.
    m=np.asarray(mask.convert("L").resize((512,512),Image.Resampling.BOX))>0
    return {"image":np.ascontiguousarray(a.transpose(2,0,1)[None]),
            "mask":np.ascontiguousarray(m.astype(np.float32)[None,None])}

def run_lama(image,mask):
    with _LOCK:
        s=_session()
        try:
            out=s.run(["output"],model_inputs(image,mask))[0]
        except Exception as exc:
            raise ModelUnavailable("Local LaMa inference failed. Check available memory and runtime installation.") from exc
    if out.shape!=(1,3,512,512) or not np.isfinite(out).all():
        raise ModelUnavailable("LaMa returned an invalid output tensor.")
    # This published export returns RGB [0,255], not [0,1].
    return Image.fromarray(np.clip(out[0].transpose(1,2,0),0,255).round().astype(np.uint8),"RGB")
