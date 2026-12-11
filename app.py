import os, json, base64, re
from typing import Optional
import httpx
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="AI Pattern Studio")
app.mount("/static", StaticFiles(directory="static"), name="static")

def extract_json(text: str):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The AI did not return valid JSON.")
    return json.loads(text[start:end+1])

async def ask_gemini(prompt: str, image_data: str, mime: str):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "أضيفي GEMINI_API_KEY في إعدادات الاستضافة أولاً.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={key}"
    payload = {"contents":[{"parts":[{"text":prompt},{"inline_data":{"mime_type":mime,"data":image_data}}]}],
               "generationConfig":{"responseMimeType":"application/json","temperature":0.2}}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, json=payload)
    if r.status_code >= 400:
        raise HTTPException(502, "تعذر الاتصال بخدمة الذكاء الاصطناعي: " + r.text[:500])
    data = r.json()
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        raise HTTPException(502, "لم تصل استجابة مفهومة من نموذج الذكاء الاصطناعي.")

async def ask_openai(prompt: str, image_data: str, mime: str):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "أضيفي OPENAI_API_KEY في إعدادات الاستضافة أولاً.")
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    payload = {"model":model,"temperature":0.2,"response_format":{"type":"json_object"},
               "messages":[{"role":"user","content":[{"type":"text","text":prompt},
               {"type":"image_url","image_url":{"url":f"data:{mime};base64,{image_data}"}}]}]}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post("https://api.openai.com/v1/chat/completions",
            headers={"Authorization":f"Bearer {key}"}, json=payload)
    if r.status_code >= 400:
        raise HTTPException(502, "تعذر الاتصال بخدمة الذكاء الاصطناعي: " + r.text[:500])
    return r.json()["choices"][0]["message"]["content"]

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
    if len(raw) > 12 * 1024 * 1024:
        raise HTTPException(413, "حجم الصورة أكبر من 12 ميجابايت.")
    mime = image.content_type or "image/jpeg"
    if not mime.startswith("image/"):
        raise HTTPException(400, "ارفعي ملف صورة فقط.")
    prompt = """حلّل صورة الملابس بصرياً. أرجع JSON فقط بهذه المفاتيح:
    garment_type, silhouette, visible_details (array), likely_pattern_pieces (array),
    confidence_notes, missing_information.
    لا تخمّن الأجزاء المخفية أو المقاسات. اكتب بالعربية. حدّد نوع القطعة والتفاصيل المرئية مثل الكم والياقة والقصات والجيوب والسوست والكسرات والكشكشة."""
    answer = await vision(prompt, raw, mime)
    try:
        return extract_json(answer)
    except Exception:
        raise HTTPException(502, "تعذر قراءة تحليل الصورة. جرّبي صورة أمامية واضحة للقطعة.")

@app.post("/api/pattern")
async def pattern(image: UploadFile = File(...), analysis: str = Form(...),
                  bust: Optional[float] = Form(None), waist: Optional[float] = Form(None),
                  hip: Optional[float] = Form(None), shoulder: Optional[float] = Form(None),
                  garment_length: Optional[float] = Form(None), sleeve_length: Optional[float] = Form(None),
                  seam_allowance: float = Form(1.0)):
    raw = await image.read()
    try:
        details = json.loads(analysis)
    except Exception:
        raise HTTPException(400, "بيانات التحليل غير صالحة.")
    measurements = {k:v for k,v in {"bust_cm":bust,"waist_cm":waist,"hip_cm":hip,
        "shoulder_cm":shoulder,"garment_length_cm":garment_length,"sleeve_length_cm":sleeve_length}.items() if v}
    prompt = f"""أنت خبير باترون ملابس. المطلوب إنشاء مسودة قطع باترون خياطة فعلية، لا رسم شكل الملابس ولا مستطيلات عامة.
أعد JSON فقط بالهيكل التالي:
{{"title":"...","units":"mm","pieces":[{{"name":"...","width_mm":100,"height_mm":100,
"path":"M 0 0 C ... Z","grainline":[[50,10],[50,90]],"notches":[[20,0],[80,0]],"cut":"Cut 2"}}],
"construction_notes":["..."],"limitations":["..."]}}

قواعد إلزامية:
- استخرج عائلة القطعة من الصورة بنفسك: فستان/بلوزة/قميص/تيشيرت/هودي/جاكيت/بنطلون/جيبة/كورسيه/عباية أو غيرها.
- لا تنتج مستطيلاً يمثل الثوب كله. كل عنصر في pieces يجب أن يكون قطعة باترون منفصلة لها محيط خياطة مغلق ومعقول، مع منحنيات Bézier عند الحاجة.
- للجزء العلوي ذي الأكمام: أمام جسم وخلف جسم وكم منفصل على الأقل؛ للقطعة بلا كم: أمام وخلف؛ للبنطلون: أمام رجل وخلف رجل؛ للجيبة: أمام وخلف أو قطع الكسرات حسب التصميم.
- أضف الياقة/الكُف/الجيب/حزام الخصر/الكابيشو/البطانة كقطع منفصلة فقط إذا ظهرت أو استلزمها التصميم.
- المسارات يجب أن تكون داخل صندوق كل قطعة (0..width_mm, 0..height_mm)، مغلقة بـ Z، وبإحداثيات رقمية بالمليمتر. لا تضع نصوصاً أو أوامر SVG خارج path.
- تجنب القطع المستطيلة إلا إذا كانت فعلاً مستطيلة مثل حزام أو كُف. يجب أن تتبع القطعة شكل الجسم: كتف، حردة إبط، رقبة، جنب، خصر، أرداف، حجر، رأس كم.
- أضف grainline لكل قطعة وعلامات notches عند نقاط تركيب الكم والكتف والجنب.
- القياسات المتاحة بالسنتيمتر: {json.dumps(measurements,ensure_ascii=False)}.
- بدل الخياطة المطلوب {seam_allowance} سم. اذكر هل المسار يشمل بدل الخياطة أم خط الخياطة؛ لا تخلط بينهما.
- تحليل الصورة: {json.dumps(details,ensure_ascii=False)}.
- لا تخترع قياسات الجسم الناقصة ولا تفاصيل غير مرئية. عند نقص القياسات، أنشئ مسودة تعليمية تقريبية واكتب النواقص بوضوح في limitations.
- لا تدّعِ أن النتيجة جاهزة للإنتاج أو ملائمة مؤكدة. أرجع JSON فقط.
"""
    answer = await vision(prompt, raw, image.content_type or "image/jpeg")
    try:
        data = extract_json(answer)
        svg = make_svg(data)
        return Response(content=svg, media_type="image/svg+xml",
                        headers={"Content-Disposition":"attachment; filename=pattern_draft.svg"})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, "لم يمكن تكوين ملف باترون صالح: " + str(e)[:200])

def make_svg(data):
    pieces = data.get("pieces") or []
    if not pieces:
        raise ValueError("No pattern pieces returned")
    gap, margin, max_row_width = 35, 20, 900
    parsed = []
    for p in pieces:
        w, h = float(p["width_mm"]), float(p["height_mm"])
        if w <= 0 or h <= 0 or w > 3000 or h > 3000:
            continue
        path = str(p["path"])
        if not re.fullmatch(r"[MmLlHhVvCcQqZz0-9.,\s\-]+", path):
            continue
        parsed.append((p,w,h,path))
    if not parsed:
        raise ValueError("No safe pattern paths found")
    rows, x, y, row_h = [], margin, margin, 0
    placements = []
    for p,w,h,path in parsed:
        if x + w + margin > max_row_width and x > margin:
            x, y, row_h = margin, y + row_h + gap, 0
        placements.append((p,w,h,path,x,y))
        x += w + gap
        row_h = max(row_h,h)
    total_w = min(max_row_width, max(x+margin, 300))
    total_h = max(y + row_h + margin, 200)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}mm" height="{total_h}mm" viewBox="0 0 {total_w} {total_h}">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<style>text{font-family:Arial,sans-serif;font-size:5px;fill:#222}.cut{fill:none;stroke:#111;stroke-width:.6}.grain{stroke:#16803c;stroke-width:.5;stroke-dasharray:3 2}.notch{stroke:#1769aa;stroke-width:.6}</style>']
    for p,w,h,path,x,y in placements:
        out.append(f'<g transform="translate({x},{y})">')
        out.append(f'<path class="cut" d="{path}"/>')
        out.append(f'<text x="2" y="8">{esc(str(p.get("name","Pattern piece")))}</text>')
        gl = p.get("grainline") or []
        if len(gl)==2:
            out.append(f'<line class="grain" x1="{gl[0][0]}" y1="{gl[0][1]}" x2="{gl[1][0]}" y2="{gl[1][1]}"/>')
        for n in p.get("notches",[]):
            if isinstance(n,list) and len(n)==2:
                nx,ny=map(float,n)
                out.append(f'<path class="notch" d="M {nx-2} {ny-2} L {nx+2} {ny+2}"/>')
        out.append(f'<text x="2" y="{h-3}">{esc(str(p.get("cut","")))}</text></g>')
    out.append('</svg>')
    return "\n".join(out)

def esc(s):
    return s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"',"&quot;")
