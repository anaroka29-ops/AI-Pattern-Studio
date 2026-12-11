const $=id=>document.getElementById(id);let analysisData=null;
$("photo").addEventListener("change",()=>{const f=$("photo").files[0];if(!f)return;$("preview").src=URL.createObjectURL(f);$("preview").hidden=false;analysisData=null;$("generate").disabled=true;$("analysis").hidden=true;});
$("analyze").addEventListener("click",async()=>{const f=$("photo").files[0];if(!f){$("status").textContent="اختاري صورة أولاً.";return;}const fd=new FormData();fd.append("image",f);$("status").textContent="جاري تحليل التصميم...";$("analyze").disabled=true;try{const r=await fetch("/api/analyze",{method:"POST",body:fd});const d=await r.json();if(!r.ok)throw Error(d.detail||"فشل التحليل");analysisData=d;$("analysis").textContent=JSON.stringify(d,null,2);$("analysis").hidden=false;$("generate").disabled=false;$("status").textContent="تم التعرف على التصميم. راجعي القياسات قبل إنشاء المسودة.";}catch(e){$("status").textContent=e.message;}finally{$("analyze").disabled=false;}});
$("generate").addEventListener("click",async()=>{if(!analysisData)return;const fd=new FormData();fd.append("image",$("photo").files[0]);fd.append("analysis",JSON.stringify(analysisData));for(const [id,key] of Object.entries({bust:"bust",waist:"waist",hip:"hip",shoulder:"shoulder",length:"garment_length",sleeve:"sleeve_length",inseam:"inseam",bicep:"bicep",wrist:"wrist",hem:"hem",bodice:"bodice_length",ease:"ease",seam:"seam_allowance"}))fd.append(key,$(id).value);$("status").textContent="جاري بناء المسودة...";$("generate").disabled=true;try{const r=await fetch("/api/pattern",{method:"POST",body:fd});if(!r.ok){const d=await r.json();throw Error(d.detail||"تعذر إنشاء الباترون");}const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="pattern_draft.svg";a.click();URL.revokeObjectURL(url);$("status").textContent="تم تنزيل SVG. افتحيه بمقياس 100% وراجعيه قبل القص.";}catch(e){$("status").textContent=e.message;}finally{$("generate").disabled=false;}});

// Pattern photo -> calibrated SVG tracing.
const traceCanvas = $('traceCanvas');
const traceCtx = traceCanvas.getContext('2d');
let traceImage = null, tracePoints = [], traceScale = 1, traceBackendScale = 1;
$('patternPhoto').addEventListener('change', () => {
  const f = $('patternPhoto').files[0]; tracePoints = []; traceImage = null;
  $('tracePattern').disabled = true; $('undoCalibration').disabled = true;
  if (!f) return;
  const img = new Image();
  img.onload = () => {
    traceImage = img;
    traceBackendScale = Math.min(1, 2600 / Math.max(img.naturalWidth, img.naturalHeight));
    const maxW = Math.min(900, window.innerWidth - 60);
    traceScale = Math.min(1, maxW / img.naturalWidth, 700 / img.naturalHeight);
    traceCanvas.width = Math.round(img.naturalWidth * traceScale);
    traceCanvas.height = Math.round(img.naturalHeight * traceScale);
    drawTracePreview();
    $('calibrationStatus').textContent = 'اضغطي على أول نقطة ثم ثاني نقطة على مسافة معروفة.';
  };
  img.src = URL.createObjectURL(f);
});
function drawTracePreview(){
  if(!traceImage)return;
  traceCtx.clearRect(0,0,traceCanvas.width,traceCanvas.height);
  traceCtx.drawImage(traceImage,0,0,traceCanvas.width,traceCanvas.height);
  tracePoints.forEach((p,i)=>{
    traceCtx.beginPath(); traceCtx.arc(p.x,p.y,7,0,Math.PI*2);
    traceCtx.fillStyle=i===0?'#00a3ff':'#ff3b30'; traceCtx.fill();
    traceCtx.lineWidth=2; traceCtx.strokeStyle='#fff'; traceCtx.stroke();
    traceCtx.fillStyle='#111'; traceCtx.font='bold 15px Arial'; traceCtx.fillText(String(i+1),p.x+9,p.y-8);
  });
  if(tracePoints.length===2){traceCtx.beginPath();traceCtx.moveTo(tracePoints[0].x,tracePoints[0].y);traceCtx.lineTo(tracePoints[1].x,tracePoints[1].y);traceCtx.strokeStyle='#00a3ff';traceCtx.lineWidth=2;traceCtx.stroke();}
}
traceCanvas.addEventListener('click',(ev)=>{
  if(!traceImage)return;
  const r=traceCanvas.getBoundingClientRect();
  const x=(ev.clientX-r.left)*(traceCanvas.width/r.width), y=(ev.clientY-r.top)*(traceCanvas.height/r.height);
  if(tracePoints.length>=2)tracePoints=[];
  tracePoints.push({x,y}); drawTracePreview();
  $('undoCalibration').disabled=tracePoints.length===0;
  $('tracePattern').disabled=tracePoints.length!==2;
  $('calibrationStatus').textContent=tracePoints.length===1?'تم تحديد النقطة الأولى. اختاري الثانية.':'تم تحديد النقطتين. اكتبي المسافة الحقيقية ثم اضغطي إعادة الرسم.';
});
$('undoCalibration').addEventListener('click',()=>{tracePoints=[];drawTracePreview();$('tracePattern').disabled=true;$('undoCalibration').disabled=true;$('calibrationStatus').textContent='تم مسح النقط. اختاري نقطتين من جديد.';});
$('tracePattern').addEventListener('click',async()=>{
  if(!traceImage||tracePoints.length!==2)return;
  const known=parseFloat($('knownLength').value);
  if(!known||known<=0){$('calibrationStatus').textContent='أدخلي الطول الحقيقي بين النقطتين بالسنتيمتر.';return;}
  const fd=new FormData(); fd.append('image',$('patternPhoto').files[0]);
  fd.append('point1_x',(tracePoints[0].x/traceScale)*traceBackendScale); fd.append('point1_y',(tracePoints[0].y/traceScale)*traceBackendScale);
  fd.append('point2_x',(tracePoints[1].x/traceScale)*traceBackendScale); fd.append('point2_y',(tracePoints[1].y/traceScale)*traceBackendScale);
  fd.append('known_length_cm',known); fd.append('threshold',$('traceThreshold').value||0);
  fd.append('min_area',$('traceMinArea').value||2); fd.append('invert',$('traceInvert').checked?'true':'false');
  $('tracePattern').disabled=true; $('calibrationStatus').textContent='جاري تحويل الصورة إلى SVG...';
  try{
    const r=await fetch('/api/redraw',{method:'POST',body:fd});
    if(!r.ok){let msg='فشل التتبع';try{const d=await r.json();msg=d.detail||msg;}catch{}throw Error(msg);}
    const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download='pattern_image_trace_calibrated.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
    $('calibrationStatus').textContent='تم تنزيل SVG بالمقياس المحسوب. تحققي من البعد المعروف في CorelDRAW.';
  }catch(e){$('calibrationStatus').textContent=e.message;}
  finally{$('tracePattern').disabled=false;}
});
