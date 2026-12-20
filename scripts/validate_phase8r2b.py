"""Real saved-room mask audit; optional one-room PowerPaint visual test."""
import argparse,base64,io,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.api.editor_routes import examples
from app.schemas.scene import RoomScene
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.perception.editor import editor_index
from app.editor.removal import RemovalSelection,build_mask,render,reconstruction_prompt
from PIL import Image
import numpy as np

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--infer",action="store_true")
    parser.add_argument("--room",choices=["living_room","bed_room","study_room"])
    parser.add_argument("--category")
    parser.add_argument("--prompt",default="")
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--steps",type=int,default=28)
    parser.add_argument("--resolution",type=int,choices=[512,768],default=512)
    parser.add_argument("--task",choices=["object-remove","text-guided"],default="object-remove")
    args=parser.parse_args()
    if (args.infer or args.category) and not args.room:parser.error("--room is required for inference or custom category")
    out=ROOT/"test_results"/"phase_8r2b";out.mkdir(exist_ok=True)
    report=[]
    for ex in examples():
        k=ex["id"]
        if args.room and k!=args.room:continue
        raw=json.loads((ROOT/"test_results"/"phase_1b"/f"{k}_dynamic_result.json").read_bytes())
        scene=RoomScene.model_validate(raw["scene"])
        photo=validate_and_preprocess_image((ROOT/"room_test_images"/f"{k}.jpeg").read_bytes())
        check_alignment(photo,scene)
        preferred=args.category or {"living_room":"sofa","bed_room":"blanket","study_room":"chair"}[k]
        rows=sorted((o for o in editor_index(scene)["objects"] if o["status"]=="removable" and preferred.lower() in o["category"].lower()),key=lambda o:-o["area_px"])
        for o in rows:
            body=RemovalSelection(image_sha256=scene.image_sha256,selected_ids=[o["id"]],background_prompt=args.prompt,
                                  seed=args.seed,steps=args.steps,resolution=args.resolution,task=args.task)
            try:m,meta=build_mask(scene,body)
            except ValueError:continue
            break
        else:raise RuntimeError("No removable target with usable mask: "+k+" / "+preferred)
        Image.fromarray(m.astype(np.uint8)*255).save(out/f"{k}_mask.png")
        Image.open(io.BytesIO(photo.jpeg_bytes)).convert("RGB").save(out/f"{k}_before.png")
        prompt,negative,targets=reconstruction_prompt(scene,body)
        row={"room":k,"category":o["category"],"external_requests":0,**meta,"prompt":prompt,"model_inference":False}
        if args.infer:
            result=render(scene,photo,body)
            before,after=[np.asarray(Image.open(io.BytesIO(base64.b64decode(result[x]))).convert("RGB")) for x in ("before_png","after_png")]
            assert np.array_equal(before[~m],after[~m]),"Changed outside edit mask"
            (out/f"{k}_after.png").write_bytes(base64.b64decode(result["after_png"]))
            row.update(model_inference=True,latency_ms=result["latency_ms"],model=result["model"],outside_mask_unchanged=True)
        report.append(row);print(json.dumps(row))
    (out/("inference_report.json" if args.infer else "mask_audit.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
if __name__=="__main__":main()
