"""Build-only exporter. Preserve FP32 trained weights; verify all exported
stages against the original trained PyTorch model before runtime deployment."""
from pathlib import Path
import gc
import hashlib
import json
import shutil
import urllib.request
import os
import traceback
import numpy as np
import torch
from torch import nn
import segmentation_models_pytorch as smp
import onnxruntime as ort

ROOT = Path(__file__).resolve().parent
OUT = Path(os.getenv("MEDSEG_ONNX_DIR", str(ROOT / "onnx-models")))
OUT.mkdir(parents=True, exist_ok=True)
NAMES = json.loads((ROOT / "results" / "names.json").read_text())
WEIGHTS = {
    "mri": ("4e85984c93de8cb43b555fef072c15a0e8691e6a58795b4f5c3534e66f2398e0", 97911687),
    "us": ("68ac47740405ae031d49fef94313a5a76694e66a16af2e005a71620bb5fa2852", 97910827),
    "ct": ("518832885a333ce339c0ea26ee84beeea8481ab3393e41094862a1db4caeb847", 97914859),
    "xray": ("4ab3a7e933f5109cbfbaac6e6294003042f5ba773949fc3f32b9795fbdc3ab7a", 97917795),
}
torch.set_num_threads(1)
torch.manual_seed(357)
def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()

def validated_weights(kind):
    name = f"unet_{kind}_mc_guided.pt"
    path = ROOT / "models" / name
    expected_hash, expected_size = WEIGHTS[kind]
    if not path.exists() or path.stat().st_size != expected_size:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".download")
        with urllib.request.urlopen("https://media.githubusercontent.com/media/nadavaatseren4-ux/MedSeqAssist/main/models/" + name, timeout=180) as source, temp.open("wb") as dest:
            shutil.copyfileobj(source, dest, length=1024 * 1024)
        if temp.stat().st_size != expected_size or sha(temp) != expected_hash:
            temp.unlink(missing_ok=True)
            raise RuntimeError(f"{kind}: invalid downloaded checkpoint")
        temp.replace(path)
    if sha(path) != expected_hash:
        raise RuntimeError(f"{kind}: checkpoint SHA-256 differs from approved Git LFS revision")
    return path

class EncoderEarly(nn.Module):
    def __init__(self, e):
        super().__init__()
        self.stem = nn.Sequential(e.conv1, e.bn1, e.relu)
        self.stage1 = nn.Sequential(e.maxpool, e.layer1)
        self.stage2 = e.layer2
        self.stage3 = e.layer3
    def forward(self, x):
        a = self.stem(x); b = self.stage1(a); c = self.stage2(b); d = self.stage3(c)
        return a,b,c,d

class DecoderTail(nn.Module):
    def __init__(self, m):
        super().__init__()
        self.decoder = m.decoder
        self.head = m.segmentation_head
    def forward(self, a,b,c,d,e):
        # Decoder ignores input values; it needs its 256x256 spatial shape.
        dummy = torch.zeros((1, 2, 256, 256), dtype=a.dtype, device=a.device)
        return self.head(self.decoder([dummy,a,b,c,d,e])).softmax(1)

def stage(module, args, path, output_names):
    inputs = [args] if isinstance(args, torch.Tensor) else list(args)
    module.eval()
    with torch.no_grad():
        torch.onnx.export(module, tuple(inputs), str(path), opset_version=17,
                          input_names=[f"input{i}" for i in range(len(inputs))],
                          output_names=output_names, dynamo=False, do_constant_folding=True)
    print("exported", path.name, path.stat().st_size, flush=True)

def ort_run(path, inputs):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads=1; opts.inter_op_num_threads=1
    opts.enable_cpu_mem_arena=False; opts.enable_mem_pattern=False
    opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    opts.add_session_config_entry("session.disable_prepacking", "1")
    session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
    values = session.run(None, {x.name: v for x,v in zip(session.get_inputs(), inputs)})
    del session
    return values

def export_unet(kind):
    weights = validated_weights(kind)
    model = smp.Unet("resnet34", encoder_weights=None, in_channels=2, classes=len(NAMES[kind])+1).eval()
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
    # Use a deterministic two-channel input with a realistic binary guide.
    test = torch.rand(1,2,256,256); test[:,1] = (test[:,1] > .5).float()
    early = EncoderEarly(model.encoder).eval()
    late = model.encoder.layer4.eval()
    tail = DecoderTail(model).eval()
    paths = [OUT / f"{kind}-{suffix}.onnx" for suffix in ("early","late","decoder")]
    with torch.no_grad():
        features = early(test)
        last = late(features[-1])
        reference = model(test).softmax(1).numpy()
    stage(early, test, paths[0], ["a","b","c","d"])
    stage(late, features[-1], paths[1], ["e"])
    stage(tail, (*features,last), paths[2], ["probability"])
    a = ort_run(paths[0],[test.numpy()])
    b = ort_run(paths[1],[a[-1]])
    actual = ort_run(paths[2],a+b)[0]
    error = float(np.max(np.abs(actual-reference)))
    agreement = float(np.mean(actual.argmax(1)==reference.argmax(1)))
    if not np.allclose(actual,reference,atol=2e-4,rtol=2e-4) or agreement < .999:
        raise RuntimeError(f"{kind}: PyTorch/ONNX parity failed: max error {error}, agreement {agreement}")
    print(f"PARITY {kind}: max abs={error:g}, pixel agreement={agreement:.6f}",flush=True)
    del model,early,late,tail,features,last,reference,actual,a,b
    gc.collect()
    return {"checkpoint_sha256":WEIGHTS[kind][0],"stages":[p.name for p in paths],"max_abs_error":error,"argmax_agreement":agreement}

class XrayStem(nn.Module):
    def __init__(self,m):
        super().__init__()
        self.stem=nn.Sequential(m.convbnrelu1_1,m.convbnrelu1_2,m.convbnrelu1_3,nn.MaxPool2d(3,2,1))
        self.register_buffer("mean",torch.tensor([.485,.456,.406]).view(1,3,1,1))
        self.register_buffer("std",torch.tensor([.229,.224,.225]).view(1,3,1,1))
    def forward(self,x):
        return self.stem(((x.repeat(1,3,1,1)+1024)/2048-self.mean)/self.std)

def export_xray_guide():
    import torchxrayvision as xrv
    wrapper = xrv.baseline_models.chestx_det.PSPNet().eval()
    m=wrapper.model
    modules=[XrayStem(m)]
    for block in (m.res_block2,m.res_block3,m.res_block4,m.res_block5):
        layers=list(block.layers.children())
        chunk=4 if block is not m.res_block5 else 1
        for i in range(0,len(layers),chunk):
            modules.append(nn.Sequential(*layers[i:i+chunk]))
    modules.extend([m.pyramid_pooling,m.cbr_final,nn.Sequential(m.classification,nn.Upsample(size=(512,512),mode="bilinear",align_corners=False))])
    test=torch.rand(1,1,512,512)*2048-1024
    with torch.no_grad():
        ref=wrapper(test).numpy()
    val=test; actual=test.numpy(); paths=[]
    for i, module in enumerate(modules):
        path=OUT/f"psp-{i:02d}.onnx"
        stage(module,val,path,["output"])
        actual=ort_run(path,[actual])[0]
        with torch.no_grad(): val=module(val)
        paths.append(path.name)
        gc.collect()
    error=float(np.max(np.abs(actual-ref)))
    # Verify guide masks from the actual original model and stage pipeline.
    def mask(x):
        p=1/(1+np.exp(-np.clip(x,-80,80))) if x.min()<0 or x.max()>1 else x
        return p[:,[wrapper.targets.index("Right Lung"),wrapper.targets.index("Left Lung"),wrapper.targets.index("Heart")]]>.5
    agreement=float(np.mean(mask(actual)==mask(ref)))
    if agreement<.999 or not np.allclose(actual,ref,atol=.003,rtol=.003):
        raise RuntimeError(f"PSPNet parity failed: {error}, {agreement}")
    return {"stages":paths,"max_abs_error":error,"mask_agreement":agreement,"target_names":list(wrapper.targets)}

if __name__ == "__main__":
    manifest={k:export_unet(k) for k in ("mri","us","ct","xray")}
    try:
        manifest["xray_guide"]=export_xray_guide()
    except Exception as exc:
        # Build must retain real MRI/US/CT U-Net support even if third-party
        # PSPNet weights or export unavailable; never invent a guide.
        traceback.print_exc()
        for p in OUT.glob("psp-*.onnx"): p.unlink()
        manifest["xray_guide"]={"unavailable":str(exc)[:300]}
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print("Completed model export",flush=True)
