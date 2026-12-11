const $=id=>document.getElementById(id);let analysisData=null;
$("photo").addEventListener("change",()=>{const f=$("photo").files[0];if(!f)return;$("preview").src=URL.createObjectURL(f);$("preview").hidden=false;analysisData=null;$("generate").disabled=true;$("analysis").hidden=true;});
$("analyze").addEventListener("click",async()=>{const f=$("photo").files[0];if(!f){$("status").textContent="اختاري صورة أولاً.";return;}const fd=new FormData();fd.append("image",f);$("status").textContent="جاري تحليل التصميم...";$("analyze").disabled=true;try{const r=await fetch("/api/analyze",{method:"POST",body:fd});const d=await r.json();if(!r.ok)throw Error(d.detail||"فشل التحليل");analysisData=d;$("analysis").textContent=JSON.stringify(d,null,2);$("analysis").hidden=false;$("generate").disabled=false;$("status").textContent="تم التعرف على التصميم. راجعي القياسات قبل إنشاء المسودة.";}catch(e){$("status").textContent=e.message;}finally{$("analyze").disabled=false;}});
$("generate").addEventListener("click",async()=>{if(!analysisData)return;const fd=new FormData();fd.append("image",$("photo").files[0]);fd.append("analysis",JSON.stringify(analysisData));for(const [id,key] of Object.entries({bust:"bust",waist:"waist",hip:"hip",shoulder:"shoulder",length:"garment_length",sleeve:"sleeve_length",inseam:"inseam",bicep:"bicep",wrist:"wrist",hem:"hem",bodice:"bodice_length",ease:"ease",seam:"seam_allowance"}))fd.append(key,$(id).value);$("status").textContent="جاري بناء المسودة...";$("generate").disabled=true;try{const r=await fetch("/api/pattern",{method:"POST",body:fd});if(!r.ok){const d=await r.json();throw Error(d.detail||"تعذر إنشاء الباترون");}const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="pattern_draft.svg";a.click();URL.revokeObjectURL(url);$("status").textContent="تم تنزيل SVG. افتحيه بمقياس 100% وراجعيه قبل القص.";}catch(e){$("status").textContent=e.message;}finally{$("generate").disabled=false;}});

// Lightweight image-to-SVG tracing. User can set final dimensions directly.
const traceCanvas=$('traceCanvas'),traceCtx=traceCanvas.getContext('2d');
let traceImage=null,tracePoints=[],traceScale=1,backendRatio=1;
$('patternPhoto').addEventListener('change',()=>{
 const f=$('patternPhoto').files[0];tracePoints=[];traceImage=null;$('tracePattern').disabled=!f;if(!f)return;
 const img=new Image();img.onload=()=>{traceImage=img;traceScale=Math.min(1,760/(window.innerWidth-60),520/img.naturalHeight,760/img.naturalWidth);
 traceCanvas.width=Math.max(1,Math.round(img.naturalWidth*traceScale));traceCanvas.height=Math.max(1,Math.round(img.naturalHeight*traceScale));
 backendRatio=Math.min(1,1500/Math.max(img.naturalWidth,img.naturalHeight));drawTracePreview();
 $('calibrationStatus').textContent='اكتبي أبعاد SVG النهائية، أو حددي نقطتين للمعايرة.';};img.src=URL.createObjectURL(f);
});
function drawTracePreview(){if(!traceImage)return;traceCtx.clearRect(0,0,traceCanvas.width,traceCanvas.height);traceCtx.drawImage(traceImage,0,0,traceCanvas.width,traceCanvas.height);
 tracePoints.forEach((p,i)=>{traceCtx.beginPath();traceCtx.arc(p.x,p.y,6,0,Math.PI*2);traceCtx.fillStyle=i===0?'#00a3ff':'#ff3b30';traceCtx.fill();});}
traceCanvas.addEventListener('click',ev=>{if(!traceImage)return;const r=traceCanvas.getBoundingClientRect();const x=(ev.clientX-r.left)*(traceCanvas.width/r.width),y=(ev.clientY-r.top)*(traceCanvas.height/r.height);
 if(tracePoints.length>=2)tracePoints=[];tracePoints.push({x,y});drawTracePreview();$('calibrationStatus').textContent=tracePoints.length===1?'حددي النقطة الثانية.':'تم تحديد نقطتي المعايرة.';});
$('undoCalibration').addEventListener('click',()=>{tracePoints=[];drawTracePreview();$('calibrationStatus').textContent='تم مسح النقط.';});
$('tracePattern').addEventListener('click',async()=>{
 if(!traceImage)return;const tw=parseFloat($('targetWidth').value),th=parseFloat($('targetHeight').value);
 const fd=new FormData();fd.append('image',$('patternPhoto').files[0]);
 if(tw>0){fd.append('target_width_cm',tw);if(th>0)fd.append('target_height_cm',th);}
 else if(tracePoints.length===2){fd.append('point1_x',tracePoints[0].x/traceScale*backendRatio);fd.append('point1_y',tracePoints[0].y/traceScale*backendRatio);
 fd.append('point2_x',tracePoints[1].x/traceScale*backendRatio);fd.append('point2_y',tracePoints[1].y/traceScale*backendRatio);fd.append('known_length_cm',$('knownLength').value);}
 else{$('calibrationStatus').textContent='اكتبي العرض النهائي أو حددي نقطتين وطولًا معروفًا.';return;}
 fd.append('threshold',$('traceThreshold').value||0);fd.append('min_area',$('traceMinArea').value||3);fd.append('invert',$('traceInvert').checked?'true':'false');
 $('tracePattern').disabled=true;$('calibrationStatus').textContent='جاري التتبع...';
 try{const r=await fetch('/api/redraw',{method:'POST',body:fd});if(!r.ok){let d={};try{d=await r.json()}catch{}throw Error(d.detail||'فشل التتبع');}
 const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='pattern_redraw_dimensioned.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
 $('calibrationStatus').textContent='تم إنشاء SVG. راجعي الأبعاد في CorelDRAW.';}catch(e){$('calibrationStatus').textContent=e.message;}finally{$('tracePattern').disabled=false;}
});
