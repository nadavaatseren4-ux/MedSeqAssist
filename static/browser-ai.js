// Verified project explanations are not attributed to the generative model.
function verifiedResearchAnswer(question){
 const q=String(question).toLowerCase();
 if(/dice/.test(q))return 'Dice оноо (Dice coefficient) нь таамагласан маск ба жишиг маскны давхцлыг хэмждэг. Dice = 2 × |A ∩ B| / (|A| + |B|) буюу 2TP / (2TP + FP + FN). 0-1 утгатай; 1 бол төгс давхцал. Энэ нь өвчний магадлал биш.';
 if(/(сегментчилэл|segmentation|segmentchil|segmentation)/.test(q) && /(юу|what|meaning|tailbar|yuu|gej|гэж)/.test(q))return 'Сегментчилэл нь зураг дахь сонирхож буй бүсийг пиксел бүрээр нь ангилан маск үүсгэх ажил. MedSegAssist дээр эрхтэн болон загварын тэмдэглэсэн бүсийг дүрсэн дээр ялгаж харуулна. Маск нь эмчийн онош биш.';
 if(/u.net|unet/.test(q))return 'U-Net нь дүрсийн орон зайн бүтэц, нарийн ирмэгийг хадгалах encoder–decoder сүлжээ. MedSegAssist нь ResNet34 encoder, 256 × 256 хэмжээтэй оролт, зураг болон чиглүүлэгч маск гэсэн хоёр суваг ашиглан сургасан жингээр сегментчилэл хийдэг.';
 if(/(medsegassist|энэ төсөл|ene tusul)/.test(q) && /(purpose|what|юу|yuu|зорилго|zori)/.test(q))return 'MedSegAssist бол CT, MRI, рентген, хэт авианы дүрсэнд сегментчилэл хийж, загварын гаралтыг тайлбарлах судалгааны веб апп. Энэ нь эмчийн оронд онош тавихгүй.';
 return null;
}
let browserAiWorker=null,browserAiBusy=false;
function runBrowserAI(messages,onStatus,onToken){
 if(browserAiBusy)return Promise.reject(Error('AI өмнөх асуултыг боловсруулж байна.'));
 if(!browserAiWorker && !confirm('Эхний удаа Qwen загвар ойролцоогоор 512 MB татна. Төхөөрөмж дээрээ AI ажиллуулах уу?'))return Promise.reject(Error('Загвар татахыг цуцаллаа.'));
 try{if(!browserAiWorker)browserAiWorker=new Worker('/local-ai-worker.js',{type:'module'});}catch(e){return Promise.reject(Error('Энэ хөтөч AI хөдөлгүүрийг дэмжихгүй байна.'));}
 return new Promise((resolve,reject)=>{
  browserAiBusy=true;
  const complete=()=>{browserAiBusy=false;browserAiWorker.onmessage=null;browserAiWorker.onerror=null;};
  browserAiWorker.onmessage=({data})=>{
   if(data.kind==='status'){onStatus?.(data.text);return;}
   if(data.kind==='token'){onToken?.(data.text);return;}
   complete();
   if(data.kind==='answer')resolve(data.text);
   else reject(Error(data.text||'AI загвар хариу өгсөнгүй.'));
  };
  browserAiWorker.onerror=()=>{complete();browserAiWorker.terminate();browserAiWorker=null;reject(Error('AI хөдөлгүүрийн алдаа. Өөр хөтөч эсвэл төхөөрөмж дээр туршина уу.'));};
  browserAiWorker.postMessage({messages});
 });
}
