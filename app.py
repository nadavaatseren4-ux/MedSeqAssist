
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import sqlite3
import json
import uuid
import datetime
import shutil
import os

ROOT = Path(__file__).resolve().parent

DATA = Path(os.getenv("MEDSEG_DATA", str(ROOT / "data")))
DATA.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="MedSegAssist API")
pool = ThreadPoolExecutor(max_workers=1)


# ==========================================
# CORS - VERCEL + RENDER
# ==========================================

allowed_origins = [
    "https://med-seq-assist.vercel.app",
    "https://medsegassist-backend.onrender.com",
    "http://localhost:3000",
    "http://localhost:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

extra_origins = os.getenv("MEDSEG_ORIGINS", "")

allowed_origins.extend(
    x.strip().rstrip("/")
    for x in extra_origins.split(",")
    if x.strip()
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(allowed_origins)),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/api/health")
def health():
    return {"status": "ok"}


# ==========================================
# SQLITE DATABASE
# ==========================================

def db():
    c = sqlite3.connect(DATA / "studies.db")
    c.row_factory = sqlite3.Row
    return c


with db() as c:
    c.execute("""
        CREATE TABLE IF NOT EXISTS studies(
            id TEXT PRIMARY KEY,
            kind TEXT,
            organ TEXT,
            created TEXT,
            status TEXT,
            source TEXT,
            findings TEXT,
            report TEXT,
            error TEXT
        )
    """)

    c.execute(
        "UPDATE studies SET status='error', "
        "error='Сервер дахин ассан' "
        "WHERE status='processing'"
    )


def update(i, **kw):
    with db() as c:
        c.execute(
            "UPDATE studies SET "
            + ",".join(k + "=?" for k in kw)
            + " WHERE id=?",
            (*kw.values(), i)
        )


def get(i):
    with db() as c:
        r = c.execute(
            "SELECT * FROM studies WHERE id=?",
            (i,)
        ).fetchone()

    if not r:
        raise HTTPException(404)

    d = dict(r)
    d["findings"] = json.loads(d["findings"] or "[]")

    return d


# ==========================================
# ML INFERENCE
# ==========================================

def run(i):
    try:
        import inference

        r = get(i)

        fs = inference.analyze(
            str(DATA / i / r["source"]),
            r["kind"],
            r["organ"],
            str(DATA / i / "result.png")
        )

        report = (
            "AI урьдчилсан үр дүн. "
            + (
                "; ".join(
                    f"{f['mn']} — {f['where']}, "
                    f"загварын оноо {f['score']:.2f}"
                    for f in fs
                )
                if fs else
                "Загвар тэмдэглэх бүс илрүүлээгүй. "
                "Энэ нь эмгэггүйг батлахгүй."
            )
            + " Эцсийн үнэлгээг эмч хийнэ."
        )

        update(
            i,
            status="review",
            findings=json.dumps(fs, ensure_ascii=False),
            report=report,
            error=""
        )

    except Exception as e:
        update(
            i,
            status="error",
            error=str(e)
        )


# ==========================================
# GET ALL STUDIES
# ==========================================

@app.get("/api/studies")
def studies():
    with db() as c:
        ids = [
            r[0]
            for r in c.execute(
                "SELECT id FROM studies "
                "ORDER BY created DESC"
            )
        ]

    return [get(i) for i in ids]


# ==========================================
# CREATE STUDY
# ==========================================

@app.post("/api/studies")
def create(
    kind: str = Form(...),
    organ: str = Form("элэг"),
    file: UploadFile = File(...)
):

    if kind not in ("ct", "mri", "us", "xray"):
        raise HTTPException(400, "Төрөл буруу")

    name = (file.filename or "").lower()

    ext = next(
        (
            x for x in (
                ".nii.gz",
                ".nii",
                ".png",
                ".jpg",
                ".jpeg"
            )
            if name.endswith(x)
        ),
        None
    )

    if ext is None or (
        (kind == "ct") !=
        (ext in (".nii", ".nii.gz"))
    ):
        raise HTTPException(
            400,
            "CT: NIfTI; бусад: PNG/JPG"
        )

    i = uuid.uuid4().hex[:10]

    folder = DATA / i
    folder.mkdir()

    source = "input" + ext

    try:
        with open(folder / source, "wb") as f:
            n = 0

            while chunk := file.file.read(1024 * 1024):
                n += len(chunk)

                if n > 500 * 1024 * 1024:
                    raise HTTPException(
                        413,
                        "500 MB хязгаар"
                    )

                f.write(chunk)

    except Exception:
        shutil.rmtree(folder)
        raise

    with db() as c:
        c.execute(
            "INSERT INTO studies VALUES(?,?,?,?,?,?,?,?,?)",
            (
                i,
                kind,
                organ,
                datetime.datetime.now().isoformat(
                    timespec="minutes"
                ),
                "processing",
                source,
                "[]",
                "",
                ""
            )
        )

    pool.submit(run, i)

    return get(i)


# ==========================================
# STUDY DETAIL
# ==========================================

@app.get("/api/studies/{i}")
def detail(i: str):
    return get(i)


# ==========================================
# ORIGINAL AND RESULT IMAGES
# ==========================================

@app.get("/api/studies/{i}/image/{name}")
def image(i: str, name: str):

    if name not in ("original", "result"):
        raise HTTPException(404)

    r = get(i)

    p = DATA / i / (
        r["source"]
        if name == "original"
        else "result.png"
    )

    if not p.is_file():
        raise HTTPException(404)

    return FileResponse(p)


# ==========================================
# DOCTOR DECISION
# ==========================================

@app.post("/api/studies/{i}/decision")
def decision(
    i: str,
    report: str = Form(...),
    status: str = Form(...)
):

    if (
        get(i)["status"] != "review"
        or status not in ("approved", "rejected")
    ):
        raise HTTPException(409)

    update(
        i,
        report=report,
        status=status
    )

    return get(i)


# ==========================================
# RETRY STUDY
# ==========================================

@app.post("/api/studies/{i}/retry")
def retry(i: str):

    if get(i)["status"] != "error":
        raise HTTPException(409)

    update(
        i,
        status="processing",
        error=""
    )

    pool.submit(run, i)

    return get(i)


# ==========================================
# SAMPLE IMAGES
# ==========================================

@app.get("/api/sample/{kind}")
def sample(kind: str):

    if kind not in ("xray", "mri", "us"):
        raise HTTPException(404)

    return FileResponse(
        ROOT / (kind + ".jpg")
    )


# ==========================================
# STATIC FRONTEND
# ==========================================

app.mount(
    "/",
    StaticFiles(
        directory=ROOT / "static",
        html=True
    ),
    name="ui"
)
