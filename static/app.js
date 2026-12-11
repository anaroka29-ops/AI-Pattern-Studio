const photo=document.getElementById('photo'), preview=document.getElementById('preview');
const analyzeBtn=document.getElementById('analyze'), generateBtn=document.getElementById('generate');
const statusBox=document.getElementById('status'), analysisBox=document.getElementById('analysis');
let analysisData=null;
photo.addEventListener('change',()=>{const f=photo.files[0];if(!f)return;preview.src=URL.createObjectURL(f);preview.hidden=false;analysisData=null;generateBtn.disabled=true;analysisBox.hidden=true;statusBox.textContent='';});
analyzeBtn.addEventListener('click',async()=>{if(!photo.files[0]){statusBox.textContent='اختاري صورة أولاً.';return;}
statusBox.textContent='جاري تحليل نوع القطعة وتفاصيلها...';analyzeBtn.disabled=true;
try{const fd=new FormData();fd.append('image',photo.files[0]);const r=await fetch('/api/analyze',{method:'POST',body:fd});const d=await r.json();if(!r.ok)throw new Error(d.detail||'حدث خطأ');
analysisData=d;document.getElementById('analysisText').textContent=JSON.stringify(d,null,2);analysisBox.hidden=false;generateBtn.disabled=false;statusBox.textContent='تم تحليل الصورة. راجعي الوصف ثم أضيفي القياسات المتاحة.';
}catch(e){statusBox.textContent=e.message;}finally{analyzeBtn.disabled=false;}});
generateBtn.addEventListener('click',async()=>{if(!analysisData||!photo.files[0])return;statusBox.textContent='جاري إنشاء قطع الباترون...';generateBtn.disabled=true;
try{const fd=new FormData();fd.append('image',photo.files[0]);fd.append('analysis',JSON.stringify(analysisData));
[['bust','bust'],['waist','waist'],['hip','hip'],['shoulder','shoulder'],['length','garment_length'],['sleeve','sleeve_length'],['seam','seam_allowance']].forEach(([id,key])=>{const v=document.getElementById(id).value;if(v!=='')fd.append(key,v);});
const r=await fetch('/api/pattern',{method:'POST',body:fd});if(!r.ok){let d={};try{d=await r.json()}catch{}throw new Error(d.detail||'تعذر إنشاء الملف');}
const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='pattern_draft.svg';a.click();URL.revokeObjectURL(url);statusBox.textContent='تم تنزيل مسودة SVG. افتحيها في برنامج الرسم وراجعي مقياس الطباعة والقياسات.';
}catch(e){statusBox.textContent=e.message;}finally{generateBtn.disabled=false;}});
