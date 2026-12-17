from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import csv
import json
import os
import shutil
import sqlite3
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("MEDSEG_DATA", str(ROOT / "data")))
DATA.mkdir(parents=True, exist_ok=True)
app = FastAPI(title="MedSegAssist")
pool = ThreadPoolExecutor(max_workers=1)
MAX_UPLOAD = 500 * 1024 * 1024
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".dcm"}


def db():
    conn = sqlite3.connect(DATA / "studies.db")
    conn.row_factory = sqlite3.Row
    return conn


with db() as conn:
    conn.execute("""CREATE TABLE IF NOT EXISTS studies(
        id TEXT PRIMARY KEY, kind TEXT, organ TEXT, created TEXT, status TEXT,
        source TEXT, findings TEXT, report TEXT, error TEXT
    )""")
    conn.execute("UPDATE studies SET status='error', error='Сервер дахин ассан' WHERE status='processing'")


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


def run(study_id):
    try:
        import inference
        study = get(study_id)
        findings = inference.analyze(
            str(DATA / study_id / study["source"]), study["kind"], study["organ"],
            str(DATA / study_id / "result.png"),
        )
        update(
            study_id, status="review", findings=json.dumps(findings, ensure_ascii=False),
            report=create_report(study, findings), error="",
        )
    except Exception as exc:
        update(study_id, status="error", error=str(exc))


def assert_study_access(request, study_id):
    user = request.state.user
    if user["role"] == "user":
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
    if request.state.user["role"] == "user":
        with db() as conn:
            ids = [study_id for study_id in ids if conn.execute(
                "SELECT 1 FROM owners WHERE study=? AND name=?",
                (study_id, request.state.user["name"]),
            ).fetchone()]
    return [get(study_id) for study_id in ids]


@app.post("/api/studies")
def create(request: Request, kind: str = Form(...), organ: str = Form("элэг"), file: UploadFile = File(...)):
    if kind not in ("ct", "mri", "us", "xray"):
        raise HTTPException(400, "Шинжилгээний төрлийг сонгоно уу")
    name = (file.filename or "").lower()
    ext = ".nii.gz" if name.endswith(".nii.gz") else Path(name).suffix
    is_ct_volume = ext in (".nii", ".nii.gz")
    if (kind == "ct" and not is_ct_volume) or (kind != "ct" and ext not in IMAGE_EXTENSIONS):
        raise HTTPException(400, "Файлын төрөл таарахгүй байна. CT бол .nii эсвэл .nii.gz эзлэхүүн файл сонгоно. Рентген, MRI, хэт авианд PNG, JPG, BMP, TIFF, WebP эсвэл DICOM зураг сонгоно уу.")

    study_id = uuid.uuid4().hex[:10]
    folder = DATA / study_id
    folder.mkdir()
    source = "input" + ext
    size = 0
    try:
        with open(folder / source, "wb") as target:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Файлын дээд хэмжээ 500 MB")
                target.write(chunk)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    created = datetime.now().astimezone().isoformat(timespec="minutes")
    with db() as conn:
        conn.execute(
            "INSERT INTO studies VALUES(?,?,?,?,?,?,?,?,?)",
            (study_id, kind, organ, created, "processing", source, "[]", "", ""),
        )
        conn.execute("INSERT INTO owners VALUES(?,?)", (study_id, request.state.user["name"]))
    pool.submit(run, study_id)
    return get(study_id)


@app.get("/api/studies/{study_id}")
def detail(study_id: str, request: Request):
    return assert_study_access(request, study_id)


@app.get("/api/studies/{study_id}/image/{name}")
def image(study_id: str, name: str, request: Request):
    study = assert_study_access(request, study_id)
    if name not in ("original", "result"):
        raise HTTPException(404, "Зураг олдсонгүй")
    path = DATA / study_id / (study["source"] if name == "original" else "result.png")
    if not path.is_file():
        raise HTTPException(404, "Зураг олдсонгүй")
    return FileResponse(path)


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
    story = [Paragraph("MedSegAssist · Шинжилгээний тайлан", styles["MNTitle"]), Spacer(1, 8*mm)]
    metadata = [
        ["Шинжилгээний ID", study["id"], "Төрөл", study["kind"].upper()],
        ["Огноо", study["created"], "Төлөв", study["status"]],
    ]
    table = Table(metadata, colWidths=[35*mm, 55*mm, 25*mm, 45*mm])
    table.setStyle(TableStyle([
        ("FONTNAME", (0,0), (-1,-1), font_name), ("FONTSIZE", (0,0), (-1,-1), 9),
        ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#edf5f7")),
        ("BACKGROUND", (2,0), (2,-1), colors.HexColor("#edf5f7")),
        ("GRID", (0,0), (-1,-1), .4, colors.HexColor("#d8e5e9")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"), ("PADDING", (0,0), (-1,-1), 7),
    ]))
    story += [table, Spacer(1, 6*mm)]
    result_image = DATA / study_id / "result.png"
    if result_image.is_file():
        story += [Image(str(result_image), width=170*mm, height=90*mm, kind="proportional"), Spacer(1, 4*mm)]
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
    if request.state.user["role"] not in ("admin", "doctor"):
        raise HTTPException(403, "Эмчийн эрх шаардлагатай")
    if study["status"] != "review" or status not in ("approved", "rejected"):
        raise HTTPException(409, "Шинжилгээний төлөв өөрчлөгдсөн байна")
    update(study_id, report=report, status=status)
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


@app.get("/api/system")
def system():
    models = Path(os.getenv("MEDSEG_MODELS", str(ROOT / "models")))
    return {"weights": {key: (models / f"unet_{key}_mc_guided.pt").is_file()
                         for key in ("ct", "xray", "mri", "us")}}


@app.get("/api/metrics")
def metrics():
    with open(ROOT / "results" / "results_mc.csv", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


@app.get("/api/gallery/{kind}")
def gallery(kind: str):
    if kind not in ("ct", "xray", "mri", "us"):
        raise HTTPException(404)
    return FileResponse(ROOT / f"{kind}.jpg")


from accounts import install
install(app, db)


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="ui")
