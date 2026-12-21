"""One analysis per process. Releasing the process also releases model memory."""
import json
import os
from pathlib import Path
import sys
import traceback
def main():
    root=Path(sys.argv[1])
    source,kind,organ=sys.argv[2:5]
    progress_file=root/"worker_progress.json"
    result_file=root/"worker_result.json"
    def write(path,value):
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value,ensure_ascii=False),encoding="utf8")
        tmp.replace(path)
    def progress(message):write(progress_file,{"message":message})
    try:
        # Prefer terminating the isolated worker, not the guest/login backend,
        # if this low-memory host cannot finish a particular case.
        try:
            Path("/proc/self/oom_score_adj").write_text("500")
        except OSError:
            pass
        progress("Баталгаажуулсан ONNX загварыг бэлтгэж байна")
        import inference
        guide=next((p for p in (root/"guide.nii.gz",root/"guide.nii",root/"guide.png") if p.is_file()),None)
        findings=inference.analyze(str(root/source), kind, organ, str(root/"result.png"),progress=progress,guide_path=str(guide) if guide else None)
        write(result_file,{"findings":findings})
    except Exception as exc:
        traceback.print_exc()
        write(result_file,{"error":str(exc)[:1000]})
        return 1
    return 0
if __name__=="__main__":
    sys.exit(main())
