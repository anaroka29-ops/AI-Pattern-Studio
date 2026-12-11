# AI Pattern Studio — geometry correction build

This build fixes a critical unit bug in the previous SVG exporter: pattern coordinates and seam allowance are drafted in centimetres, then converted to millimetres only when writing SVG. Earlier builds mixed centimetres and millimetres, producing e.g. 120 mm long pieces for a 120 cm garment.

It also replaces the identical skirt/abaya outlines with separate drafting functions:
- Abaya: separate front and back panels with different neck depths, shoulder/armhole shaping, front opening edge, flare, and a shaped sleeve cap.
- Skirt: separate front/back half patterns, waist/hip shaping, back darts, optional pleat marks inferred from AI silhouette text, and A-line/flare inference.
- Trousers: separate front/back leg geometry with different crotch extensions.
- Basic bodice families: front/back with different necklines and dart construction lines.

## Deploy
Keep the repository root structure. Ensure `static/` exists and contains `index.html`, `app.js`, and `style.css`. Railway start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`.

Environment variable: `GEMINI_API_KEY`. Optional: `GEMINI_MODEL` (defaults to `gemini-2.5-flash`).

## Important limitations
This is an improved parametric draft engine, not a certified industrial pattern CAD system. Image-only analysis cannot recover hidden seams, body measurements, fabric stretch/drape, or fitting ease. Enter real measurements, make a toile, measure seam lengths and test fit before cutting production fabric. SVG dimensions are 1:1 millimetres.


## إعادة رسم صورة باترون إلى SVG

ارفعي صورة واضحة، حددي نقطتين على بُعد معروف، وأدخلي المسافة بالسنتيمتر. الأداة تتبع العلامات الداكنة الظاهرة (الحدود والكتابات والأبعاد والعلامات الداخلية) كمسارات متجهية مع الحفاظ على نسب الصورة.

**تنبيه:** هذه عملية تتبع بصري للصورة وليست إعادة بناء CAD؛ لا تستنتج أجزاء مخفية ولا تحول تلقائيًا حدود الحبر إلى خطوط مركزية للخياطة. استخدمي صورة مستقيمة من أعلى وراجعي القياس في CorelDRAW قبل القص.
