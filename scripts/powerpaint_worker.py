"""Isolated PowerPaint V2 IOPaint adapter. Only --prepare may download weights."""
import argparse, hashlib, json, os, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
HOME=ROOT/"models"/"powerpaint"
MODEL="powerpaint-v2-iopaint-1.6.0-sd15"
BASE="stable-diffusion-v1-5/stable-diffusion-v1-5"
BRUSH="Sanster/PowerPaint_v2"

def configure(offline):
    os.environ["HF_HOME"]=str(HOME/"hf")
    os.environ["HF_HUB_DISABLE_TELEMETRY"]="1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"]="1"
    if offline:
        os.environ["HF_HUB_OFFLINE"]="1"
        os.environ["TRANSFORMERS_OFFLINE"]="1"
    else:
        os.environ.pop("HF_HUB_OFFLINE",None)
        os.environ.pop("TRANSFORMERS_OFFLINE",None)

def load(device,offline):
    import torch
    from iopaint.model.power_paint.power_paint_v2 import PowerPaintV2
    from iopaint.schema import ModelInfo,ModelType
    if device=="cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    # This is the repackaged V2 release, not the author's differently structured V2-1 checkpoint.
    # Resolve actual snapshots in prepare; during inference the Hub is offline.
    from huggingface_hub import hf_hub_download
    base_snapshot=Path(hf_hub_download(BASE,"model_index.json",local_files_only=offline)).parent
    info=ModelInfo(name=BASE,path=str(base_snapshot),model_type=ModelType.DIFFUSERS_SD,is_single_file_diffusers=False)
    engine=PowerPaintV2(torch.device(device),model_info=info,
                     no_half=device=="cpu",cpu_offload=device=="cuda",low_mem=True,
                     disable_nsfw=False,sd_cpu_textencoder=False,local_files_only=offline)
    return engine

def edit(engine, image, mask, req):
    import numpy as np
    import torch
    from PIL import Image
    from iopaint.schema import InpaintRequest
    rgb=np.asarray(image.convert("RGB")).copy()
    binary=(np.asarray(mask.convert("L"))>127).astype("uint8")*255
    if image.size!=mask.size or image.width not in (512,768) or image.height!=image.width or not binary.any():
        raise ValueError("invalid input")
    cfg=InpaintRequest(prompt=req["prompt"],negative_prompt=req["negative_prompt"],powerpaint_task=req["task"],
                      sd_steps=req["steps"],sd_guidance_scale=9.0,sd_seed=req["seed"],fitting_degree=1.0,
                      sd_mask_blur=0)
    # Direct forward uses documented RGB input, 255 erase mask and BGR output.
    with torch.inference_mode():
        bgr=engine.forward(rgb,binary[:,:,None],cfg)
    if bgr.shape!=rgb.shape or not np.isfinite(bgr).all():
        raise RuntimeError("Invalid model output")
    return Image.fromarray(np.ascontiguousarray(bgr[:,:,::-1]).astype("uint8"),"RGB")

def fingerprint(device):
    from importlib.metadata import version
    from huggingface_hub import hf_hub_download
    refs={}
    for repo,file in [(BASE,"model_index.json"),(BRUSH,"tokenizer/tokenizer_config.json")]:
        path=Path(hf_hub_download(repo,file,local_files_only=True))
        refs[repo]=path.parent.name if repo==BASE else path.parent.parent.name
    data={"model":MODEL,"device":device,"snapshots":refs,"iopaint":version("iopaint"),"torch":version("torch"),
          "diffusers":version("diffusers")}
    data["fingerprint"]=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    return data

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare",action="store_true")
    group.add_argument("--job",type=Path)
    parser.add_argument("--device",choices=["auto","cpu","cuda"],default="auto")
    args=parser.parse_args()
    configure(offline=not args.prepare)
    HOME.mkdir(parents=True,exist_ok=True)
    if args.prepare:
        (HOME/"ready.json").unlink(missing_ok=True)
        import torch
        from PIL import Image,ImageDraw
        device=("cuda" if torch.cuda.is_available() else "cpu") if args.device=="auto" else args.device
        print("PowerPaint device:",device,flush=True)
        # Download complete base pipeline snapshot; IOPaint downloads its V2 adapter components.
        from huggingface_hub import snapshot_download
        snapshot_download(BASE,allow_patterns=["*.json","*.txt","*.fp16.safetensors","*.fp16.bin","*.model"],
                          ignore_patterns=["*.ckpt","*.onnx","*.h5","*.msgpack"])
        engine=load(device,False)
        im=Image.new("RGB",(512,512),"#c7b9a0");ImageDraw.Draw(im).rectangle((180,180,320,320),fill="#464949")
        m=Image.new("L",(512,512));ImageDraw.Draw(m).rectangle((175,175,325,325),fill=255)
        out=edit(engine,im,m,{"prompt":"plain beige wall","negative_prompt":"gray rectangle","task":"object-remove","seed":42,"steps":4})
        out.save(HOME/"smoke_output.png")
        manifest=fingerprint(device);manifest["smoke_test"]=True
        (HOME/"ready.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
        print("PowerPaint setup and synthetic inference passed.")
    else:
        try:
            from PIL import Image
            request=json.loads((args.job/"request.json").read_text(encoding="utf-8"))
            manifest=json.loads((HOME/"ready.json").read_text(encoding="utf-8"))
            if manifest["fingerprint"]!=fingerprint(request["device"])["fingerprint"]:
                raise RuntimeError("Model fingerprint changed; rerun setup.")
            engine=load(request["device"],True)
            with Image.open(args.job/"image.png") as im, Image.open(args.job/"mask.png") as mask:
                edit(engine,im,mask,request).save(args.job/"output.png")
        except Exception as exc:
            msg="PowerPaint failed locally. Run SETUP_POWERPAINT.cmd to diagnose installation."
            if "out of memory" in str(exc).lower(): msg="PowerPaint ran out of memory. Try 512px or run SETUP_POWERPAINT.cmd cpu (slower, needs sufficient system RAM)."
            (args.job/"error.json").write_text(json.dumps({"message":msg}),encoding="utf-8")
            raise

if __name__=="__main__": main()
