// Opt-in local speech input, editable draft; no auto-send.
let voiceTimer=null,voiceSessionId=null,voiceActive=false,voiceFinishing=false;
function voiceUI(active,note=''){voiceActive=active;if(!active)voiceFinishing=false;$('voiceInput').setAttribute('aria-pressed',String(active));$('voiceInput').disabled=voiceFinishing;$('voiceStatus').hidden=!note;$('voiceStatus').textContent=note;$('voiceInput').title=active?tr('结束录音并转为文字','Finish and transcribe'):tr('语音输入','Voice input');}
async function cancelVoice(){clearTimeout(voiceTimer);await window.pywebview.api.voice_cancel();voiceUI(false);}
function bindVoice(){const b=$('voiceInput');if(!b)return;b.onclick=async()=>{
 if(voiceActive){if(!voiceFinishing){voiceFinishing=true;voiceUI(true,tr('正在完成转写…','Finalizing transcription…'));try{await window.pywebview.api.voice_finish();}catch(e){await cancelVoice();showToast(String(e),'error');}}return;}
 if(state.running){showToast(tr('当前任务正在运行','Task in progress'),'error');return}try{
 voiceSessionId=state.conv?.id||state.conversation?.id||null;const r=await window.pywebview.api.voice_begin(state.config.general.language);if(r.error)throw Error(r.error);
 voiceUI(true,tr('正在启动本地语音识别…','Starting local speech recognition…'));
 const tick=async()=>{if(!voiceActive)return;try{
  if((state.conv?.id||state.conversation?.id||null)!==voiceSessionId){await cancelVoice();return}
  const res=await window.pywebview.api.voice_status();
  if(['starting','recording','finishing'].includes(res.state)){
   const level=Math.max(0,Math.min(100,Number(res.level)||0));const partial=[res.text,res.partial].filter(Boolean).join(' ').slice(-160);
   const label=res.state==='starting'?tr('正在启动…','Starting…'):res.state==='finishing'||voiceFinishing?tr('正在完成转写…','Finalizing…'):tr('录音中 · 音量 ','Listening · level ')+level+'%';
   voiceUI(true,label+(partial?' · '+partial:''));voiceTimer=setTimeout(tick,180);return;
  }
  voiceUI(false);if(res.state==='error')throw Error(res.error);
  if(res.text){const input=$('input');input.value+=(input.value?' ':'')+res.text;input.dispatchEvent(new Event('input',{bubbles:true}));input.focus();showToast(tr('语音已转写，发送前可编辑','Transcribed; edit before sending'))}else showToast(tr('未识别到语音，可重试','No speech recognized. Try again.'));
 }catch(err){await cancelVoice();showToast(String(err),'error')}};voiceTimer=setTimeout(tick,180)
 }catch(err){voiceUI(false);showToast(String(err),'error')}};
 window.addEventListener('beforeunload',()=>{if(voiceActive)window.pywebview.api.voice_cancel()});
}
function speakLocal(text){if(!window.speechSynthesis){showToast('本机没有语音播放引擎','error');return}const synth=window.speechSynthesis;if(synth.speaking){synth.cancel();return}
 const lang=/[\u3400-\u9fff]/.test(text)?'zh':'en';const voice=synth.getVoices().find(v=>v.localService&&v.lang.toLowerCase().startsWith(lang));if(!voice){showToast('未检测到对应本地语音，请安装系统语音包','error');return}const u=new SpeechSynthesisUtterance(text.slice(0,5000));u.voice=voice;u.lang=voice.lang;synth.speak(u);
}
