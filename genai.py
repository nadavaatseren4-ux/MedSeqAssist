"""Fast, streaming Ollama integration for multilingual research explanations."""
import json
import os
import re
import time
import urllib.error
import urllib.request

SYSTEM_PROMPT = (
    "You are MedSegAssist, a helpful multilingual assistant for general questions and medical imaging research. "
    "Reply in the same language as the user's latest question. "
    "If Mongolian is typed with Latin letters, recognize it as Mongolian and answer in natural Mongolian "
    "Cyrillic; do not switch to Kyrgyz, Kazakh, or Russian unless explicitly requested. For other languages, "
    "reply in that language. Be direct and useful, usually two to four short sentences. Explain technical terms simply. "
    "Use conversation history when relevant. If there is no selected case, answer general questions normally. "
    "If the question is unclear, ask one brief follow-up instead of guessing. Never invent case findings, "
    "measurements, diagnoses, or probabilities. A model score is not a clinical probability. This is a research aid, not "
    "a diagnosis; a qualified clinician makes the final interpretation."
)
MONGOLIAN_LATIN_CUES = {
    "nadad", "nad", "buh", "ymar", "yu", "yuu", "gej", "baina", "bna", "boloh",
    "bolno", "bolj", "hiih", "hiij", "tailbar", "tailbarla", "hariul", "hariulaach",
    "mongol", "mongoloor", "yaj", "heregtei", "hereglegch", "ajillah", "ajil", "og",
    "ug", "tgd", "oor", "zurag", "shinjilgee", "tailan", "emch", "orchuul", "asuu",
    "tuslah", "bich", "odoo", "hurdan", "ene", "ter", "nemeh", "tavih", "ustga",
    "gargaj", "goy", "ijilhen", "bh", "bgaa", "bga", "yum", "ntr", "dotor",
}
MONGOLIAN_WORDS = {
    "nadad": "надад", "buh": "бүх", "bvh": "бүх", "ymar": "ямар", "ymr": "ямар",
    "yu": "юу", "yuu": "юу", "gej": "гэж", "gedeg": "гэдэг", "gedgiig": "гэдгийг",
    "baina": "байна", "bna": "байна", "bgaa": "байгаа", "bga": "байгаа", "bgaag": "байгааг",
    "boloh": "болох", "bolno": "болно", "bolj": "болж", "hiih": "хийх", "hiij": "хийж",
    "tailbar": "тайлбар", "tailbarla": "тайлбарла", "hariul": "хариул", "hariulaach": "хариулаач",
    "mongol": "монгол", "mongoloor": "монголоор", "neg": "нэг", "oguulber": "өгүүлбэр",
    "oguulbereer": "өгүүлбэрээр", "ve": "вэ", "uu": "үү", "mon": "мөн", "oor": "өөр",
    "heregtei": "хэрэгтэй", "hereglegch": "хэрэглэгч", "ajillah": "ажиллах", "zurag": "зураг",
    "dice": "Dice", "score": "оноо",
    "shinjilgee": "шинжилгээ", "tailan": "тайлан", "emch": "эмч", "orchuul": "орчуул",
    "tuslah": "туслах", "bich": "бич", "odoo": "одоо", "hurdan": "хурдан", "ene": "энэ",
    "ter": "тэр", "nemeh": "нэмэх", "tavih": "тавих", "ustga": "устга", "gargaj": "гаргаж",
    "goy": "гоё", "ijilhen": "ижилхэн", "textiin": "текстийн", "fontiig": "фонтыг",
    "ewteihn": "эвтэйхэн", "unshij": "уншиж", "harhad": "харахад", "bolgo": "болго",
    "emnelegiin": "эмнэлгийн", "oruulj": "оруулж", "og": "өг", "hetrhii": "хэтэрхий",
    "hoosn": "хоосон", "iluu": "илүү", "nudend": "нүдэнд", "dulaahan": "дулаахан",
    "goymsog": "гоёмсог", "hargduulah": "харагдуулах", "hihed": "хийхэд", "torliin": "төрлийн",
    "zuil": "зүйл", "ntr": "гэх мэт", "dotor": "дотор", "bgaas": "байгаагаас", "bh": "байх",
}
LATIN_DIGRAPHS = {"sh": "ш", "ch": "ч", "ts": "ц", "kh": "х", "zh": "ж", "yo": "ё", "yu": "ю", "ya": "я", "ye": "е", "ai": "ай", "ee": "ээ", "oo": "оо"}
LATIN_LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", "абцдэфгхижклмнопркстуввхйз"))


def _romanized_mongolian(text):
    if any("\u0400" <= char <= "\u04ff" for char in text):
        return False
    words = set(re.findall(r"[a-z]+", text.lower()))
    return len(words & MONGOLIAN_LATIN_CUES) >= 2


def _latin_mongolian_word(word):
    lower = word.lower()
    if lower in MONGOLIAN_WORDS:
        return MONGOLIAN_WORDS[lower]
    result = []
    i = 0
    while i < len(lower):
        pair = lower[i:i + 2]
        if pair in LATIN_DIGRAPHS:
            result.append(LATIN_DIGRAPHS[pair])
            i += 2
        else:
            result.append(LATIN_LETTERS.get(lower[i], lower[i]))
            i += 1
    return "".join(result)


def _normalize_romanized_mongolian(text):
    if not _romanized_mongolian(text):
        return text
    return re.sub(r"[A-Za-z]+", lambda match: _latin_mongolian_word(match.group()), text)


def _language_hint(question):
    if _romanized_mongolian(question):
        return (
            "LANGUAGE REQUIREMENT: This is Mongolian written informally with Latin letters. "
            "Understand it as Mongolian, do not repeat or translate the question, and answer only "
            "in natural Mongolian Cyrillic. Do not answer in Uzbek, Kyrgyz, Kazakh, Russian, or English.\n\n"
        )
    mongolian_cues = ("юу", "вэ", "байна", "хэрхэн", "шинжилгээ", "хариул", "гэж", "тайлбар", "эмнэлгийн", "болно")
    lowered = question.lower()
    if any(cue in lowered for cue in mongolian_cues):
        return "LANGUAGE REQUIREMENT: The question is in Mongolian Cyrillic. Answer only in Mongolian Cyrillic, not English.\n\n"
    return ""


def _clarification(question, context):
    """Avoid fabricated case descriptions when a user only asks for an explanation."""
    if isinstance(context, str):
        try:
            context = json.loads(context)
        except (TypeError, ValueError):
            context = {}
    if (context or {}).get("analysis"):
        return None
    normalized = re.sub(r"[\s.!?…]+", " ", question.lower()).strip()
    vague = {
        "тайлбар авъя", "тайлбар өгөөч", "тайлбарлаач", "тайлбарлаад өг",
        "тайлбарлаж өг", "тайлбар хэрэгтэй", "explain", "please explain",
        "explain please", "tell me more", "what does this mean",
    }
    is_romanized = _romanized_mongolian(question)
    if normalized in vague or normalized in {"tailbar avya", "tailbarlaad og", "tailbarlaach"}:
        if is_romanized or normalized.startswith("tailbar"):
            return "Юуг тайлбарлуулах вэ? Шинжилгээг сонгох эсвэл асуултаа тодруулж бичнэ үү."
        if any("\u0400" <= char <= "\u04ff" for char in question):
            return "Юуг тайлбарлуулах вэ? Шинжилгээг сонгох эсвэл асуултаа тодруулж бичнэ үү."
        return "What would you like me to explain? Select a study or add a little more detail."
    return None


def _quick_answer(question):
    """Return immediate, checked explanations for common imaging terms."""
    lowered = question.lower()
    is_mongolian = _romanized_mongolian(question) or _language_hint(question).startswith(
        "LANGUAGE REQUIREMENT: The question is in Mongolian"
    )
    if "dice" in lowered and any(term in lowered for term in ("score", "оноо", "үзүүлэлт", "metric", "гэж юу", "what is")):
        if is_mongolian:
            return "Dice оноо нь загварын тэмдэглэсэн хэсэг бодит тэмдэглэгээтэй хэр зэрэг давхцсаныг харуулна. 1-д ойр байх тусам давхцал сайн; энэ нь өвчний магадлал биш."
        return "The Dice score measures how much a model’s segmented region overlaps the reference mask. A score closer to 1 means stronger overlap; it is not a probability of disease."
    if any(term in lowered for term in ("сегментчил", "segmentation")) and any(term in lowered for term in ("гэж юу", "юу вэ", "what is", "meaning")):
        if is_mongolian:
            return "Сегментчилэл нь зураг доторх эрхтэн эсвэл сонирхож буй хэсгийг маскаар ялгаж харуулдаг. Загварын маск нь эмчийн эцсийн дүгнэлт биш."
        return "Segmentation marks selected structures in an image with a mask so they can be viewed and measured. A model mask is not a clinician’s final interpretation."
    return None


def _request(question, context, model, timeout, stream):
    host = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    context_text = json.dumps(context or {}, ensure_ascii=False) if not isinstance(context, str) else context[:12000]
    language_hint = _language_hint(question)
    question_text = question[:2000]
    if _romanized_mongolian(question):
        question_text = (
            "Question in Mongolian Cyrillic: " + _normalize_romanized_mongolian(question) + "\n"
            "Give the answer directly in Mongolian Cyrillic. Do not repeat the question."
        )
    case_context = context.get("analysis") if isinstance(context, dict) else None
    case_instruction = ""
    if case_context:
        case_instruction = (
            "SELECTED-CASE REQUIREMENT: The user has selected a specific study. "
            "Use only the supplied case context, especially findings and report. Explain the selected "
            "study in useful detail (normally 5-8 short sections or paragraphs), covering: what was analyzed, "
            "which findings are present and where, what the reported model output does and does not mean, "
            "important uncertainties and limitations, and why clinician review is required. Do not invent "
            "measurements, diagnoses, anatomy, or findings absent from the context.\n\n"
        )
        language_hint = language_hint + case_instruction
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{language_hint}Case context (JSON):\n{context_text}\n\nQuestion:\n{question_text}"},
        ],
        "stream": stream,
        "keep_alive": "10m",
        "options": {"temperature": 0.2, "num_predict": 512 if case_context else 192, "num_ctx": 4096 if case_context else 3072},
    }).encode("utf-8")
    req = urllib.request.Request(host + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    return urllib.request.urlopen(req, timeout=timeout)


def _settings(model):
    return model or os.getenv("OLLAMA_MODEL", "qwen2.5:3b"), max(5, min(int(os.getenv("OLLAMA_TIMEOUT", "120")), 300))


def _open_with_retry(question, context, model, timeout, stream):
    candidates = [model]
    if model != "qwen2.5:3b":
        candidates.append("qwen2.5:3b")

    last_error = None
    for candidate_index, candidate in enumerate(candidates):
        attempts = 3 if candidate_index == 0 else 2
        for attempt in range(attempts):
            try:
                return _request(question, context, candidate, timeout, stream)
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code != 503:
                    raise
            except (OSError, TimeoutError, urllib.error.URLError) as exc:
                last_error = exc
            if attempt < attempts - 1 or candidate_index < len(candidates) - 1:
                time.sleep(1 + attempt)

    if last_error:
        raise last_error
    raise RuntimeError("Ollama request failed.")


def stream(question, context=None, model=None):
    """Yield text fragments as soon as Ollama produces them."""
    clarification = _clarification(question, context)
    if clarification:
        yield clarification
        return
    quick_answer = _quick_answer(question)
    if quick_answer:
        yield quick_answer
        return
    model, timeout = _settings(model)
    with _open_with_retry(question, context, model, timeout, True) as response:
        for line in response:
            if not line.strip():
                continue
            event = json.loads(line.decode("utf-8"))
            fragment = str(event.get("message", {}).get("content", ""))
            if fragment:
                yield fragment
            if event.get("done"):
                break


def generate(question, context=None, model=None):
    clarification = _clarification(question, context)
    if clarification:
        return clarification
    quick_answer = _quick_answer(question)
    if quick_answer:
        return quick_answer
    model, timeout = _settings(model)
    with _open_with_retry(question, context, model, timeout, False) as response:
        payload = json.loads(response.read().decode("utf-8"))
    answer = str(payload.get("message", {}).get("content", "")).strip()
    if not answer:
        raise RuntimeError("Ollama returned an empty response.")
    return answer
