// Opt-in local speech input, editable draft; no auto-send.
let voiceTimer=null,voiceSessionId=null,voiceActive=false;
function voiceUI(active,note=''){voiceActive=active;$('voiceInput').setAttribute('aria-pressed',String(active));$('voiceStatus').hidden=!note;$('voiceStatus').textContent=note;$('voiceInput').title=active?'停止语音输入':'语音输入'}
async function cancelVoice(){clearTimeout(voiceTimer);await window.pywebview.api.voice_cancel();voiceUI(false);}
function bindVoice(){const b=$('voiceInput');if(!b)return;b.onclick=async()=>{if(voiceActive){await cancelVoice();return}if(state.running){showToast('当前任务正在运行','error');return}try{
 voiceSessionId=state.conv?.id||state.conversation?.id||null;const r=await window.pywebview.api.voice_begin(state.config.general.language);if(r.error)throw Error(r.error);
 voiceUI(true,'正在聆听… 松口停顿可转写，点击取消');const tick=async()=>{if(!voiceActive)return;try{if((state.conv?.id||state.conversation?.id||null)!==voiceSessionId){await cancelVoice();return}const res=await window.pywebview.api.voice_status();if(res.state==='recording'){voiceTimer=setTimeout(tick,350);return}voiceUI(false);if(res.state==='error')throw Error(res.error);if(res.text){const input=$('input');input.value+=(input.value?' ':'')+res.text;input.dispatchEvent(new Event('input',{bubbles:true}));input.focus();showToast('语音已转写，请检查后发送')}else showToast('未识别到语音，可重试');}catch(err){await cancelVoice();showToast(String(err),'error')}};voiceTimer=setTimeout(tick,350)
 }catch(err){voiceUI(false);showToast(String(err),'error')}};
 window.addEventListener('beforeunload',()=>{if(voiceActive)window.pywebview.api.voice_cancel()});
}
function speakLocal(text){if(!window.speechSynthesis){showToast('本机没有语音播放引擎','error');return}const synth=window.speechSynthesis;if(synth.speaking){synth.cancel();return}
 const lang=/[\u3400-\u9fff]/.test(text)?'zh':'en';const voice=synth.getVoices().find(v=>v.localService&&v.lang.toLowerCase().startsWith(lang));if(!voice){showToast('未检测到对应本地语音，请安装系统语音包','error');return}const u=new SpeechSynthesisUtterance(text.slice(0,5000));u.voice=voice;u.lang=voice.lang;synth.speak(u);
}
