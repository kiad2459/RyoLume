// Lume is a second view of the existing Agent, not a second Agent session.
// A child-window file drop only stages user-selected files in the active draft.
let companionVisible=false,companionEpoch=0,companionStamp='',companionSync=Promise.resolve(),companionReceiving=false;
function companionScope(){
 const allow=!!(state.ready&&state.workspace&&state.conversation?.id&&!state.running&&!terminal&&!mediaBusy&&(!attachmentBusy||companionReceiving)&&!state.settingsOpen&&!anyModalOpen()&&!state.pendingApproval);
 const cid=state.conversation?.id||'',workspace=state.workspace||'';
 const stamp=JSON.stringify([allow,cid,workspace,state.ready?contextId():null,$('input')?.value||'',activeAttachments().map(a=>a.id)]);
 return {allow,cid,workspace,stamp};
}
function syncCompanionScope(){
 if(!companionVisible||!window.pywebview?.api.sync_companion_context)return Promise.resolve();
 const scope=companionScope();if(scope.stamp===companionStamp)return companionSync;
 companionStamp=scope.stamp;const epoch=++companionEpoch;
 companionSync=companionSync.catch(()=>{}).then(async()=>{
   if(!companionVisible)return;
   try{const r=await window.pywebview.api.sync_companion_context(epoch,scope.cid,scope.workspace,scope.allow);if(!r?.ok&&epoch===companionEpoch)companionStamp=''}catch{if(epoch===companionEpoch)companionStamp=''}
 });return companionSync;
}
function renderCompanionScale(raw){
 const scale=typeof raw==='number'&&Number.isFinite(raw)?Math.max(0.75,Math.min(1.6,Math.round(raw*100)/100)):1;
 const slider=$('companionScaleSlider'),valEl=$('companionScaleValue');
 if(slider)slider.value=String(scale);
 if(valEl)valEl.textContent=Math.round(scale*100)+'%';
 const row=$('companionSizePresets');
 if(row){for(const btn of row.querySelectorAll('button[data-companion-scale]')){
  const target=Number(btn.dataset.companionScale);
  const active=Math.abs(target-scale)<0.026;
  btn.classList.toggle('active',active);
  btn.setAttribute('aria-pressed',String(active));
 }}
}
async function applyCompanionScale(raw){
 if(!window.pywebview?.api.set_companion_scale)return;
 const scale=Math.max(0.75,Math.min(1.6,Math.round(Number(raw)*100)/100));
 if(!Number.isFinite(scale))return;
 renderCompanionScale(scale);
 try{const r=await window.pywebview.api.set_companion_scale(scale);if(r?.ok)renderCompanionScale(r.scale);}catch{}
}
async function refreshCompanionToggle(){
 const b=$('companionToggle');if(!b||!window.pywebview?.api.companion_info)return;
 try{const v=await window.pywebview.api.companion_info();const visible=!!v.visible;if(visible!==companionVisible)companionStamp='';companionVisible=visible;b.setAttribute('aria-pressed',String(visible));b.disabled=!v.supported;b.textContent=visible?tr('隐藏露弥','Hide Lume'):tr('启用露弥','Enable Lume');
  const menu=$('companionMenuBtn');if(menu){menu.disabled=!v.supported;menu.setAttribute('aria-checked',String(visible));$('companionMenuState').textContent=visible?tr('已开启','On'):tr('已关闭','Off');}
  const slider=$('companionScaleSlider');if(slider)slider.disabled=!v.supported;
  const row=$('companionSizePresets');if(row){for(const btn of row.querySelectorAll('button[data-companion-scale]'))btn.disabled=!v.supported;}
  renderCompanionScale(v.scale);
  if(visible)await syncCompanionScope();}catch{}
}
function bindCompanion(){
 const b=$('companionToggle');if(!b)return;
 const menu=$('companionMenuBtn');if(menu)menu.onclick=()=>{closeMenus();b.click();};
 b.onclick=async()=>{if(b.disabled)return;b.disabled=true;if(menu)menu.disabled=true;try{const v=await window.pywebview.api.set_companion_enabled(b.getAttribute('aria-pressed')!=='true');if(!v.ok)showToast(v.error||tr('无法打开露弥','Unable to open Lume'),'error')}catch{showToast(tr('无法打开露弥','Unable to open Lume'),'error')}finally{await refreshCompanionToggle()}};
 const sizeRow=$('companionSizePresets');
 if(sizeRow){for(const btn of sizeRow.querySelectorAll('button[data-companion-scale]')){
  btn.onclick=()=>applyCompanionScale(btn.dataset.companionScale);
 }}
 const slider=$('companionScaleSlider');
 if(slider){
  slider.addEventListener('input',()=>renderCompanionScale(Number(slider.value)));
  slider.addEventListener('change',()=>applyCompanionScale(Number(slider.value)));
 }
 $('input').addEventListener('input',()=>{syncCompanionScope()});
 // Also catches modal, model, workspace and attachment changes without exposing
 // paths or draft text to the child window. No polling/API calls while disabled.
 setInterval(()=>{if(companionVisible)syncCompanionScope()},350);
 // Initial binding runs before pywebview injects its API. Refresh again when
 // the native bridge is actually ready so the sidebar action is never stuck.
 window.addEventListener('pywebviewready',()=>refreshCompanionToggle(),{once:true});
 refreshCompanionToggle();
}
async function acceptCompanionDrop(event){
 const token=event?.value;
 if(typeof token!=='string')return;
 const reject=()=>window.pywebview.api.reject_companion_drop(token).catch(()=>{});
 if(companionReceiving){await reject();return}
 const initial=companionScope();
 await syncCompanionScope();
 if(!initial.allow||initial.stamp!==companionScope().stamp||event.cid!==initial.cid||event.epoch!==companionEpoch){await reject();showToast(tr('对话或工作区已变更，请重新拖放。','Conversation or workspace changed. Drop again.'),'error');return}
 const cid=initial.cid,epoch=companionEpoch;companionReceiving=true;attachmentBusy=true;renderAttachments();
 try{
   const r=await window.pywebview.api.consume_companion_drop(cid,token,epoch);
   if(r.error){showToast(r.error,'error');return}
   const items=Array.isArray(r.files)?r.files:[];
   // Complete read may run asynchronously while the user navigates or edits.
   // Roll back exact staged IDs even if the user switched away and back.
   if(epoch!==companionEpoch||initial.stamp!==companionScope().stamp||cid!==state.conversation?.id||state.running||terminal){
     for(const item of items)if(item.attachment)await window.pywebview.api.remove_attachment(cid,item.attachment.id);
     await reject();showToast(tr('对话或工作区已变更，请重新拖放。','Conversation or workspace changed. Drop again.'),'error');return;
   }
   if(items.length){
     attachmentDrafts.set(cid,[...(attachmentDrafts.get(cid)||[]),...items.map(item=>({...item.attachment,chars:item.chars,videoFrame:false}))]);
     showToast(tr('露弥已添加附件，等待发送。','Lume added attachments. Ready for your message.'));
   }
 }catch{await reject();showToast(tr('无法添加附件。','Unable to add attachments.'),'error')}
 finally{companionReceiving=false;attachmentBusy=false;renderAttachments();syncCompanionScope();if(cid===state.conversation?.id&&!state.settingsOpen&&!anyModalOpen())$('input').focus({preventScroll:true});}
}