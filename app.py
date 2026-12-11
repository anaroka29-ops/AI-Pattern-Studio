import os, json, base64, re, math, asyncio
import cv2
import numpy as np
from typing import Optional
import httpx
from shapely.geometry import Polygon
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="AI Pattern Studio")
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")
MAX_IMAGE_BYTES = 12 * 1024 * 1024

async def vision(prompt, raw, mime):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "مفتاح GEMINI_API_KEY غير موجود في متغيرات الاستضافة.")
    # Gemini model is configurable; use a currently selectable model from the deployment env.
    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    b64 = base64.b64encode(raw).decode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {"contents":[{"parts":[{"text":prompt},{"inline_data":{"mime_type":mime,"data":b64}}]}],
               "generationConfig":{"responseMimeType":"application/json","temperature":0.1}}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, json=payload)
        # A single short retry for transient capacity errors only.
        if r.status_code == 503:
            await asyncio.sleep(2)
            r = await client.post(url, json=payload)
    if r.status_code >= 400:
        try: detail = r.json().get("error",{}).get("message",r.text[:400])
        except Exception: detail = r.text[:400]
        raise HTTPException(502, f"Gemini API ({r.status_code}): {detail}")
    try: return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception: raise HTTPException(502, "Gemini لم يرجع نتيجة تحليل قابلة للقراءة.")

def parse_json(s):
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s.strip(), flags=re.I)
    a,b=s.find("{"),s.rfind("}")
    if a<0 or b<a: raise ValueError("JSON missing")
    return json.loads(s[a:b+1])

@app.get("/", response_class=HTMLResponse)
async def home():
    return open("static/index.html",encoding="utf-8").read()

@app.post("/api/analyze")
async def analyze(image: UploadFile=File(...)):
    raw=await image.read()
    if not raw or len(raw)>MAX_IMAGE_BYTES: raise HTTPException(413,"الصورة فارغة أو أكبر من 12MB.")
    mime=image.content_type or "image/jpeg"
    if mime not in ("image/jpeg","image/png","image/webp"): raise HTTPException(400,"ارفعي صورة JPG أو PNG أو WEBP.")
    prompt="""أنت محلل تصميم ملابس وخبير صناعة. حلل الصورة وأرجع JSON فقط بالمفاتيح:
garment_family, garment_type, silhouette, sleeve, neckline, length, fit,
visible_details, likely_pattern_pieces, construction_features, confidence,
missing_information.
garment_family قيمة إنجليزية واحدة من: abaya, skirt, dress, top, shirt, tshirt,
hoodie, jacket, trousers, corset, jumpsuit, other.
اكتب بقية القيم بالعربية. حدّد بدقة هل التنورة مستقيمة أو قلم أو A-line أو نصف كلوش أو كلوش أو بكسرات.
للعباية حدّد هل مفتوحة أم مغلقة، مستقيمة أم واسعة/كلوش، قصة كتف أم قصة برنسيس، ونوع الكم والياقة.
اذكر فقط ما يظهر بالصورة. لا تخمّن قياسات الجسم ولا تفاصيل الظهر المخفية. لا تجعل العباية والتنورة نفس العائلة."""
    try: return parse_json(await vision(prompt,raw,mime))
    except HTTPException: raise
    except Exception as e:
        print(f"ANALYZE_PARSE_ERROR: {type(e).__name__}: {e}",flush=True)
        raise HTTPException(502,"وصل رد غير مفهوم من خدمة تحليل الصورة. راجعي Deploy Logs لمعرفة السبب.")

def val(v,default):
    try:
        x=float(v); return x if x>0 else default
    except Exception: return default

def bezier(p0,p1,p2,p3,n=12):
    out=[]
    for i in range(1,n+1):
        t=i/n; u=1-t
        x=u**3*p0[0]+3*u*u*t*p1[0]+3*u*t*t*p2[0]+t**3*p3[0]
        y=u**3*p0[1]+3*u*u*t*p1[1]+3*u*t*t*p2[1]+t**3*p3[1]
        out.append((x,y))
    return out

def make_piece(name,points,cut,grain=None,inner=None,notches=None,fold=False):
    return {"name":name,"points":points,"cut":cut,"grain":grain or ((max(x for x,y in points)+min(x for x,y in points))/2,8,(max(y for x,y in points)-8)),"inner":inner or [],"notches":notches or [],"fold":fold}

def skirt_pattern(m,style):
    hip,waist,L,ease=m['hip'],m['waist'],m['length'],m['ease']
    qh=hip/4+ease/4; qw=waist/4+ease/4
    # Half-front and half-back pieces are drafted separately; back receives extra shaping and darts.
    hip_y=min(22,L*.22); hem_front=qh+(8 if style in ('a-line','half-circle','circle') else 0)
    hem_back=qh+(10 if style in ('a-line','half-circle','circle') else 0)
    front=[(0,0),(qw,0)] + bezier((qw,0),(qw+1,2),(qh-1,hip_y-5),(qh,hip_y),10) + [(hem_front,L),(0,L)]
    back_w=qw+0.5; back=[(0,0),(back_w,0)] + bezier((back_w,0),(back_w+1.5,3),(qh-1,hip_y-5),(qh,hip_y),10) + [(hem_back,L),(0,L)]
    front_inner=[]; back_inner=[]
    # Waist darts are construction lines, not cuts through the outline.
    if style not in ('circle','half-circle'):
        front_inner.append([(qw*.48,1),(qw*.48-0.8,13),(qw*.48,1)])
        back_inner.extend([[(back_w*.30,1),(back_w*.30-1.1,16),(back_w*.30,1)],[(back_w*.72,1),(back_w*.72+1.1,16),(back_w*.72,1)]])
    if style=='pleated':
        # Pleat fold/placement marks across the waist and down the skirt.
        for x in (qw*.28,qw*.72): front_inner.append([(x,0),(x,L)])
        for x in (back_w*.25,back_w*.75): back_inner.append([(x,0),(x,L)])
    return [make_piece('نصف أمام التنورة - على ثنية القماش',front,'Cut 1 on fold',inner=front_inner,notches=[(qh,hip_y)],fold=True),
            make_piece('نصف خلف التنورة - بنسات خلفية',back,'Cut 1 on fold',inner=back_inner,notches=[(qh,hip_y)],fold=True)]

def abaya_pattern(m,details):
    bust,hip,L,shoulder,ease=m['bust'],m['hip'],m['length'],m['shoulder'],m['ease']
    fit=str(details.get('silhouette','')).lower()
    flare=18 if any(k in fit for k in ('كلوش','واسع','flare','a-line','فراشة')) else 7
    q=max(bust,hip)/4+ease/4
    neckw=8.2; neckd_front=10; neckd_back=3
    shoulder_len=shoulder/2
    underarm_y=max(20,min(25,L*.22))
    side_hip_y=min(42,L*.38)
    hemw=q+flare
    # Open-front abaya: each front quarter is a separate mirrored panel with a center-front opening edge.
    f=[(0,neckd_front)]
    f += bezier((0,neckd_front),(1.5,5),(4.5,0),(neckw,0),8)
    shoulder_end=(neckw+shoulder_len*.72,3.2)
    f.append(shoulder_end)
    arm_end=(q,underarm_y)
    f += bezier(shoulder_end,(shoulder_end[0]+5,5),(q-2,underarm_y-2),arm_end,12)
    f += [(q+1,side_hip_y),(hemw,L),(0,L),(0,neckd_front)]
    # Back has shallower neck and a distinct shoulder/armhole shape.
    b=[(0,neckd_back)]
    b += bezier((0,neckd_back),(1,1),(4,0),(neckw,0),8)
    bshould=(neckw+shoulder_len*.76,3.0); b.append(bshould)
    b += bezier(bshould,(bshould[0]+4,5),(q-1,underarm_y-3),(q,underarm_y),12)
    b += [(q+1,side_hip_y),(hemw+2,L),(0,L),(0,neckd_back)]
    # Sleeve is a separate shaped sleeve cap, with underarm seams and cap notches.
    sleeve_len=m['sleeve']; cap_h=max(12,min(19,m['bicep']*.48)); sw=m['bicep']+m['ease']*.45
    left=(0,cap_h); crown=(sw/2,0); right=(sw,cap_h)
    sleeve=[left]+bezier(left,(sw*.18,cap_h*.05),(sw*.32,0),crown,12)+bezier(crown,(sw*.68,0),(sw*.82,cap_h*.05),right,12)+[(sw*.94,sleeve_len),(sw*.06,sleeve_len),left]
    return [make_piece('نصف أمام العباية - قصتان متعاكستان',f,'Cut 2 mirror',notches=[(q,underarm_y),(shoulder_end[0],shoulder_end[1])]),
            make_piece('نصف خلف العباية - على الثنية',b,'Cut 1 on fold',notches=[(q,underarm_y),(bshould[0],bshould[1])],fold=True),
            make_piece('كم العباية - رأس كم مشكّل',sleeve,'Cut 2 mirror',notches=[(sw*.32,cap_h*.4),(sw*.68,cap_h*.4)])]

def bodice_pattern(m,with_sleeve=True):
    bust,waist,shoulder,L,ease=m['bust'],m['waist'],m['shoulder'],m['bodice'],m['ease']
    q=bust/4+ease/4; qw=waist/4+ease/4; neck=8; arm_y=min(23,L*.55)
    def bodice(back=False):
        nd=3 if back else 9
        pts=[(0,nd)]+bezier((0,nd),(1,1),(4,0),(neck,0),8)
        sh=(neck+shoulder*.38,2.8); pts.append(sh)
        arm=(q,arm_y); pts+=bezier(sh,(sh[0]+4,4),(q-2,arm_y-3),arm,12)
        pts += [(q-1,L*.48),(qw,L),(0,L),(0,nd)]
        darts=[] if back else [[(qw*.62, L*.70),(qw*.62-1.1,L*.42),(qw*.62,L*.70)]]
        if back: darts=[[(qw*.30,L*.70),(qw*.30-1,L*.43),(qw*.30,L*.70)]]
        return make_piece('نصف خلف الجسم' if back else 'نصف أمام الجسم',pts,'Cut 1 on fold',inner=darts,notches=[arm,sh],fold=True)
    result=[bodice(False),bodice(True)]
    if with_sleeve:
        sw=m['bicep']+m['ease']*.4; cap=max(12,min(18,m['bicep']*.45)); sl=m['sleeve']
        p=[(0,cap)]+bezier((0,cap),(sw*.2,cap*.05),(sw*.3,0),(sw/2,0),10)+bezier((sw/2,0),(sw*.7,0),(sw*.8,cap*.05),(sw,cap),10)+[(sw*.94,sl),(sw*.06,sl),(0,cap)]
        result.append(make_piece('كم - رأس كم منحني',p,'Cut 2 mirror',notches=[(sw*.3,cap*.35),(sw*.7,cap*.35)]))
    return result

def trouser_pattern(m):
    hip,L,ease=m['hip'],m['length'],m['ease']; w=hip/4+ease/4; crotch=hip*.13
    front=[(0,0),(w*.94,0),(w,18),(w*.94,L*.48),(w*.78,L),(w*.05,L),(crotch*.25,L*.92),(crotch*.15,35),(0,0)]
    back=[(0,0),(w+2,0),(w+3,20),(w+2,L*.48),(w*.88,L),(w*.05,L),(crotch*.9,L*.92),(crotch*.75,35),(0,0)]
    return [make_piece('رجل أمامية',front,'Cut 2 mirror',notches=[(w,18)]),make_piece('رجل خلفية - حجر أعمق',back,'Cut 2 mirror',inner=[[(w*.55,1),(w*.55-1,16),(w*.55,1)]],notches=[(w+2,20)])]

def draft(details,m):
    fam=str(details.get('garment_family','other')).lower()
    sil=str(details.get('silhouette','')).lower()
    if fam=='abaya': return fam,abaya_pattern(m,details)
    if fam=='skirt':
        style='pleated' if any(k in sil for k in ('كسر','pleat')) else 'circle' if any(k in sil for k in ('كلوش كامل','دائري','circle')) else 'half-circle' if any(k in sil for k in ('نصف كلوش','half circle')) else 'a-line' if any(k in sil for k in ('a-line','واسع','كلوش','فراشة')) else 'straight'
        return f'skirt-{style}',skirt_pattern(m,style)
    if fam=='trousers': return fam,trouser_pattern(m)
    if fam in ('dress','jumpsuit','top','shirt','tshirt','hoodie','jacket','corset'):
        return fam,bodice_pattern(m,with_sleeve=True)
    raise HTTPException(422,'لم أتعرف على عائلة القطعة بشكل موثوق. أعيدي التحليل بصورة كاملة وواضحة.')

def dpath(points,scale=10):
    return 'M '+' L '.join(f'{x*scale:.2f},{y*scale:.2f}' for x,y in points)+' Z'
def linepath(points,scale=10):
    return 'M '+' L '.join(f'{x*scale:.2f},{y*scale:.2f}' for x,y in points)

def svg_document(family,pieces,seam):
    gap=35; margin=25; maxw=11000; x=margin; y=margin; rowh=0; placed=[]
    for p in pieces:
        poly=Polygon(p['points']).buffer(0)
        if poly.is_empty or not poly.is_valid or poly.area<2:
            raise ValueError('تعذر التحقق من شكل قطعة: '+p['name'])
        # All construction geometry is in centimetres. Seam allowance is also cm.
        cut_poly=poly.buffer(seam,join_style='round') if seam else poly
        minx,miny,maxx,maxy=cut_poly.bounds; w=(maxx-minx)*10; h=(maxy-miny)*10
        if x+w+margin>maxw and x>margin: x=margin; y+=rowh+gap; rowh=0
        shifted_stitch=[((a-minx)*10,(b-miny)*10) for a,b in list(poly.exterior.coords)]
        shifted_cut=[((a-minx)*10,(b-miny)*10) for a,b in list(cut_poly.exterior.coords)]
        inner=[]
        for ln in p.get('inner',[]): inner.append([((a-minx)*10,(b-miny)*10) for a,b in ln])
        notches=[((a-minx)*10,(b-miny)*10) for a,b in p.get('notches',[])]
        gx,gy,gl=p.get('grain',(0,8, max(14,maxy-8)))
        grain=((gx-minx)*10,(gy-miny)*10,(gx-minx)*10,(gl-miny)*10)
        placed.append((p,shifted_stitch,shifted_cut,inner,notches,grain,w,h,x,y))
        x+=w+gap; rowh=max(rowh,h)
    totalw=max(500,min(maxw,x+margin)); totalh=max(350,y+rowh+margin+35)
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{totalw:.1f}mm" height="{totalh:.1f}mm" viewBox="0 0 {totalw:.1f} {totalh:.1f}">',
         '<rect width="100%" height="100%" fill="white"/>',
         '<style>text{font-family:Arial,sans-serif;font-size:22px;fill:#222}.st{fill:none;stroke:#c22;stroke-width:1.4;stroke-dasharray:6 4}.cut{fill:none;stroke:#111;stroke-width:2}.grain{stroke:#16803c;stroke-width:1.6;stroke-dasharray:8 5}.detail{fill:none;stroke:#1769aa;stroke-width:1.5}.notch{stroke:#1769aa;stroke-width:2}</style>',
         f'<text x="25" y="18">AI Pattern Studio | {family} | dimensions in mm | draft: test toile before cutting</text>']
    for p,st,cut,inner,notches,grain,w,h,px,py in placed:
        out.append(f'<g transform="translate({px:.2f},{py:.2f})"><path class="cut" d="{dpath(cut,1)}"/><path class="st" d="{dpath(st,1)}"/>')
        for ln in inner: out.append(f'<path class="detail" d="{linepath(ln,1)}"/>')
        out.append(f'<text x="5" y="25">{p["name"]}</text>')
        out.append(f'<line class="grain" x1="{grain[0]:.2f}" y1="{grain[1]:.2f}" x2="{grain[2]:.2f}" y2="{grain[3]:.2f}"/>')
        for nx,ny in notches: out.append(f'<path class="notch" d="M {nx-5:.2f},{ny-5:.2f} L {nx+5:.2f},{ny+5:.2f}"/>')
        if p.get('fold'): out.append(f'<text x="5" y="{h-8:.2f}">FOLD / ثنية قماش</text>')
        out.append(f'<text x="5" y="{h-30:.2f}">{p["cut"]}</text></g>')
    out.append(f'<text x="25" y="{totalh-12:.2f}">Red dashed: stitching line | Black: cutting line | Green: grainline | Blue: darts/details | Seam allowance: {seam} cm | Scale 1:1</text></svg>')
    return '\n'.join(out)

@app.post('/api/pattern')
async def pattern(image:UploadFile=File(...),analysis:str=Form(...),
    bust:Optional[float]=Form(None),waist:Optional[float]=Form(None),hip:Optional[float]=Form(None),
    shoulder:Optional[float]=Form(None),garment_length:Optional[float]=Form(None),sleeve_length:Optional[float]=Form(None),
    inseam:Optional[float]=Form(None),bicep:Optional[float]=Form(None),wrist:Optional[float]=Form(None),hem:Optional[float]=Form(None),
    ease:float=Form(8),seam_allowance:float=Form(1.0),bodice_length:Optional[float]=Form(None),
    hood_depth:float=Form(30),hood_height:float=Form(38)):
    raw=await image.read()
    if not raw or len(raw)>MAX_IMAGE_BYTES: raise HTTPException(413,'الصورة فارغة أو أكبر من 12MB.')
    try: details=json.loads(analysis)
    except Exception: raise HTTPException(400,'بيانات تحليل الصورة غير صالحة.')
    m={'bust':val(bust,96),'waist':val(waist,78),'hip':val(hip,102),'shoulder':val(shoulder,38),
       'length':val(garment_length,140 if details.get('garment_family')=='abaya' else 65),
       'sleeve':val(sleeve_length,58),'inseam':val(inseam,75),'bicep':val(bicep,32),'wrist':val(wrist,18),
       'hem':val(hem,22),'ease':max(0,min(float(ease),30)),'bodice':val(bodice_length,42),
       'hood_depth':val(hood_depth,30),'hood_height':val(hood_height,38)}
    if not 0<=seam_allowance<=3: raise HTTPException(400,'بدل الخياطة يجب أن يكون من 0 إلى 3 سم.')
    family,pieces=draft(details,m)
    svg=svg_document(family,pieces,seam_allowance)
    return Response(svg,media_type='image/svg+xml',headers={'Content-Disposition':'attachment; filename="pattern_draft_1to1.svg"'})


@app.post('/api/redraw')
async def redraw_pattern_image(
    image: UploadFile = File(...),
    point1_x: Optional[float] = Form(None), point1_y: Optional[float] = Form(None),
    point2_x: Optional[float] = Form(None), point2_y: Optional[float] = Form(None),
    known_length_cm: Optional[float] = Form(None),
    target_width_cm: Optional[float] = Form(None),
    target_height_cm: Optional[float] = Form(None),
    threshold: int = Form(0), min_area: float = Form(3.0),
    invert: bool = Form(False),
):
    raw = await image.read()
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, 'الصورة فارغة أو أكبر من 12MB.')
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, 'تعذر فتح الصورة. استخدمي JPG أو PNG أو WEBP.')
    orig_h, orig_w = img.shape[:2]
    if orig_w < 30 or orig_h < 30:
        raise HTTPException(400, 'الصورة صغيرة جدًا للتتبع.')
    max_side = 1500
    ratio = min(1.0, max_side / max(orig_w, orig_h))
    if ratio < 1:
        img = cv2.resize(img, (max(1, round(orig_w*ratio)), max(1, round(orig_h*ratio))), interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    if threshold < 0 or threshold > 255 or min_area < 0 or min_area > 10000:
        raise HTTPException(400, 'إعدادات التتبع غير صحيحة.')
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if threshold == 0:
        _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    else:
        _, ink = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY_INV)
    if invert:
        ink = cv2.bitwise_not(ink)
    contours, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = [c for c in contours if cv2.contourArea(c) >= max(2.0, float(min_area))]
    contours.sort(key=cv2.contourArea, reverse=True)
    contours = contours[:2500]
    paths=[]; total_points=0
    for contour in contours:
        perimeter=cv2.arcLength(contour, True)
        approx=cv2.approxPolyDP(contour, max(0.8, perimeter*0.0008), True).reshape(-1,2)
        if len(approx)<3: continue
        total_points += len(approx)
        if total_points > 100000: break
        paths.append('M '+' '.join(f'{int(pt[0])},{int(pt[1])}' for pt in approx)+' Z')
    if not paths:
        raise HTTPException(422, 'لم أجد خطوطًا واضحة. زوّدي التباين أو استخدمي صورة أوضح.')
    if target_width_cm and target_width_cm > 0:
        out_w_mm = target_width_cm * 10.0
        out_h_mm = target_height_cm * 10.0 if target_height_cm and target_height_cm > 0 else out_w_mm * h / w
    else:
        if not all(v is not None for v in (point1_x, point1_y, point2_x, point2_y, known_length_cm)):
            raise HTTPException(400, 'أدخلي العرض النهائي بالسنتيمتر أو عايري الصورة بنقطتين وطول معروف.')
        if known_length_cm <= 0 or known_length_cm > 1000:
            raise HTTPException(400, 'أدخلي طولًا مرجعيًا صحيحًا بالسنتيمتر.')
        ref_px = math.hypot(point2_x-point1_x, point2_y-point1_y) * ratio
        if ref_px < 3: raise HTTPException(400, 'اختاري نقطتين متباعدتين.')
        mm_per_px = known_length_cm*10.0/ref_px
        out_w_mm, out_h_mm = orig_w*mm_per_px, orig_h*mm_per_px
    if not (1 <= out_w_mm <= 20000 and 1 <= out_h_mm <= 20000):
        raise HTTPException(400, 'الأبعاد المدخلة غير منطقية.')
    combined=' '.join(paths)
    svg=(f'<svg xmlns="http://www.w3.org/2000/svg" width="{out_w_mm:.2f}mm" height="{out_h_mm:.2f}mm" viewBox="0 0 {w} {h}">'
         f'<title>Pattern image traced to SVG</title><desc>Fast vector trace. Output {out_w_mm/10:.2f} x {out_h_mm/10:.2f} cm.</desc>'
         f'<rect width="100%" height="100%" fill="white"/>'
         f'<g transform="scale({w/orig_w:.8f},{h/orig_h:.8f})"><path d="{combined}" fill="#111" fill-rule="evenodd" stroke="none"/></g></svg>')
    return Response(svg, media_type='image/svg+xml',
        headers={'Content-Disposition':'attachment; filename="pattern_redraw_dimensioned.svg"'})
