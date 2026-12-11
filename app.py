import os, json, base64, re, math
from typing import Optional
import httpx
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="AI Pattern Studio")
app.mount("/static", StaticFiles(directory="static"), name="static")

MAX_IMAGE_BYTES = 12 * 1024 * 1024
PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9.,\s+\-]+$")

def extract_json(text: str):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The AI did not return valid JSON.")
    return json.loads(text[start:end + 1])

async def ask_gemini(prompt: str, image_data: str, mime: str):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "أضيفي GEMINI_API_KEY في إعدادات الاستضافة أولاً.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {
        "contents": [{"parts": [{"text": prompt},
            {"inline_data": {"mime_type": mime, "data": image_data}}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}
    }
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, json=payload)
    if r.status_code >= 400:
        raise HTTPException(502, "تعذر الاتصال بخدمة Gemini: " + r.text[:500])
    try:
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        raise HTTPException(502, "لم تصل استجابة مفهومة من Gemini.")

async def ask_openai(prompt: str, image_data: str, mime: str):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "أضيفي OPENAI_API_KEY في إعدادات الاستضافة أولاً.")
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    payload = {"model": model, "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_data}"}}
        ]}]}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post("https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"}, json=payload)
    if r.status_code >= 400:
        raise HTTPException(502, "تعذر الاتصال بخدمة الذكاء الاصطناعي: " + r.text[:500])
    try:
        return r.json()["choices"][0]["message"]["content"]
    except Exception:
        raise HTTPException(502, "لم تصل استجابة مفهومة من OpenAI.")

async def vision(prompt, raw, mime):
    b64 = base64.b64encode(raw).decode()
    provider = os.getenv("AI_PROVIDER", "gemini").lower()
    if provider == "openai":
        return await ask_openai(prompt, b64, mime)
    return await ask_gemini(prompt, b64, mime)

@app.get("/", response_class=HTMLResponse)
async def home():
    return open("static/index.html", encoding="utf-8").read()

@app.post("/api/analyze")
async def analyze(image: UploadFile = File(...)):
    raw = await image.read()
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "الصورة فارغة أو أكبر من 12 ميجابايت.")
    mime = image.content_type or "image/jpeg"
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(400, "استخدمي صورة JPG أو PNG أو WEBP.")
    prompt = """حلّل صورة الملابس بصرياً وأرجع JSON فقط.
المفاتيح: garment_type, silhouette, visible_details, likely_pattern_pieces,
construction_features, confidence_notes, missing_information.
اكتب بالعربية. اذكر ما تراه فقط، وافصل بوضوح بين المرئي والاستنتاج.
حدّد شكل الجسم الأمامي والخلفي المتوقع، نوع الكم والياقة والفتحات والجيوب
والقصات والبنس والكسرات والكشكشة والسوست والأزرار والبطانة إن ظهرت.
لا تخمّن القياسات أو تفاصيل الظهر غير الظاهرة. إذا لم تستطع تحديد شيء فاكتب غير واضح."""
    answer = await vision(prompt, raw, mime)
    try:
        return extract_json(answer)
    except Exception:
        raise HTTPException(502, "تعذر قراءة تحليل الصورة. جرّبي صورة كاملة وواضحة.")

def validate_path(path, w, h, label):
    path = str(path or "").strip()
    if len(path) > 20000 or not PATH_RE.fullmatch(path):
        raise ValueError(f"مسار غير صالح في القطعة: {label}")
    if not path[:1].upper() == "M" or not path.upper().rstrip().endswith("Z"):
        raise ValueError(f"محيط القطعة يجب أن يبدأ بـ M وينتهي بـ Z: {label}")
    # Ensure numeric coordinates are not wildly outside the declared piece canvas.
    nums = [float(x) for x in re.findall(r"(?<![A-Za-z])[-+]?(?:\d*\.)?\d+", path)]
    if len(nums) < 8 or any(not math.isfinite(n) for n in nums):
        raise ValueError(f"إحداثيات غير كافية أو غير صالحة: {label}")
    # This is a conservative sanity check; curve control points may approach the edge.
    if any(n < -2 or n > max(w, h) + 2 for n in nums):
        raise ValueError(f"إحداثيات خارج حدود القطعة: {label}")
    return path

@app.post("/api/pattern")
async def pattern(image: UploadFile = File(...), analysis: str = Form(...),
                  bust: Optional[float] = Form(None), waist: Optional[float] = Form(None),
                  hip: Optional[float] = Form(None), shoulder: Optional[float] = Form(None),
                  garment_length: Optional[float] = Form(None), sleeve_length: Optional[float] = Form(None),
                  seam_allowance: float = Form(1.0)):
    raw = await image.read()
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "الصورة فارغة أو أكبر من 12 ميجابايت.")
    mime = image.content_type or "image/jpeg"
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(400, "استخدمي صورة JPG أو PNG أو WEBP.")
    try:
        details = json.loads(analysis)
    except Exception:
        raise HTTPException(400, "بيانات التحليل غير صالحة.")
    measurements = {k: v for k, v in {
        "bust_cm": bust, "waist_cm": waist, "hip_cm": hip,
        "shoulder_cm": shoulder, "garment_length_cm": garment_length,
        "sleeve_length_cm": sleeve_length}.items() if v is not None}
    if not 0 <= seam_allowance <= 3:
        raise HTTPException(400, "بدل الخياطة يجب أن يكون بين 0 و3 سم.")

    prompt = f"""أنت مساعد متخصص في إعداد مسودات باترون الملابس. حلّل الصورة وبيانات القياس
ثم أعد JSON فقط بهذا الهيكل:
{{
 "title":"اسم التصميم",
 "units":"mm",
 "pieces":[
  {{"name":"اسم القطعة","width_mm":300,"height_mm":500,
    "cut_path":"M ... Z","stitch_path":"M ... Z",
    "grainline":[[150,20],[150,480]],
    "notches":[[20,100],[280,100]],
    "cut":"Cut 2 mirror","fabric":"main"}}
 ],
 "construction_notes":["..."],
 "limitations":["..."],
 "assumptions":["..."]
}}

متطلبات مهمة:
- استنتج عائلة الملابس وتفاصيلها من التحليل والصورة؛ لا تعتمد على قائمة مغلقة.
- كل قطعة في pieces جزء مستقل قابل للقص، وليس رسماً ظلياً للثوب كاملاً.
- استخدم أسماء قطع واضحة: أمام جسم، خلف جسم، كم، ياقة، كُف، جيب، حزام، كابيشو، رجل أمامية/خلفية، بطانة... حسب التصميم فقط.
- اجعل لكل قطعة محيطاً مغلقاً واقعياً باستخدام منحنيات Bézier عند الحاجة؛ لا تستخدم مستطيلاً عاماً للجسم أو الكم.
- cut_path هو خط القص الخارجي متضمناً بدل الخياطة المحدد. stitch_path هو خط الخياطة الداخلي. لا تساوِ بينهما.
- بدل الخياطة المطلوب {seam_allowance} سم = {seam_allowance*10} مم. حافظ على هذا الفرق حول المحيط حيث يمكن هندسياً، واذكر أي حافة لا ينطبق عليها البدل.
- المساران داخل مساحة القطعة، يبدأان M وينتهيان Z، بوحدات mm، ولا تستخدم أوامر SVG أخرى.
- width_mm وheight_mm هما حدود اللوحة الفعلية لكل قطعة، وليسا قياس الجسم.
- grainline نقطتان داخل القطعة. notches نقاط على حافة الخياطة/التركيب.
- اجعل أطوال الحواف التي ستُخاط معاً متوافقة قدر الإمكان، واذكر أي تجميع/توسيع/كشكشة مقصودة.
- القياسات المتاحة بالسنتيمتر: {json.dumps(measurements, ensure_ascii=False)}.
- تحليل الصورة: {json.dumps(details, ensure_ascii=False)}.
- لا تخترع قياسات مفقودة ولا تدّعِ أن الظهر أو البطانة أو تفاصيل مخفية معروفة.
- إذا نقصت قياسات أساسية، اذكرها في limitations واكتب أن الناتج مسودة غير معتمدة للقص.
- لا تدّعِ الدقة الإنتاجية أو الملاءمة المضمونة. أعد JSON فقط."""

    answer = await vision(prompt, raw, mime)
    try:
        data = extract_json(answer)
        svg = make_svg(data, seam_allowance)
        return Response(content=svg, media_type="image/svg+xml",
            headers={"Content-Disposition": 'attachment; filename="pattern_draft.svg"'})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, "المسودة لم تجتز فحص الباترون: " + str(e)[:240])

def make_svg(data, seam_allowance):
    pieces = data.get("pieces") or []
    if len(pieces) < 2:
        raise ValueError("يجب أن تحتوي المسودة على قطعتين منفصلتين على الأقل.")
    gap, margin, max_row_width = 35, 20, 900
    parsed = []
    for p in pieces:
        name = str(p.get("name", "قطعة باترون"))
        w, h = float(p["width_mm"]), float(p["height_mm"])
        if not (0 < w <= 3000 and 0 < h <= 3000):
            raise ValueError(f"أبعاد غير منطقية للقطعة: {name}")
        cut_path = validate_path(p.get("cut_path"), w, h, name + " - القص")
        stitch_path = validate_path(p.get("stitch_path"), w, h, name + " - الخياطة")
        parsed.append((p, w, h, cut_path, stitch_path))

    rows, x, y, row_h = [], margin, margin, 0
    placements = []
    for p, w, h, cut_path, stitch_path in parsed:
        if x + w + margin > max_row_width and x > margin:
            x, y, row_h = margin, y + row_h + gap, 0
        placements.append((p, w, h, cut_path, stitch_path, x, y))
        x += w + gap
        row_h = max(row_h, h)
    total_w = min(max_row_width, max(x + margin, 300))
    total_h = max(y + row_h + margin, 200)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}mm" height="{total_h}mm" viewBox="0 0 {total_w} {total_h}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<style>text{font-family:Arial,sans-serif;font-size:5px;fill:#222}.cut{fill:none;stroke:#111;stroke-width:.7}.stitch{fill:none;stroke:#d22;stroke-width:.35;stroke-dasharray:2 1}.grain{stroke:#16803c;stroke-width:.5;stroke-dasharray:3 2}.notch{stroke:#1769aa;stroke-width:.7}</style>',
        '<text x="20" y="10">AI Pattern Studio - draft only - print at 100%</text>']
    for p, w, h, cut_path, stitch_path, x, y in placements:
        out.append(f'<g transform="translate({x},{y})">')
        out.append(f'<path class="cut" d="{cut_path}"/>')
        out.append(f'<path class="stitch" d="{stitch_path}"/>')
        out.append(f'<text x="2" y="8">{esc(str(p.get("name", "Pattern piece")))}</text>')
        gl = p.get("grainline") or []
        if len(gl) == 2:
            out.append(f'<line class="grain" x1="{float(gl[0][0])}" y1="{float(gl[0][1])}" x2="{float(gl[1][0])}" y2="{float(gl[1][1])}"/>')
        for n in p.get("notches", []):
            if isinstance(n, list) and len(n) == 2:
                nx, ny = map(float, n)
                out.append(f'<path class="notch" d="M {nx-2} {ny-2} L {nx+2} {ny+2}"/>')
        out.append(f'<text x="2" y="{h-3}">{esc(str(p.get("cut", "")))}</text></g>')
    out.append(f'<text x="20" y="{total_h-8}">Seam allowance requested: {seam_allowance} cm. Verify red stitch line vs black cut line.</text>')
    out.append('</svg>')
    return "\n".join(out)

def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
