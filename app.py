import os, json, base64, re, math
from shapely.geometry import Polygon
from typing import Optional
import httpx
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="AI Pattern Studio")
app.mount("/static", StaticFiles(directory="static"), name="static")
MAX_IMAGE_BYTES = 12 * 1024 * 1024

async def vision(prompt, raw, mime):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "أضيفي GEMINI_API_KEY في متغيرات الاستضافة.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    b64 = base64.b64encode(raw).decode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {"contents":[{"parts":[{"text":prompt},{"inline_data":{"mime_type":mime,"data":b64}}]}],
               "generationConfig":{"responseMimeType":"application/json","temperature":0.1}}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, json=payload)
    if r.status_code >= 400:
        raise HTTPException(502, "Gemini API: " + r.text[:350])
    try:
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        raise HTTPException(502, "لم تصل استجابة صالحة من Gemini.")

def parse_json(s):
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s.strip(), flags=re.I)
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b < a: raise ValueError("JSON missing")
    return json.loads(s[a:b+1])

@app.get("/", response_class=HTMLResponse)
async def home():
    return open("static/index.html", encoding="utf-8").read()

@app.post("/api/analyze")
async def analyze(image: UploadFile = File(...)):
    raw = await image.read()
    if not raw or len(raw) > MAX_IMAGE_BYTES: raise HTTPException(413, "الصورة فارغة أو أكبر من 12MB.")
    mime = image.content_type or "image/jpeg"
    if mime not in ("image/jpeg","image/png","image/webp"): raise HTTPException(400,"ارفعي JPG أو PNG أو WEBP.")
    prompt = """حلل صورة الملابس وأرجع JSON فقط بالمفاتيح:
garment_family, garment_type, silhouette, sleeve, neckline, length, fit,
visible_details, likely_pattern_pieces, construction_features, confidence,
missing_information.
garment_family اختَر أقرب قيمة: dress, top, shirt, tshirt, hoodie, jacket,
trousers, skirt, abaya, corset, jumpsuit, other.
اكتب بالعربية. استخرج التفاصيل المرئية فقط، ولا تخمن القياسات أو الظهر المخفي.
اذكر إن كان التصميم واسعاً أو مضبوطاً، ونوع الكم والياقة والجيوب والفتحات والقصات.
"""
    try:
        answer = await vision(prompt, raw, mime)
        return parse_json(answer)
    except HTTPException:
        # Preserve the real Gemini/API error instead of hiding it as an image-quality issue.
        raise
    except Exception as e:
        print(f"ANALYZE_PARSE_ERROR: {type(e).__name__}: {e}", flush=True)
        raise HTTPException(502, f"وصل رد غير مفهوم من Gemini ({type(e).__name__}). جرّبي مرة أخرى؛ وإذا تكرر الخطأ أرسلي سجل Railway.")

def num(v, default):
    try:
        x=float(v)
        return x if x>0 else default
    except: return default

def path_poly(points):
    return "M " + " L ".join(f"{x:.2f},{y:.2f}" for x,y in points) + " Z"

def piece(name, pts, cut, fabric="main", fold=False):
    return {"name":name,"points":pts,"cut":cut,"fabric":fabric,"fold":fold}

def bodice_pieces(m):
    bust=m["bust"]; waist=m["waist"]; shoulder=m["shoulder"]; length=m["bodice"]
    ease=m["ease"]
    q=bust/4+ease/4
    nw=8.0; nh=8.5
    sh=shoulder/2
    front=[(0,0),(nw,0),(nw+sh*.72,2.2),(q,10),(q-1.0,length*.48),
           (q-2.0,length),(2,length),(1.5,length*.48),(0,10)]
    back=[(0,0),(nw,0),(nw+sh*.72,2.2),(q,10),(q-1.0,length*.48),
          (q-1.0,length),(2,length),(1.5,length*.48),(0,10)]
    return [piece("أمام الجسم - نصف",front,"Cut 1 on fold"),
            piece("خلف الجسم - نصف",back,"Cut 1 on fold")]

def skirt_pieces(m):
    hip=m["hip"]; waist=m["waist"]; length=m["length"]; ease=m["ease"]
    w=hip/4+ease/4; wt=waist/4+1.5
    return [piece("نصف الأمام - جيبة",[(0,0),(wt,0),(w,10),(w,length),(0,length)],"Cut 1 on fold"),
            piece("نصف الخلف - جيبة",[(0,0),(wt,0),(w,10),(w,length),(0,length)],"Cut 1 on fold")]

def trouser_pieces(m):
    hip=m["hip"]; waist=m["waist"]; length=m["length"]; ease=m["ease"]
    w=hip/4+ease/4; hem=m["hem"]/2; crotch=w*.22
    front=[(0,0),(w,0),(w*.94,length*.45),(w*.78,length),(0,length),
           (crotch,length*.92),(crotch*.25,length*.48)]
    back=[(0,0),(w+2,0),(w+1,length*.45),(w*.82,length),(0,length),
          (crotch*1.8,length*.92),(crotch*.45,length*.48)]
    return [piece("رجل أمامية",front,"Cut 2 mirror"),
            piece("رجل خلفية",back,"Cut 2 mirror")]

def sleeve_piece(m):
    length=m["sleeve"]; bicep=m["bicep"]; wrist=m["wrist"]
    top=bicep/2+3; bot=wrist/2+2
    pts=[(0,top*.45),(top*.18,top*.08),(top*.42,0),(top*.72,top*.06),
         (top,top*.45),(top*.9,length),(top*.9-bot,length),
         (top*.1+bot*.0,length),(0,length)]
    return piece("كم أساسي",pts,"Cut 2 mirror")

def abaya_pieces(m):
    width=max(m["bust"]/4+12,m["hip"]/4+12)
    L=m["length"]
    front=[(0,0),(width,0),(width+3,L*.25),(width+8,L),(0,L)]
    back=[(0,0),(width,0),(width+3,L*.25),(width+8,L),(0,L)]
    return [piece("نصف أمام العباية",front,"Cut 2 mirror"),
            piece("نصف خلف العباية",back,"Cut 1 on fold")]

def hood_piece(m):
    d=m["hood_depth"]; h=m["hood_height"]
    return piece("كابيشو - جانب",[(0,0),(d*.65,0),(d,h*.35),(d*.9,h*.75),(d*.45,h),(0,h*.9)],"Cut 2 mirror")

def draft(details, m):
    family=str(details.get("garment_family","other")).lower()
    pieces=[]
    if family in ("trousers",):
        pieces += trouser_pieces(m)
    elif family=="skirt":
        pieces += skirt_pieces(m)
    elif family=="abaya":
        pieces += abaya_pieces(m)
        if m["sleeve"]>0: pieces.append(sleeve_piece(m))
    elif family in ("dress","jumpsuit"):
        pieces += bodice_pieces(m)
        pieces += skirt_pieces(m)
        pieces.append(sleeve_piece(m))
        if family=="jumpsuit": pieces += trouser_pieces(m)
    elif family=="hoodie":
        pieces += bodice_pieces(m); pieces.append(sleeve_piece(m)); pieces.append(hood_piece(m))
    elif family in ("top","shirt","tshirt","jacket","corset"):
        pieces += bodice_pieces(m)
        if m["sleeve"]>0: pieces.append(sleeve_piece(m))
    else:
        # safe generic bodice draft, explicitly flagged as unclassified
        pieces += bodice_pieces(m)
    return family,pieces

def svg_document(family, pieces, seam):
    gap=30; margin=20; maxw=1100; x=margin; y=margin; rowh=0; placed=[]
    allowance=seam*10.0
    for p in pieces:
        poly=Polygon(p["points"]).buffer(0)
        if poly.is_empty or not poly.is_valid or poly.area < 1:
            raise ValueError("شكل قطعة غير صالح هندسياً: " + p["name"])
        cut_poly=poly.buffer(allowance, join_style="round") if allowance else poly
        sx,sy,ex,ey=cut_poly.bounds
        # Shift both paths into a positive local coordinate system.
        stitch_coords=[(a-sx,b-sy) for a,b in list(poly.exterior.coords)]
        cut_coords=[(a-sx,b-sy) for a,b in list(cut_poly.exterior.coords)]
        w=ex-sx; h=ey-sy
        if x+w+margin>maxw and x>margin:
            x=margin; y+=rowh+gap; rowh=0
        placed.append((p,stitch_coords,cut_coords,w,h,x,y))
        x+=w+gap; rowh=max(rowh,h)
    totalw=min(maxw,max(300,x+margin)); totalh=max(200,y+rowh+margin)
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{totalw:.1f}mm" height="{totalh:.1f}mm" viewBox="0 0 {totalw:.1f} {totalh:.1f}">',
         '<rect width="100%" height="100%" fill="white"/>',
         '<style>text{font-family:Arial;font-size:5px;fill:#222}.st{fill:none;stroke:#d22;stroke-width:.45;stroke-dasharray:2 1}.cut{fill:none;stroke:#111;stroke-width:.7}.grain{stroke:#16803c;stroke-width:.5;stroke-dasharray:3 2}</style>',
         f'<text x="20" y="10">AI Pattern Studio | {family} | DRAFT - verify before cutting</text>']
    for p,stitch,cut,w,h,px,py in placed:
        out.append(f'<g transform="translate({px},{py})"><path class="cut" d="{path_poly(cut)}"/><path class="st" d="{path_poly(stitch)}"/>')
        out.append(f'<text x="1" y="7">{p["name"]}</text>')
        out.append(f'<line class="grain" x1="{w/2:.2f}" y1="12" x2="{w/2:.2f}" y2="{max(14,h-8):.2f}"/>')
        out.append(f'<text x="1" y="{h-2:.2f}">{p["cut"]}</text></g>')
    out.append(f'<text x="20" y="{totalh-8:.2f}">Seam allowance: {seam} cm. Red: stitch line; black: offset cut line.</text></svg>')
    return "\n".join(out)

@app.post("/api/pattern")
async def pattern(image: UploadFile=File(...), analysis: str=Form(...),
    bust: Optional[float]=Form(None), waist: Optional[float]=Form(None),
    hip: Optional[float]=Form(None), shoulder: Optional[float]=Form(None),
    garment_length: Optional[float]=Form(None), sleeve_length: Optional[float]=Form(None),
    inseam: Optional[float]=Form(None), bicep: Optional[float]=Form(None),
    wrist: Optional[float]=Form(None), hem: Optional[float]=Form(None),
    ease: float=Form(8), seam_allowance: float=Form(1.0),
    bodice_length: Optional[float]=Form(None), hood_depth: float=Form(30), hood_height: float=Form(38)):
    raw=await image.read()
    if not raw or len(raw)>MAX_IMAGE_BYTES: raise HTTPException(413,"الصورة فارغة أو أكبر من 12MB.")
    try: details=json.loads(analysis)
    except: raise HTTPException(400,"بيانات التحليل غير صالحة.")
    # Missing measurements are defaults for a toile only, never a size guarantee.
    m={"bust":num(bust,96),"waist":num(waist,78),"hip":num(hip,102),
       "shoulder":num(shoulder,38),"length":num(garment_length,100),
       "sleeve":num(sleeve_length,58),"inseam":num(inseam,75),
       "bicep":num(bicep,32),"wrist":num(wrist,18),"hem":num(hem,22),
       "ease":max(0,min(float(ease),30)),"bodice":num(bodice_length,42),
       "hood_depth":num(hood_depth,30),"hood_height":num(hood_height,38)}
    if not 0<=seam_allowance<=3: raise HTTPException(400,"بدل الخياطة من 0 إلى 3 سم.")
    family, pieces=draft(details,m)
    svg=svg_document(family,pieces,seam_allowance)
    return Response(svg,media_type="image/svg+xml",
        headers={"Content-Disposition":'attachment; filename="pattern_draft.svg"'})
