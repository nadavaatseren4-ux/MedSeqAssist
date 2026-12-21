from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import csv
import json
import logging
import os
import shutil
import sqlite3
import sys
import subprocess
import time
import uuid
import urllib.error
import urllib.request

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import genai

logger = logging.getLogger("medsegassist")

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("MEDSEG_DATA", str(ROOT / "data")))
DATA.mkdir(parents=True, exist_ok=True)
app = FastAPI(title="MedSegAssist")
pool = ThreadPoolExecutor(max_workers=1)
MAX_UPLOAD = 500 * 1024 * 1024
CLOUD_ONNX = bool(os.getenv("MEDSEG_ONNX_DIR"))
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".dcm"}
LOCAL_TIMEZONE = ZoneInfo("Asia/Ulaanbaatar")


def local_now():
    return datetime.now(LOCAL_TIMEZONE)


def local_timestamp():
    return local_now().isoformat(timespec="minutes")


@contextmanager
def db():
    conn = sqlite3.connect(DATA / "studies.db")
    conn.row_factory = sqlite3.Row
    try:
        table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studies'").fetchone()
        if table:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(studies)")}
            for column, definition in {
                "duration_ms": "INTEGER DEFAULT 0", "reviewer": "TEXT DEFAULT ''",
                "reviewed_at": "TEXT DEFAULT ''", "review_decision": "TEXT DEFAULT ''",
                "progress": "TEXT DEFAULT ''", "genai_summary": "TEXT DEFAULT ''",
            }.items():
                if column not in columns:
                    conn.execute(f"ALTER TABLE studies ADD COLUMN {column} {definition}")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


with db() as conn:
    conn.execute("""CREATE TABLE IF NOT EXISTS studies(
        id TEXT PRIMARY KEY, kind TEXT, organ TEXT, created TEXT, status TEXT,
        source TEXT, findings TEXT, report TEXT, error TEXT
    )""")
    conn.execute("UPDATE studies SET status='error', error='Сервер дахин ассан' WHERE status='processing'")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(studies)")}
    migrations = {
        "duration_ms": "INTEGER DEFAULT 0",
        "reviewer": "TEXT DEFAULT ''",
        "reviewed_at": "TEXT DEFAULT ''",
        "review_decision": "TEXT DEFAULT ''",
        "progress": "TEXT DEFAULT ''",
        "genai_summary": "TEXT DEFAULT ''",
    }
    for column, definition in migrations.items():
        if column not in columns:
            conn.execute(f"ALTER TABLE studies ADD COLUMN {column} {definition}")
    conn.execute("""CREATE TABLE IF NOT EXISTS chats(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
        created TEXT NOT NULL, updated TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS chat_messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL,
        role TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL,
        FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE
    )""")
    conn.execute("CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def update(study_id, **values):
    with db() as conn:
        conn.execute(
            "UPDATE studies SET " + ",".join(f"{key}=?" for key in values) + " WHERE id=?",
            (*values.values(), study_id),
        )


def get(study_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM studies WHERE id=?", (study_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Шинжилгээ олдсонгүй")
    result = dict(row)
    result["findings"] = json.loads(result["findings"] or "[]")
    return result


def create_report(study, findings):
    if not findings:
        summary = "Загвар энэ зурагт тэмдэглэсэн бүс илрүүлээгүй. Энэ нь эмгэг байхгүйг батлахгүй."
    else:
        summary = "Илэрсэн бүс: " + "; ".join(
            f"{item['mn']} — {item['where']} (загварын оноо {item['score']:.2f})"
            for item in findings
        ) + "."
    return (
        f"{study['kind'].upper()} шинжилгээний AI сегментацийн үр дүн. {summary} "
        "Загварын оноо нь эмнэлзүйн магадлал биш. Эцсийн дүгнэлтийг эмч гаргана."
    )


def create_ai_summary(study, findings):
    kind_names = {"xray": "рентген", "ct": "CT", "mri": "MRI", "us": "хэт авиан"}
    kind = kind_names.get(study["kind"], study["kind"].upper())
    if findings:
        areas = "; ".join(
            f"{item.get('mn', 'Тодорхойгүй')}"
            + (f" ({item.get('where', 'байршил тодорхойгүй')})" if item.get("where") else "")
            for item in findings
        )
        return (
            f"{kind} дүрсийн AI сегментацийн дүгнэлт: {areas} илэрсэн байна. "
            "Эдгээр бүс нь загварын сегментацийн үр дүн бөгөөд оношийн баталгаа биш; "
            "байршил, хэмжээ, давхарлахыг эмчийн тайлангаас давхар нягтална."
        )
    return (
        f"{kind} дүрсийн AI сегментацийн дүгнэлт: энэ оролтонд загвар тэмдэглэсэн тодорхой бүс илрээгүй. "
        "Энэ нь эмгэг отсутствгүй гэсэн үг биш; эцсийн тайлбарыг эмч гаргана."
    )


def selected_ollama_model():
    with db() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key='ollama_model'").fetchone()
    return row[0] if row else os.getenv("OLLAMA_MODEL", "qwen2.5:3b")


def run_cloud_inference(study, folder):
    for name in ("worker_progress.json","worker_result.json"):
        (folder/name).unlink(missing_ok=True)
    # CPU inference happens in a fresh process. Large temporary tensors never
    # accumulate in the persistent FastAPI server.
    with open(folder/"worker.log","w",encoding="utf8") as log:
        proc=subprocess.Popen([sys.executable,str(ROOT/"cloud_worker.py"),str(folder),
                               study["source"],study["kind"],study["organ"]],
                              stdout=log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+360
        previous=""
        try:
            while proc.poll() is None:
                if time.monotonic()>deadline:
                    proc.kill()
                    raise RuntimeError("Тооцооллын 6 минутын хязгаар дууслаа. Жижиг зураг ашиглана уу.")
                progress_file=folder/"worker_progress.json"
                if progress_file.is_file():
                    message=json.loads(progress_file.read_text(encoding="utf8")).get("message","")
                    if message and message!=previous:
                        update(study["id"],progress=message)
                        previous=message
                time.sleep(1)
        finally:
            if proc.poll() is None: proc.kill()
            proc.wait()
    result=folder/"worker_result.json"
    if not result.is_file():
        raise RuntimeError("Тооцооллын процесс тасарлаа. Үнэгүй серверийн санах ой эсвэл хугацааны хязгаар хүрсэн байж болно.")
    payload=json.loads(result.read_text(encoding="utf8"))
    if proc.returncode or "error" in payload:
        raise RuntimeError(payload.get("error","Тооцоолол амжилтгүй боллоо."))
    if not all((folder/file).is_file() for file in ("result.png","overlay.png","viewer_original.png","lesion_mask.png","organ_mask.png")):
        raise RuntimeError("Загварын үр дүнгийн файл бүрэн үүсээгүй байна.")
    return payload["findings"]


def run(study_id):
    try:
        study=get(study_id)
        started=datetime.now().timestamp()
        update(study_id,progress="Эмнэлгийн дүрсийг урьдчилан боловсруулж байна")
        folder=DATA/study_id
        if CLOUD_ONNX:
            findings=run_cloud_inference(study,folder)
        else:
            import inference
            guide=next((p for p in (folder/"guide.nii.gz",folder/"guide.nii",folder/"guide.png") if p.is_file()),None)
            findings=inference.analyze(str(folder/study["source"]),study["kind"],study["organ"],str(folder/"result.png"),
                progress=lambda message:update(study_id,progress=message),guide_path=str(guide) if guide else None)
        report=create_report(study,findings)
        if CLOUD_ONNX:
            report += " Тооцоолол: сургасан U-Net/ResNet34 жинг хадгалсан, баталгаажуулсан FP32 ONNX загвар. Онлайн дүрсийн харагдац 1024 пиксел хүртэл."
            if study["kind"]=="ct":
                report += " CT эрхтний чиглүүлэгч маскийг хэрэглэгчийн хавсаргасан TotalSegmentator эзлэхүүнээс авсан."
            elif study["kind"]=="xray" and (folder/"guide.png").exists():
                report += " Рентген эрхтний чиглүүлэгч маскийг хэрэглэгч хавсаргасан."
        update(study_id,status="review",findings=json.dumps(findings,ensure_ascii=False),report=report,error="",
            genai_summary=create_ai_summary(study,findings),duration_ms=int((datetime.now().timestamp()-started)*1000),progress="Шинжилгээ дууслаа")
    except Exception as exc:
        logger.exception("Inference failed for %s",study_id)
        update(study_id,status="error",error=str(exc),progress="Шинжилгээ амжилтгүй боллоо")


def assert_study_access(request, study_id):
    user = request.state.user
    if user["role"] != "doctor":
        with db() as conn:
            owned = conn.execute(
                "SELECT 1 FROM owners WHERE study=? AND name=?", (study_id, user["name"])
            ).fetchone()
        if not owned:
            raise HTTPException(404, "Шинжилгээ олдсонгүй")
    return get(study_id)


@app.get("/api/studies")
def studies(request: Request):
    with db() as conn:
        ids = [row[0] for row in conn.execute("SELECT id FROM studies ORDER BY created DESC")]
    if request.state.user["role"] != "doctor":
        with db() as conn:
            ids = [study_id for study_id in ids if conn.execute(
                "SELECT 1 FROM owners WHERE study=? AND name=?",
                (study_id, request.state.user["name"]),
            ).fetchone()]
    return [get(study_id) for study_id in ids]


@app.get("/api/dashboard")
def dashboard(request: Request):
    items = studies(request)
    today = local_now().date()
    days = [(today - timedelta(days=offset)).isoformat()
            for offset in range(6, -1, -1)]
    activity = {day: 0 for day in days}
    by_kind = {kind: 0 for kind in ("ct", "mri", "xray", "us")}
    by_status = {}
    for item in items:
        created = item.get("created", "")
        try:
            day = datetime.fromisoformat(created).date().isoformat()
            if day in activity:
                activity[day] += 1
        except (TypeError, ValueError):
            pass
        by_kind[item["kind"]] = by_kind.get(item["kind"], 0) + 1
        by_status[item["status"]] = by_status.get(item["status"], 0) + 1
    successful = sum(by_status.get(s, 0) for s in ("review", "approved", "rejected"))
    response = {
        "total": len(items), "successful": successful,
        "pending": by_status.get("processing", 0) + by_status.get("review", 0),
        "reviewed": by_status.get("approved", 0) + by_status.get("rejected", 0),
        "failed": by_status.get("error", 0), "by_kind": by_kind,
        "by_status": by_status,
        "activity": [{"date": day, "count": activity[day]} for day in days],
        "recent": items[:6],
    }
    if request.state.user["role"] == "doctor":
        with db() as conn:
            response["users"] = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            response["doctors"] = conn.execute("SELECT COUNT(*) FROM users WHERE role='doctor'").fetchone()[0]
            response["regular_users"] = conn.execute("SELECT COUNT(*) FROM users WHERE role='user'").fetchone()[0]
            response["active_sessions"] = conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE expires>?", (int(datetime.now().timestamp()),)
            ).fetchone()[0]
    return response


@app.post("/api/studies")
def create(request: Request, kind: str = Form(...), organ: str = Form("элэг"), file: UploadFile = File(...), guide: UploadFile | None = File(None), consent: str = Form("")):
    if kind not in ("ct", "mri", "us", "xray"):
        raise HTTPException(400, "Шинжилгээний төрлийг сонгоно уу")
    name = (file.filename or "").lower()
    ext = ".nii.gz" if name.endswith(".nii.gz") else Path(name).suffix
    is_ct_volume = ext in (".nii", ".nii.gz")
    if (kind == "ct" and not is_ct_volume) or (kind != "ct" and ext not in IMAGE_EXTENSIONS):
        raise HTTPException(400, "Файлын төрөл таарахгүй байна. CT бол .nii эсвэл .nii.gz эзлэхүүн файл сонгоно. Рентген, MRI, хэт авианд PNG, JPG, BMP, TIFF, WebP эсвэл DICOM зураг сонгоно уу.")

    guide_ext=None
    if guide and guide.filename:
        gname=guide.filename.lower()
        guide_ext=".nii.gz" if gname.endswith(".nii.gz") else Path(gname).suffix
        if not ((kind=="ct" and guide_ext in (".nii",".nii.gz")) or (kind=="xray" and guide_ext==".png")):
            raise HTTPException(400,"Маскны төрөл таарахгүй байна. CT: NIfTI; рентген: PNG.")
    if CLOUD_ONNX:
        if consent!="yes":
            raise HTTPException(400,"Таних мэдээлэлгүй, ашиглах зөвшөөрөлтэй зураг гэдгийг баталгаажуулна уу.")
        if kind=="ct" and not guide_ext:
            raise HTTPException(400,"Онлайн CT-д TotalSegmentator эрхтний маск (.nii/.nii.gz) хамт оруулна уу.")
        if kind=="xray" and not guide_ext:
            manifest=json.loads((Path(os.environ["MEDSEG_ONNX_DIR"])/"manifest.json").read_text())
            if not manifest.get("xray_guide",{}).get("stages"):
                raise HTTPException(400,"Рентгенийн анатомийн бэлэн маск PNG хавсаргана уу.")
    if request.state.user["role"] == "guest":
        with db() as conn:
            count = conn.execute("SELECT COUNT(*) FROM owners WHERE name=?", (request.state.user["name"],)).fetchone()[0]
            active = conn.execute("SELECT COUNT(*) FROM studies WHERE status='processing'").fetchone()[0]
        if count >= 5:
            raise HTTPException(429, "Зочны туршилтад 5 шинжилгээ хийх боломжтой.")
        if active >= 3:
            raise HTTPException(429, "Шинжилгээний дараалал дүүрсэн байна. Түр хүлээнэ үү.")
    upload_limit = min(MAX_UPLOAD, 50 * 1024 * 1024) if request.state.user["role"] == "guest" else MAX_UPLOAD
    study_id = uuid.uuid4().hex[:10]
    folder = DATA / study_id
    folder.mkdir()
    source = "input" + ext
    size = 0
    try:
        with open(folder / source, "wb") as target:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > upload_limit:
                    raise HTTPException(413, f"Файлын дээд хэмжээ {upload_limit // (1024*1024)} MB")
                target.write(chunk)
        if guide_ext:
            with open(folder/("guide"+guide_ext),"wb") as target:
                while chunk:=guide.file.read(1024*1024):
                    size+=len(chunk)
                    if size>upload_limit:
                        raise HTTPException(413,f"Зураг ба маскны нийлбэр {upload_limit//(1024*1024)} MB-аас хэтэрсэн байна.")
                    target.write(chunk)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    created = local_timestamp()
    with db() as conn:
        conn.execute(
            """INSERT INTO studies
            (id, kind, organ, created, status, source, findings, report, error)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (study_id, kind, organ, created, "processing", source, "[]", "", ""),
        )
        conn.execute("INSERT INTO owners VALUES(?,?)", (study_id, request.state.user["name"]))
    pool.submit(run, study_id)
    return get(study_id)


@app.get("/api/studies/{study_id}")
def detail(study_id: str, request: Request):
    study = assert_study_access(request, study_id)
    if study["status"] in ("review","approved","rejected") and not study.get("genai_summary"):
        summary = create_ai_summary(study, study["findings"])
        update(study_id, genai_summary=summary)
        study = get(study_id)
    return study


@app.post("/api/studies/{study_id}/genai")
def study_genai(study_id: str, request: Request, question: str = Form(...)):
    study = assert_study_access(request, study_id)
    if study["status"] == "processing":
        raise HTTPException(409, "Шинжилгээ дууссаны дараа тайлбар хүснэ үү.")
    context = {"id": study["id"], "kind": study["kind"], "organ": study["organ"],
               "status": study["status"], "findings": study["findings"],
               "report": study["report"]}
    try:
        answer = genai.generate(question[:2000], context, model=selected_ollama_model())
        update(study_id, genai_summary=answer)
        return {"answer": answer}
    except Exception as exc:
        logger.exception("AI study explanation failed")
        raise HTTPException(503, "AI тайлбарын хөдөлгүүртэй холбогдох боломжгүй байна.") from exc


@app.get("/api/chats")
def chats(request: Request):
    with db() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id,title,created,updated FROM chats WHERE owner=? ORDER BY updated DESC",
            (request.state.user["name"],))]


@app.post("/api/chats")
def create_chat(request: Request, payload: dict):
    title = str(payload.get("title", "Шинэ харилцан яриа"))[:90]
    chat_id = uuid.uuid4().hex[:12]
    now = local_timestamp()
    with db() as conn:
        conn.execute("INSERT INTO chats(id,owner,title,created,updated) VALUES(?,?,?,?,?)",
                     (chat_id, request.state.user["name"], title or "Шинэ харилцан яриа", now, now))
    return {"id": chat_id, "title": title or "Шинэ харилцан яриа", "created": now, "updated": now}


def owned_chat(request, chat_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM chats WHERE id=? AND owner=?",
                           (chat_id, request.state.user["name"])).fetchone()
        if not row:
            raise HTTPException(404, "Харилцан яриа олдсонгүй.")
        messages = [dict(m) for m in conn.execute(
            "SELECT role,content,created FROM chat_messages WHERE chat_id=? ORDER BY id", (chat_id,))]
    return dict(row), messages


@app.get("/api/chats/{chat_id}")
def chat_detail(chat_id: str, request: Request):
    chat, messages = owned_chat(request, chat_id)
    return {**chat, "messages": messages}


@app.post("/api/chats/{chat_id}/messages")
def chat_message(chat_id: str, request: Request, payload: dict):
    chat, history = owned_chat(request, chat_id)
    question = str(payload.get("message", "")).strip()[:2000]
    if not question:
        raise HTTPException(400, "Асуултаа бичнэ үү.")
    study_context = None
    study_id = str(payload.get("study_id", ""))[:40]
    if study_id:
        study = assert_study_access(request, study_id)
        if study["status"] == "processing":
            raise HTTPException(409, "Шинжилгээ боловсруулагдаж байна.")
        study_context = {"id": study["id"], "kind": study["kind"], "organ": study["organ"],
                         "status": study["status"], "findings": study["findings"], "report": study["report"]}
    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in history[-12:])
    context = {"analysis": study_context, "conversation": transcript}
    try:
        answer = genai.generate(question, context, model=selected_ollama_model())
    except Exception as exc:
        logger.exception("AI chat explanation failed")
        raise HTTPException(503, "AI тайлбарын хөдөлгүүртэй холбогдох боломжгүй байна.") from exc
    now = local_timestamp()
    with db() as conn:
        conn.execute("INSERT INTO chat_messages(chat_id,role,content,created) VALUES(?,?,?,?)",
                     (chat_id, "user", question, now))
        conn.execute("INSERT INTO chat_messages(chat_id,role,content,created) VALUES(?,?,?,?)",
                     (chat_id, "assistant", answer, now))
        conn.execute("UPDATE chats SET updated=? WHERE id=?", (now, chat_id))
        if not history:
            conn.execute("UPDATE chats SET title=? WHERE id=?", (question[:64], chat_id))
    return {"answer": answer, "created": now}


@app.post("/api/chats/{chat_id}/stream")
def chat_message_stream(chat_id: str, request: Request, payload: dict):
    chat, history = owned_chat(request, chat_id)
    question = str(payload.get("message", "")).strip()[:2000]
    if not question:
        raise HTTPException(400, "Асуултаа бичнэ үү.")
    study_context = None
    study_id = str(payload.get("study_id", ""))[:40]
    if study_id:
        study = assert_study_access(request, study_id)
        if study["status"] == "processing":
            raise HTTPException(409, "Шинжилгээ боловсруулагдаж байна.")
        study_context = {"id": study["id"], "kind": study["kind"], "organ": study["organ"],
                         "status": study["status"], "findings": study["findings"], "report": study["report"]}
    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in history[-12:])
    context = {"analysis": study_context, "conversation": transcript}

    def events():
        fragments = []
        try:
            for fragment in genai.stream(question, context, model=selected_ollama_model()):
                fragments.append(fragment)
                yield "data: " + json.dumps({"token": fragment}, ensure_ascii=False) + "\n\n"
            answer = "".join(fragments).strip()
            if not answer:
                raise RuntimeError("empty answer")
            now = local_timestamp()
            with db() as conn:
                conn.execute("INSERT INTO chat_messages(chat_id,role,content,created) VALUES(?,?,?,?)",
                             (chat_id, "user", question, now))
                conn.execute("INSERT INTO chat_messages(chat_id,role,content,created) VALUES(?,?,?,?)",
                             (chat_id, "assistant", answer, now))
                conn.execute("UPDATE chats SET updated=? WHERE id=?", (now, chat_id))
                if not history:
                    conn.execute("UPDATE chats SET title=? WHERE id=?", (question[:64], chat_id))
            yield "data: " + json.dumps({"done": True, "created": now}) + "\n\n"
        except Exception:
            logger.exception("AI chat stream failed")
            yield "data: " + json.dumps({"error": "AI хариу өгөхөд алдаа гарлаа. Загварын холболтыг шалгана уу."}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })


@app.delete("/api/chats/{chat_id}")
def delete_chat(chat_id: str, request: Request):
    owned_chat(request, chat_id)
    with db() as conn:
        conn.execute("DELETE FROM chat_messages WHERE chat_id=?", (chat_id,))
        conn.execute("DELETE FROM chats WHERE id=?", (chat_id,))
    return {"ok": True}


@app.get("/api/studies/{study_id}/image/{name}")
def image(study_id: str, name: str, request: Request):
    study = assert_study_access(request, study_id)
    if name not in ("original", "result", "overlay", "organ-mask", "lesion-mask"):
        raise HTTPException(404, "Зураг олдсонгүй")
    folder = DATA / study_id
    generated = {"result": "result.png", "overlay": "overlay.png",
                 "organ-mask": "organ_mask.png", "lesion-mask": "lesion_mask.png"}
    if name == "original" and (folder / "viewer_original.png").is_file():
        path = folder / "viewer_original.png"
    else:
        path = folder / (study["source"] if name == "original" else generated[name])
    if not path.is_file():
        raise HTTPException(404, "Зураг олдсонгүй")
    return FileResponse(path)


@app.delete("/api/studies/{study_id}")
def delete_study(study_id: str, request: Request):
    study = assert_study_access(request, study_id)
    user = request.state.user
    if user["role"] != "doctor":
        with db() as conn:
            owned = conn.execute("SELECT 1 FROM owners WHERE study=? AND name=?",
                                 (study_id, user["name"])).fetchone()
        if not owned:
            raise HTTPException(403, "Энэ шинжилгээг устгах эрхгүй.")
    folder = DATA / study_id
    with db() as conn:
        conn.execute("DELETE FROM owners WHERE study=?", (study_id,))
        conn.execute("DELETE FROM studies WHERE id=?", (study_id,))
    if folder.exists():
        shutil.rmtree(folder)
    return {"ok": True, "id": study_id}


@app.get("/api/studies/{study_id}/organs")
def study_organs(study_id: str, request: Request):
    study = assert_study_access(request, study_id)
    if study["kind"] != "ct":
        return []
    path = DATA / study_id / "organs.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf8"))


@app.get("/api/studies/{study_id}/report.pdf")
def report_pdf(study_id: str, request: Request):
    study = assert_study_access(request, study_id)
    if study["status"] in ("processing", "error"):
        raise HTTPException(409, "Бэлэн болсон шинжилгээний тайланг татна уу")

    from io import BytesIO
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font_candidates = [
        Path(os.getenv("MEDSEG_PDF_FONT", "")),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    font_path = next((p for p in font_candidates if str(p) and p.is_file()), None)
    font_name = "Helvetica"
    if font_path:
        font_name = "MedSegUnicode"
        if font_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
            pdfmetrics.registerFontFamily(font_name, normal=font_name, bold=font_name,
                                          italic=font_name, boldItalic=font_name)

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm,
                            topMargin=18*mm, bottomMargin=18*mm, title=f"MedSegAssist {study_id}")
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="MNTitle", parent=styles["Title"], fontName=font_name,
                              textColor=colors.HexColor("#12324a"), fontSize=19, leading=24))
    styles.add(ParagraphStyle(name="MNBody", parent=styles["BodyText"], fontName=font_name,
                              fontSize=10, leading=15, spaceAfter=7))
    styles.add(ParagraphStyle(name="MNHead", parent=styles["Heading2"], fontName=font_name,
                              fontSize=12, leading=16, textColor=colors.HexColor("#087f82")))
    story = [Paragraph("MedSegAssist — AI дүрс шинжилгээний тайлан", styles["MNTitle"]), Spacer(1, 8*mm)]
    metadata = [
        ["Шинжилгээний ID", study["id"], "Төрөл", study["kind"].upper()],
        ["Огноо", study["created"], "Төлөв", study["status"]],
        ["Эрхтэн / бүс", study.get("organ", ""), "Боловсруулалт", f"{study.get('duration_ms', 0)} ms"],
        ["Хянасан эмч", study.get("reviewer") or "Хүлээгдэж буй", "Хяналтын огноо", study.get("reviewed_at") or "—"],
    ]
    table = Table(metadata, colWidths=[32*mm, 58*mm, 28*mm, 42*mm])
    table.setStyle(TableStyle([
        ("FONTNAME", (0,0), (-1,-1), font_name), ("FONTSIZE", (0,0), (-1,-1), 9),
        ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#edf5f7")),
        ("BACKGROUND", (2,0), (2,-1), colors.HexColor("#edf5f7")),
        ("GRID", (0,0), (-1,-1), .4, colors.HexColor("#d8e5e9")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"), ("PADDING", (0,0), (-1,-1), 7),
    ]))
    story += [table, Spacer(1, 6*mm)]
    folder = DATA / study_id
    original_image = folder / "viewer_original.png"
    result_image = folder / "result.png"
    if original_image.is_file() and result_image.is_file():
        pair = Table([[Image(str(original_image), width=80*mm, height=66*mm, kind="proportional"),
                       Image(str(result_image), width=80*mm, height=66*mm, kind="proportional")],
                      [Paragraph("Эх зураг", styles["MNBody"]),
                       Paragraph("Сегментчиллийн дүрс", styles["MNBody"])]],
                     colWidths=[84*mm, 84*mm])
        pair.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "MIDDLE"),
                                  ("ALIGN", (0,0), (-1,-1), "CENTER"),
                                  ("BOX", (0,0), (-1,0), .5, colors.HexColor("#d8e5e9"))]))
        story += [pair, Spacer(1, 4*mm)]
    elif result_image.is_file():
        story += [Image(str(result_image), width=170*mm, height=90*mm, kind="proportional"), Spacer(1, 4*mm)]
    story.append(Paragraph("AI загвар: U-Net + ResNet34 · судалгааны загвар", styles["MNBody"]))
    if study.get("genai_summary"):
        story.append(Paragraph("AI-ийн нэмэлт тайлбар", styles["MNHead"]))
        safe_summary = (study["genai_summary"].replace("&", "&amp;").replace("<", "&lt;")
                        .replace(">", "&gt;").replace("\n", "<br/>"))
        story.append(Paragraph(safe_summary, styles["MNBody"]))
    organ_info = folder / "organs.json"
    if organ_info.is_file():
        try:
            organs = json.loads(organ_info.read_text(encoding="utf8"))
            story.append(Paragraph("Зүслэгт харагдсан эрхтнүүд: " + ", ".join(o["mn"] for o in organs), styles["MNBody"]))
        except (OSError, ValueError, KeyError):
            pass
    story.append(Paragraph("Дүгнэлт", styles["MNHead"]))
    story.append(Paragraph((study["report"] or "Дүгнэлт оруулаагүй.").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>"), styles["MNBody"]))
    story.append(Paragraph("Илэрцийн жагсаалт", styles["MNHead"]))
    if study["findings"]:
        for finding in study["findings"]:
            text = (f"<b>{finding.get('mn', 'Илэрц')}</b> · {finding.get('where', 'Байршил тодорхойгүй')} · "
                    f"Загварын оноо: {float(finding.get('score', 0)):.2f} · Маскны давхцал: "
                    f"{finding.get('organ_pct', '—')}%")
            story.append(Paragraph(text, styles["MNBody"]))
    else:
        story.append(Paragraph("Тэмдэглэсэн бүс илрээгүй.", styles["MNBody"]))
    story += [Spacer(1, 4*mm), Paragraph(
        "Тайлбар: Загварын оноо нь эмнэлзүйн магадлал биш. Энэхүү судалгааны туслах үр дүнг эмч хянан, эцсийн дүгнэлтийг гаргана.",
        styles["MNBody"],
    )]
    doc.build(story)
    buffer.seek(0)
    return Response(
        content=buffer.getvalue(), media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="medseg-report-{study_id}.pdf"'},
    )


@app.post("/api/studies/{study_id}/decision")
def decision(study_id: str, request: Request, report: str = Form(...), status: str = Form(...)):
    study = assert_study_access(request, study_id)
    if request.state.user["role"] != "doctor":
        raise HTTPException(403, "Эмчийн эрх шаардлагатай")
    if study["status"] != "review" or status not in ("approved", "rejected"):
        raise HTTPException(409, "Шинжилгээний төлөв өөрчлөгдсөн байна")
    update(study_id, report=report, status=status,
           reviewer=request.state.user["name"],
           reviewed_at=local_timestamp(),
           review_decision=status)
    return get(study_id)


@app.post("/api/studies/{study_id}/retry")
def retry(study_id: str, request: Request):
    study = assert_study_access(request, study_id)
    if study["status"] != "error":
        raise HTTPException(409, "Зөвхөн алдаатай шинжилгээг дахин ажиллуулна")
    update(study_id, status="processing", error="")
    pool.submit(run, study_id)
    return get(study_id)


@app.get("/api/sample/{kind}")
def sample(kind: str):
    if kind not in ("xray", "mri", "us"):
        raise HTTPException(404)
    return FileResponse(ROOT / f"{kind}.jpg")


@app.get("/api/demo/{kind}")
def demo_result(kind: str):
    if kind not in ("ct", "mri", "xray", "us"):
        raise HTTPException(404)
    path = ROOT / "results" / "demo" / f"demo_{kind}.png"
    if not path.is_file():
        raise HTTPException(404, "Урьдчилан бэлтгэсэн жишээ олдсонгүй.")
    return FileResponse(path)


def ollama_status():
    url = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=1.2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return {"online": True, "models": [m.get("name", "") for m in payload.get("models", [])]}
    except (OSError, TimeoutError, urllib.error.URLError, ValueError):
        return {"online": False, "models": []}


@app.get("/api/system")
def system():
    models = Path(os.getenv("MEDSEG_MODELS", str(ROOT / "models")))
    keys = ("ct", "xray", "mri", "us")
    weights = {key: (models / f"unet_{key}_mc_guided.pt").is_file() and (models / f"unet_{key}_mc_guided.pt").stat().st_size > 1024*1024 for key in keys}
    details = {key: {"file": f"unet_{key}_mc_guided.pt",
                     "size_bytes": (models / f"unet_{key}_mc_guided.pt").stat().st_size if weights[key] else 0,
                     "classes": len(json.loads((ROOT / "results" / "names.json").read_text(encoding="utf8"))[key])}
               for key in keys}
    manifest={}
    if CLOUD_ONNX:
        root=Path(os.environ["MEDSEG_ONNX_DIR"])
        manifest=json.loads((root/"manifest.json").read_text())
        for key in keys:
            item=manifest.get(key,{})
            stage_files=item.get("stages",[])
            weights[key]=len(stage_files)==3 and all((root/f).is_file() for f in stage_files)
            details[key].update({"runtime":"ONNX FP32","verified_export":weights[key],"checkpoint_sha256":item.get("checkpoint_sha256"),"argmax_agreement":item.get("argmax_agreement")})
    # The status endpoint must not load the full torch runtime on a small host.
    torch = sys.modules.get("torch")
    device = "CUDA" if torch is not None and torch.cuda.is_available() else "CPU"
    with db() as conn:
        selected = conn.execute("SELECT value FROM app_settings WHERE key='ollama_model'").fetchone()
    return {"weights": weights, "models": details, "device": device,
            "architecture": "U-Net + ResNet34", "input_size": "256 × 256",
            "ollama": ollama_status(), "ollama_model": selected[0] if selected else os.getenv("OLLAMA_MODEL", "qwen2.5:3b"),
            "version": "1.2.0", "inference_runtime":"ONNX FP32" if CLOUD_ONNX else "PyTorch", "ct_requires_guide": CLOUD_ONNX, "xray_guide_ready": bool(manifest.get("xray_guide",{}).get("stages")) if CLOUD_ONNX else True}


@app.post("/api/system/ollama-model")
def set_ollama_model(payload: dict, request: Request):
    if request.state.user["role"] != "doctor":
        raise HTTPException(403, "Эмчийн эрх шаардлагатай.")
    model_name = str(payload.get("model", ""))[:80]
    installed = ollama_status()["models"]
    if model_name not in installed:
        raise HTTPException(400, "Сонгосон Ollama загвар суусан загварын жагсаалтад алга.")
    with db() as conn:
        conn.execute("INSERT INTO app_settings(key,value) VALUES('ollama_model',?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (model_name,))
    return {"model": model_name}


@app.get("/api/metrics")
def metrics():
    with open(ROOT / "results" / "results_mc.csv", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


@app.get("/api/research")
def research_data():
    def rows(name):
        with open(ROOT / "results" / name, encoding="utf-8-sig") as source:
            return list(csv.DictReader(source))
    summary = rows("test_summary.csv")
    detail = rows("results_mc.csv")
    counts = {}
    for row in detail:
        kind = row.get("зураг", "")
        try:
            counts[kind] = int(row.get("train", 0)) + int(row.get("test", 0))
        except (TypeError, ValueError):
            pass
    unique_counts = {}
    for row in detail:
        kind = row.get("зураг", "")
        try:
            unique_counts[kind] = max(unique_counts.get(kind, 0), int(row.get("train", 0)) + int(row.get("test", 0)))
        except (TypeError, ValueError):
            pass
    return {"summary": summary, "models": detail, "modalities": unique_counts,
            "total_examples": sum(unique_counts.values())}


@app.get("/api/gallery/{kind}")
def gallery(kind: str):
    if kind not in ("ct", "xray", "mri", "us"):
        raise HTTPException(404)
    return FileResponse(ROOT / f"{kind}.jpg")


from accounts import install
install(app, db)


@app.get("/api/health")
def health():
    if CLOUD_ONNX:
        manifest=json.loads((Path(os.environ["MEDSEG_ONNX_DIR"])/"manifest.json").read_text())
        return {"status":"ok","version":"onnx-split-v1","models":{k:bool(manifest.get(k,{}).get("stages")) for k in ("mri","us","xray","ct")},"xray_guide":bool(manifest.get("xray_guide",{}).get("stages"))}
    return {"status":"ok","version":"local-pytorch"}


@app.get("/features.js")
def features_script():
    content = (ROOT / "static" / "features.js").read_text(encoding="utf-8")
    return Response(content=content, media_type="application/javascript; charset=utf-8")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    favicon_file = ROOT / "static" / "favicon.ico"
    if favicon_file.exists():
        return FileResponse(favicon_file, media_type="image/x-icon")
    svg = (ROOT / "static" / "favicon.svg").read_text(encoding="utf-8")
    return Response(content=svg, media_type="image/svg+xml")


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="ui")


