"""Memory-bounded, verified FP32 ONNX inference for the original U-Net checkpoints."""
import ctypes
import gc
import json
import os
from pathlib import Path
import numpy as np
import cv2
import onnxruntime as ort

MODELS=Path(os.environ["MEDSEG_ONNX_DIR"])
MANIFEST=json.loads((MODELS/"manifest.json").read_text(encoding="utf8"))
def collect():
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (AttributeError,OSError):
        pass

def run_stage(file, inputs):
    opt=ort.SessionOptions()
    opt.intra_op_num_threads=1
    opt.inter_op_num_threads=1
    opt.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    opt.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    opt.enable_cpu_mem_arena=False
    opt.enable_mem_pattern=False
    opt.add_session_config_entry("session.disable_prepacking","1")
    session=ort.InferenceSession(str(MODELS/file),sess_options=opt,providers=["CPUExecutionProvider"])
    feed={i.name:np.ascontiguousarray(v,dtype=np.float32) for i,v in zip(session.get_inputs(),inputs)}
    if len(feed)!=len(session.get_inputs()):
        raise RuntimeError("ONNX model input count mismatch")
    result=session.run(None,feed)
    del session,feed
    collect()
    return result

def predict_unet(kind,x,o,size):
    paths=MANIFEST[kind]["stages"]
    t=np.stack([x.astype(np.float32)/255,o.astype(np.float32)])[None]
    a=run_stage(paths[0],[t])
    b=run_stage(paths[1],[a[-1]])
    p=run_stage(paths[2],a+b)[0][0]
    del a,b,t
    if p.ndim!=3 or not np.isfinite(p).all():
        raise RuntimeError("ONNX model output is invalid")
    h,w=size
    if p.shape[1:]!=(h,w):
        # PyTorch bilinear interpolation, align_corners=False, uses the same
        # half-pixel coordinates as OpenCV INTER_LINEAR.
        q=np.empty((len(p),h,w),dtype=np.float32)
        for i in range(len(p)):
            q[i]=cv2.resize(p[i],(w,h),interpolation=cv2.INTER_LINEAR)
        p=q
    collect()
    return p.argmax(0),p

def xray_guide(img):
    data=MANIFEST.get("xray_guide",{})
    if not data.get("stages"):
        raise RuntimeError("Рентгенийн анатомийн загвар онлайн бэлэн биш байна. Эх өгөгдлийн бодит эрхтний маск хавсаргана уу.")
    x=(cv2.resize(img,(512,512)).astype(np.float32)/255*2048-1024)[None,None]
    for path in data["stages"]:
        x=run_stage(path,[x])[0]
    p=x[0]
    if p.min()<0 or p.max()>1:
        p=1/(1+np.exp(-np.clip(p,-80,80)))
    h,w=img.shape
    org=np.zeros((h,w),dtype=np.uint8)
    for i,name in enumerate(("Right Lung","Left Lung","Heart"),1):
        m=cv2.resize((p[data["target_names"].index(name)]>.5).astype(np.uint8),(w,h),interpolation=cv2.INTER_NEAREST)>0
        org[m]=i
    return org
