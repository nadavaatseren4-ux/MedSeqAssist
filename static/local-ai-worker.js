// Inference runs on the visitor's device; prompts are not sent to a hosted LLM.
let generatorPromise;
let Streamer;
let busy = false;
const SYSTEM = "You are MedSegAssist, an educational project assistant. Answer clearly in the user's language. For Mongolian Latin transliteration, reply in Mongolian Cyrillic. Explain medical imaging and machine learning as research concepts. Do not make a diagnosis, prescribe, invent facts or report case findings. If uncertain say so. Keep the answer very short (1-3 sentences), no unverified medical formulas. MedSegAssist is a research web app for CT, MRI, X-ray and ultrasound. It uses U-Net with a ResNet34 encoder and a guiding mask; the final diagnosis is made by a qualified clinician.";
async function getGenerator(){
  if(!generatorPromise){
    generatorPromise = (async()=>{
      const {pipeline,env,TextStreamer} = await import('https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1');
      Streamer=TextStreamer;
      env.allowLocalModels=false;
      env.useBrowserCache=true;
      return pipeline('text-generation','onnx-community/Qwen2.5-0.5B-Instruct',{
        device:'wasm',dtype:'q8',
        progress_callback:p=>{
          if(p.status==='progress') self.postMessage({kind:'status',text:'Загвар татаж байна: '+Math.round(p.progress||0)+'%'});
          else if(p.status==='ready') self.postMessage({kind:'status',text:'Загвар бэлэн'});
        }
      });
    })().catch(e=>{generatorPromise=null;throw e});
  }
  return generatorPromise;
}
self.onmessage=async ({data})=>{
  if(busy)return;
  busy=true;
  try{
    if(!data||!Array.isArray(data.messages))throw Error('Invalid message');
    self.postMessage({kind:'status',text:'AI загвар бэлтгэж байна…'});
    const generator=await getGenerator();
    const history=data.messages.slice(-8).filter(x=>['user','assistant'].includes(x.role)).map(x=>({role:x.role,content:String(x.content).slice(0,1500)}));
    self.postMessage({kind:'status',text:'Төхөөрөмж дээр хариулт үүсгэж байна…'});
    const streamer = new Streamer(generator.tokenizer,{skip_prompt:true,skip_special_tokens:true,callback_function:token=>self.postMessage({kind:'token',text:token})});
    const output=await generator([{role:'system',content:SYSTEM},...history],{max_new_tokens:96,do_sample:false,return_full_text:false,streamer});
    const result=output?.[0]?.generated_text;
    const answer=Array.isArray(result)?result.filter(x=>x.role==='assistant').at(-1)?.content:result;
    if(typeof answer!=='string'||!answer.trim())throw Error('Empty generation');
    self.postMessage({kind:'answer',text:answer.trim()});
  }catch(e){
    self.postMessage({kind:'error',text:'AI загвар ачаалагдсангүй. Тогтвортой интернэт, хангалттай RAM-тай Chrome/Edge дээр дахин оролдоно уу.'});
  }finally{busy=false;}
};
