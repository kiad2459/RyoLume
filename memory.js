// Trusted local interface only. No remote scripts, model responses or automatic saves.
const library=mk('dialog');library.id='library';document.body.append(library);
const openLibrary=action('',()=>libraryPage('notes'),'text-button','memoryButton');
openLibrary.append(glyph('cache'),mk('span',null,'本地记忆'));
$('extensions').before(openLibrary);
Object.assign(I18N_EN,{'本地记忆':'Local memory','本地命中':'Local hits','读取指纹':'File fingerprints','进度位置':'Checkpoint'});
let nextTask={},memoryScope;
function memoryOptions(){
 return {cid:state.conversation?.id,workspace:state.workspace,mode:state.mode,provider_id:currentProvider()?.id};
}
function contextId(){return JSON.stringify([memoryOptions(),currentProvider()?.base_url,currentProvider()?.selected_model])}
function taskOptions(consume=true){
 const data=nextTask.scope===contextId()?{effort:nextTask.effort,use_mcp:nextTask.use_mcp}:{use_mcp:false};
 if(consume)nextTask={};Object.assign(data,extensionTaskOptions(consume));if(persistentSelection?.scope===persistentScope())data.persistent={...persistentSelection.limits};return data;
}
async function localRequest(op,fields={}){
 if(memoryScope!==contextId())throw Error(tr('范围已变化，请重新打开','Scope changed. Reopen panel.'));
 const r=await window.pywebview.api.memory_manage(op,{...memoryOptions(),...fields});
 if(r.error)throw Error(r.error);
 return r;
}
function localError(err){
 const el=$('memoryError');if(el){el.textContent=err.message;el.scrollIntoView({block:'nearest'})}
}
function field(panel,label,id,value='',type='text'){
 const l=mk('label',null,label),el=mk(type==='textarea'?'textarea':'input');
 el.id=id;el.autocomplete='off';
 if(type!=='textarea')el.type=type;
 if(type==='checkbox'){el.checked=!!value;l.className='toggle';l.prepend(el)}
 else{el.value=value??'';l.append(el)}
 panel.append(l);return el;
}
function control(label,fn,primary=false,id=''){
 return action(label,()=>Promise.resolve().then(fn).catch(localError),primary?'primary':'secondary',id);
}
function memoryEdit(m={}){
 const box=$('bookBody');box.replaceChildren();
 const labels={session:tr('本会话','Conversation'),project:tr('项目事实','Project fact'),preference:tr('长期偏好','Preference')};
 const group=mk('div','libRow');box.append(group);
 for(const [kind,label] of Object.entries(labels)){
  const radio=field(group,label,'kind'+kind,kind===(m.kind||'session'),'radio');
  radio.name='noteKind';radio.value=kind;radio.checked=kind===(m.kind||'session');
 }
 const text=field(box,tr('已确认的内容 · 不要输入密码或密钥','Confirmed content · No passwords or keys'),'noteText',m.body,'textarea');
 const tags=field(box,tr('触发关键词 · 用逗号或空格分隔','Trigger keywords · comma or space separated'),'noteTags',m.tags);
 const source=field(box,tr('来源','Source'),'noteSource',m.source||tr('用户确认','User confirmed'));
 const expire=field(box,tr('失效时间 · 留空为长期有效','Expires · blank for no expiry'),'noteExpiry',m.expires?new Date((m.expires-new Date(m.expires*1000).getTimezoneOffset()*60)*1000).toISOString().slice(0,16):'','datetime-local');
 const active=field(box,tr('允许检索此条','Eligible for retrieval'),'noteActive',m.active??true,'checkbox');
 const row=mk('div','libRow');box.append(row);
 row.append(control(tr('确认保存','Confirm save'),async()=>{
  await localRequest('save',{id:m.id,updated:m.updated,kind:group.querySelector(':checked').value,body:text.value,tags:tags.value,source:source.value,active:active.checked,expires:expire.value?new Date(expire.value).getTime()/1000:0});
  await libraryPage('notes')
 },true,'noteSave'),control(tr('取消','Cancel'),()=>libraryPage('notes')));
 text.focus();
}
async function libraryPage(tab){
 if(state.running)return;
 memoryScope=contextId();
 const tabs={notes:tr('记忆','Memory'),options:tr('上下文与预算','Context & budget'),inspect:tr('本地检索','Local tools'),logs:tr('命令日志','Command logs')};
 library.replaceChildren();
 const h=mk('header');h.append(mk('h2',null,tr('本地记忆','Local memory')),control(tr('完成','Done'),()=>library.close(),false,'libDone'));
 const nav=mk('nav','libRow');for(const [key,label] of Object.entries(tabs))nav.append(control(label,()=>libraryPage(key),tab===key,'lib'+key));
 const error=mk('div');error.id='memoryError';error.role='alert';
 const box=mk('section');box.id='bookBody';
 const p=currentProvider();
 const privacy=mk('details');privacy.append(mk('summary',null,tr('全部范围的隐私控制','Privacy across all scopes')));
 const controls=mk('div','libRow');privacy.append(controls);
 for(const [op,title] of [['disable_all',tr('关闭全部检索','Disable all retrieval')],['erase_all',tr('删除全部记忆','Erase all notes')]]){
  controls.append(control(title,async()=>{
   if(await askConfirm(title,tr('影响此配置目录中的所有项目、会话和供应商。保留历史对话和单价设置。','All projects, chats and providers in this profile. Chat history and pricing are preserved.'),title)){
    await localRequest(op);library.close();showToast(title)
   }
  }))
 }
 library.append(h,nav,mk('small',null,[state.workspace,p?.name,p?.selected_model,localize(permissionLabels[state.mode][0])].filter(Boolean).join(' · ')),error,box,privacy);
 if(!library.open)library.showModal();
 library.scrollTop=0;
 try{
 if(tab==='inspect'){
  box.append(mk('p',null,tr('仅在当前工作区处理。最多 12 个相对路径，不调用模型。目录用 . 表示。','Up to 12 relative paths in this workspace. Use . for a directory. No model.')));
  const paths=field(box,tr('每行一个相对路径','One path per line'),'localPaths','.','textarea');
  const q=field(box,tr('关键词 · 文件内留空查找符号','Search · blank for symbols in files'),'localQuery');
  const bar=mk('div','libRow'),result=mk('pre');box.append(bar,result);
  for(const [operation,label] of Object.entries({find:tr('查找','Find'),stats:tr('统计','Stats'),compare:tr('比较','Diff'),compile:tr('Python 语法检查','Python syntax')})){
   bar.append(control(label,async()=>{error.textContent='';result.textContent=(await localRequest('inspect',{operation,paths:paths.value.trim().split('\n'),query:q.value})).text},operation==='find'));
  }
  return;
 }
 if(tab==='logs'){
  const r=await localRequest('logs');
  if(!r.files.length)box.append(mk('p',null,tr('当前会话暂无命令日志。','No command logs in this conversation.')));
  for(const name of r.files){
   const block=mk('details'),pre=mk('pre');block.append(mk('summary',null,name),pre);box.append(block);
   block.ontoggle=async()=>{if(block.open)try{pre.textContent=(await localRequest('log',{name})).text}catch(e){localError(e)}};
  }
  return;
 }
 const r=await localRequest('list'),cfg=r.settings;
 if(tab==='notes'){
  const top=mk('div','libRow');
  const on=field(top,tr('允许检索','Enable retrieval'),'memoryOn',cfg.enabled,'checkbox');
  on.onchange=async()=>{try{await localRequest('settings',{enabled:on.checked})}catch(e){on.checked=!on.checked;localError(e)}};
  top.append(control(tr('新增记忆','Add memory'),()=>memoryEdit(),true,'noteAdd'));box.append(top);
  box.append(mk('p',null,tr('按工作区、供应商、模型和权限隔离。每次发送前显示匹配原文，由你确认。','Isolated by workspace, provider, model and permission. Review each match before sending.')));
  for(const m of r.entries){
   const card=mk('article'),expired=m.expires&&m.expires<=Date.now()/1000;
   const type={session:tr('本会话','Conversation'),project:tr('项目事实','Project fact'),preference:tr('长期偏好','Preference')}[m.kind];
   card.append(mk('b',null,type+'  ·  '+m.tags),mk('p',null,m.body),mk('small',null,'#'+m.id+' · '+m.source+' · '+new Date(m.updated*1000).toLocaleString()+' · '+(!m.active||expired?tr('已失效','Inactive'):tr('有效','Active'))));
   const row=mk('div','libRow');
   row.append(control(tr('编辑','Edit'),()=>memoryEdit(m)),control(tr('删除','Delete'),async()=>{
    if(await askConfirm(tr('删除记忆','Delete memory'),m.body,tr('删除','Delete'))){await localRequest('delete',{id:m.id});await libraryPage('notes')}
   }));
   card.append(row);box.append(card)
  }
  if(!r.entries.length)box.append(mk('article',null,tr('此范围还没有记忆。只有你确认保存的内容会进入记忆库。','Nothing saved in this scope. Only you can add entries.')));
 }else{
  const grid=mk('div','libGrid');box.append(grid);
  const fields={};
  for(const [k,label] of Object.entries({threshold:tr('历史压缩阈值（字符）','History threshold (characters)'),max_usd:tr('每任务 USD 上限 · 0 关闭','USD per task · 0 disables'),price_in:tr('输入 USD / 百万 Token','Input USD / million tokens'),price_out:tr('输出 USD / 百万 Token','Output USD / million tokens')})){
   const input=field(grid,label,k,cfg[k],'number');input.min=k==='threshold'?1000:0;input.step='any';fields[k]=input;
  }
  const vector=field(box,tr('本地关键词向量排序（余弦）','Local keyword-vector ranking (cosine)'),'vector',cfg.vector,'checkbox');
  box.append(mk('small',null,tr('按实际输入、输出和自填单价估算，未含折扣。无 usage 时费用预算会阻止后续请求。请求数、Token、时长上限在设置 → Agent 与权限。','Flat rates on reported usage, before discounts. A cost cap stops on missing usage. Set request, token and time limits under Agent & permissions.')));
  const next=nextTask.scope===memoryScope?nextTask:{};
  const bar=mk('div','libRow');box.append(mk('h3',null,tr('仅下一次模型任务','Next model task only')),bar);
  const mcp=field(bar,tr('附带已启用的 MCP 工具','Include enabled MCP tools'),'nextMcp',next.use_mcp,'checkbox');
  let effort=next.effort||'';
  for(const v of ['',...r.efforts]){
   const el=field(bar,v||tr('沿用当前推理设置','Keep reasoning setting'),'effort'+v,'','radio');
   el.name='effort';el.checked=v===effort;el.onchange=()=>effort=v;
  }
  box.append(control(tr('保存设置','Save settings'),async()=>{
   await localRequest('settings',{...Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.value])),vector:vector.checked});
   nextTask={scope:memoryScope,use_mcp:mcp.checked,effort};library.close();showToast(localize('设置已保存'));
  },true,'saveMemoryOptions'))
 }
 }catch(e){localError(e)}
}
library.onclose=()=>{if(!library.open)library.replaceChildren()};


let showArchived=false,quickCaps=[],quickKey=null,quickSeq=0,quickPersistent=false;
const effortTitles={none:['关闭思考','Thinking off'],minimal:['极低','Minimal'],low:['低','Low'],medium:['中','Medium'],high:['高','High'],xhigh:['极高','Extra high'],max:['最高','Max'],ultra:['Ultra','Ultra']};
function setEffortOptions(el,caps,preferred){
  const old=preferred||el.value;el.replaceChildren();
  for(const v of caps.values||[]){const title=effortTitles[v]||[v,v];const o=mk('option',null,tr(title[0],title[1]));o.value=v;el.append(o);}
  el.value=(caps.values||[]).includes(old)?old:caps.default||(caps.values||[])[0]||'';
  syncSelects();
}
async function refreshQuickEffort(){
  const p=currentProvider(), el=$('quickEffort');
  if(renderCodex()&&codexChoice){
    quickSeq++;quickKey=null;quickPersistent=false;
    quickCaps=codexChoice.caps.levels;
    const active=el.dataset.codexTicket===codexChoice.ticket;
    el.dataset.codexTicket=codexChoice.ticket;
    setEffortOptions(el,{values:quickCaps,default:codexChoice.effort},active?el.value:codexChoice.effort);
    el.disabled=state.running||terminal||!quickCaps.length;
    $('quickEffortPick').classList.toggle('unavailable',!quickCaps.length);
    renderPersistent();return;
  }
  delete el.dataset.codexTicket;
  const key=JSON.stringify([p?.id,p?.kind,p?.base_url,p?.selected_model,p?.reasoning_effort,p?.model_metadata?.[p?.selected_model],document.documentElement.lang]);
  if(key===quickKey)return;
  const serial=++quickSeq;quickKey=key;quickCaps=[];quickPersistent=false;el.disabled=true;$('quickEffortPick').classList.add('unavailable');renderEffortSlider();
  el.replaceChildren();const blank=mk('option',null,tr('推理强度 · 不可调','Effort · unavailable'));blank.value='';el.append(blank);
  if(!p||!p.selected_model){syncSelects();return}
  try{
    const r=await window.pywebview.api.provider_capabilities(p.id,p.selected_model);
    if(serial!==quickSeq)return;
    quickPersistent=p.kind!=='chatgpt_plan'&&r.capabilities?.tool_calling?.declared===true;
    const caps=r.capabilities?.reasoning;if(!caps?.adjustable){syncSelects();renderPersistent();return}
    $('quickEffortPick').classList.remove('unavailable');quickCaps=caps.values;setEffortOptions(el,caps,p.reasoning_effort);el.disabled=state.running||terminal;renderPersistent();
  }catch(e){if(serial===quickSeq){quickKey=null;el.disabled=true;syncSelects()}}
}
let persistentSelection=null,persistentGrant=null;
function persistentScope(){const p=currentProvider();return quickPersistent&&p?.selected_model&&p.kind!=="chatgpt_plan"?JSON.stringify([p.id,p.selected_model,state.workspace]):null}
function renderPersistent(){
  const scope=persistentScope(),row=$('persistentRow'),b=$('persistentToggle');
  const p=currentProvider(),plan=p?.kind==="chatgpt_plan";
  row.hidden=!p||terminal||!scope;
  if(persistentSelection?.scope!==scope)persistentSelection=null;
  if(persistentGrant?.scope!==scope)persistentGrant=null;
  b.disabled=state.running||terminal||!scope;
  b.setAttribute('aria-pressed',String(!!persistentSelection));
  const why=plan?(codexChoice?tr('当前隔离线程不支持 Goal，未验证原生 Persistent','Isolated threads reject Goal. Native Persistent is unavailable.'):tr('文本预览不支持持续执行。可点 Codex 检测运行时。','No Persistent mode in text preview. Select Codex to check the runtime.')):'';
  const budget=persistentSelection?tr('本次长任务上限','Long-task caps')+' · '+persistentSelection.limits.max_model_requests+' / '+persistentSelection.limits.max_total_tokens.toLocaleString()+' Token / '+persistentSelection.limits.max_seconds+' s':'';
  b.title=why||budget||tr('持续模式 · 有限任务预算','Persistent mode · bounded task budget');
  $('persistentSummary').textContent=budget||why;
  renderEffortSlider();
}
function enablePersistent(){
  const scope=persistentScope();
  if(!scope||state.running||terminal)return;
  if(persistentSelection)return;
  if(persistentGrant?.scope===scope){persistentSelection=persistentGrant;if(quickCaps.length)$('quickEffort').value=quickCaps.at(-1);renderPersistent();return}
  const b=state.config?.budgets||{};
  $('persistentRequests').value=Math.max(30,b.max_model_requests||12);
  $('persistentTokens').value=Math.max(120000,b.max_total_tokens||50000);
  $('persistentSeconds').value=Math.max(900,b.max_seconds||300);
  $('persistentTools').value=Math.max(24,state.config?.general?.max_tool_calls||12);
  if(!$('persistentDialog').open)$('persistentDialog').showModal();
}
$('persistentToggle').onclick=()=>{if(persistentSelection){persistentSelection=null;renderPersistent()}else enablePersistent()};
$('persistentCancel').onclick=()=>{$('persistentDialog').close();renderPersistent()};
$('persistentConfirm').onclick=()=>{
  const scope=persistentScope();if(!scope||state.running)return;
  const fields=[['max_model_requests','persistentRequests'],['max_total_tokens','persistentTokens'],['max_seconds','persistentSeconds'],['max_tool_calls','persistentTools']];
  const limits={};
  for(const [key,id] of fields){const el=$(id),v=el.valueAsNumber;if(!el.checkValidity()||!Number.isInteger(v)){el.reportValidity();el.focus();return}limits[key]=v;}
  persistentGrant=persistentSelection={scope,limits};
  if(quickCaps.length)$('quickEffort').value=quickCaps.at(-1);
  $('persistentDialog').close();renderPersistent();
};
Object.assign(I18N_EN,{'持续任务预算':'Persistent task budget','仅长任务使用独立预算。普通对话仍走一次请求；权限、取消和重复执行保护不变。':'Long tasks use a separate budget. Plain chat remains one request; permissions, cancellation and loop protection stay in place.','模型请求上限':'Maximum model requests','累计观测 Token 上限':'Observed token cap','运行时间上限（秒）':'Time limit (seconds)','工具步数上限':'Maximum tool steps','启用':'Enable','持续模式':'Persistent mode'});
let effortExpanded=false,effortDragging=false,effortFlowFrame=0,effortFlowAnimation=null,effortFlowRate=0;
function syncEffortFlowRate(strength){
  const rate=.32+3.28*strength;
  const panel=$('effortSliderPanel');
  panel.dataset.flowRate=rate.toFixed(3);
  if(effortFlowFrame)return;
  effortFlowFrame=requestAnimationFrame(()=>{
    effortFlowFrame=0;
    const desired=Number(panel.dataset.flowRate);
    const svg=$('effortPulse').querySelector('svg');
    const wave=svg.getAnimations().find(a=>a.animationName==='ryo-ink-flow');
    if(!wave)return;
    if(wave!==effortFlowAnimation||Math.abs(desired-effortFlowRate)>.001){
      // updatePlaybackRate preserves current timeline phase; avoid CSS duration restarts.
      if(typeof wave.updatePlaybackRate==='function')wave.updatePlaybackRate(desired);
      else wave.playbackRate=desired;
      effortFlowAnimation=wave;effortFlowRate=desired;
    }
  });
}
function renderEffortSlider(){
  const range=$('effortSlider'),values=quickCaps,select=$('quickEffort'),panel=$('effortSliderPanel');
  const inline=$('effortInline'),button=$('quickEffortPick');
  inline.hidden=!values.length||terminal;
  if(inline.hidden)effortExpanded=false;
  inline.dataset.expanded=String(effortExpanded);
  panel.inert=!effortExpanded;panel.setAttribute('aria-hidden',String(!effortExpanded));
  button.setAttribute('aria-expanded',String(effortExpanded));
  const hasPersistent=!!persistentScope()&&values.length>0;
  const active=hasPersistent&&!!persistentSelection;
  const index=active?values.length:Math.max(0,values.indexOf(select.value)),last=Math.max(0,values.length-1+(hasPersistent?1:0));
  if(range.max!==String(last))range.max=String(last);
  if(!effortDragging&&range.value!==String(index))range.value=String(index);
  range.disabled=last===0||select.disabled;
  const title=active?['持续','Persistent']:effortTitles[values[index]]||[values[index]||'—',values[index]||'—'],label=tr(title[0],title[1]);
  $('effortSliderValue').textContent=label;range.setAttribute('aria-valuetext',label);
  const strength=last?index/last:0;
  panel.style.setProperty('--effort-progress',String(strength*100)+'%');
  panel.style.setProperty('--effort-intensity',String(strength));
  inline.style.setProperty('--effort-tone',String(strength));
  const pickLabel=button.querySelector('.pick-label');if(pickLabel&&active)pickLabel.textContent=label;
  syncEffortFlowRate(strength);if(typeof updateReasoningGlassTone==='function')updateReasoningGlassTone(strength);
  panel.classList.toggle('effort-inactive',range.disabled);
  button.title=tr('推理强度 · '+label+'（滑动调整）','Reasoning effort · '+label+' (slide to change)');
}
function chooseEffortIndex(index){
  if($('quickEffort').disabled||!Number.isInteger(index)||!quickCaps[index])return;
  if(persistentSelection){persistentSelection=null;renderPersistent();}
  if($('quickEffort').value!==quickCaps[index]){
    $('quickEffort').value=quickCaps[index];$('quickEffort').dispatchEvent(new Event('change',{bubbles:true}));
  }
  renderEffortSlider();
}
const effortRange=$('effortSlider');
effortRange.addEventListener('pointerdown',()=>{if(effortRange.disabled)return;effortDragging=true;effortRange.step='any';});
effortRange.addEventListener('input',e=>{
  const i=Math.max(0,Math.min(Number(e.target.max),Math.round(Number(e.target.value))));
  if(i===quickCaps.length&&persistentScope()){
    if(!effortDragging)enablePersistent();
    return;
  }
  if(quickCaps[i]&&($('quickEffort').value!==quickCaps[i]||persistentSelection))chooseEffortIndex(i);
});
function settleEffort(commit=false){
  if(!effortDragging)return;
  const enter=commit&&persistentScope()&&Math.round(Number(effortRange.value))===quickCaps.length;
  effortDragging=false;effortRange.step='1';renderEffortSlider();
  if(enter)enablePersistent();
}
window.addEventListener('pointerup',()=>{if(effortDragging)requestAnimationFrame(()=>settleEffort(true))},true);
window.addEventListener('pointercancel',()=>settleEffort(false),true);
window.addEventListener('blur',()=>settleEffort(false));
effortRange.addEventListener('change',()=>settleEffort(true));
effortRange.addEventListener('keydown',e=>{
  if(!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp','Home','End'].includes(e.key)||effortRange.disabled)return;
  e.preventDefault();settleEffort(false);
  const max=Number(effortRange.max),i=persistentSelection?quickCaps.length:quickCaps.indexOf($('quickEffort').value);
  const next=e.key==='Home'?0:e.key==='End'?max:Math.max(0,Math.min(max,i+(['ArrowRight','ArrowUp'].includes(e.key)?1:-1)));
  if(next===quickCaps.length&&persistentScope())enablePersistent();else chooseEffortIndex(next);
});
$('quickEffortPick').removeAttribute('aria-haspopup');
$('quickEffortPick').setAttribute('aria-controls','effortSliderPanel');
$('quickEffortPick').querySelector('.glyph')?.remove();
const effortArrow=glyph('right');effortArrow.classList.add('effort-chevron');$('quickEffortPick').append(effortArrow);
$('quickEffortPick').onclick=()=>{if($('quickEffort').disabled)return;effortExpanded=!effortExpanded;renderEffortSlider();if(effortExpanded)setTimeout(()=>{if(effortExpanded&&!$('effortSlider').disabled)$('effortSlider').focus({preventScroll:true})},260);else $('quickEffortPick').focus({preventScroll:true})};
window.__effortInlineReady=true;document.addEventListener('visibilitychange',()=>document.documentElement.classList.toggle('effort-window-hidden',document.hidden));
$('archiveToggle').onclick=async()=>{if(state.running)return;showArchived=!showArchived;$('archiveToggle').textContent=showArchived?tr('返回会话','Active chats'):tr('已归档','Archived');await refreshConversations()};
function historyActions(anchor,row){
 if(state.running)return;
 const items=[
 {label:tr('重命名','Rename'),run:async()=>{const title=await askRename(row.title);if(title===null)return;const r=await window.pywebview.api.rename_conversation(row.id,title);if(r.error)return showToast(r.error,'error');if(state.conversation?.id===row.id){state.conversation.title=r.conversation.title;renderConversationHeader()}await refreshConversations()}},
 {label:row.archived?tr('恢复','Restore'):tr('归档','Archive'),run:async()=>{const r=await window.pywebview.api.archive_conversation(row.id,!row.archived);if(r.error)return showToast(r.error,'error');if(!row.archived&&state.conversation?.id===row.id){state.conversation=newDraft(state.workspace);renderAll()}await refreshConversations()}},
 {label:tr('删除','Delete'),run:async()=>{if(!(await askConfirm(tr('删除会话？','Delete chat?'),row.title,tr('删除','Delete'))))return;const r=await window.pywebview.api.delete_conversation(row.id);if(r.error)return showToast(r.error,'error');if(state.conversation?.id===row.id){state.conversation=newDraft(state.workspace);renderAll()}await refreshConversations()}}
 ];choices(anchor,items,true);
}
const persona=document.createElement('div');persona.className='field';
const personaLabel=mk('label',null,tr('对话风格','Response style'));
const personaSelect=mk('select');personaSelect.id='personaStyle';
for(const [v,labels] of Object.entries({natural:['自然随和','Natural'],rational:['理性专业','Professional'],concise:['简洁直接','Concise'],patient:['耐心讲解','Patient'],custom:['自定义','Custom']})){
 const opt=mk('option',null,tr(labels[0],labels[1]));opt.value=v;personaSelect.append(opt)
}
const personaText=mk('textarea');personaText.id='personaCustom';personaText.maxLength=500;personaText.placeholder=tr('自定义表达风格（不改变权限）','Custom response style (does not grant permissions)');
personaLabel.append(personaSelect);persona.append(personaLabel,personaText);
$('prefStartup').closest('.settingRow')?.after(persona);
attachSelect(personaSelect);
personaSelect.addEventListener('change',()=>savePrefs({general:{personality:personaSelect.value}},true));
personaText.addEventListener('change',()=>savePrefs({general:{custom_style:personaText.value}},true));

Object.assign(I18N_EN,{"已归档":"Archived","返回会话":"Active chats","会话操作":"Conversation actions","推理强度 · 未配置":"Effort · not configured","推理强度 · 不可调":"Effort · unavailable","对话风格":"Response style","自然随和":"Natural","理性专业":"Professional","简洁直接":"Concise","耐心讲解":"Patient","自定义表达风格（不改变权限）":"Custom response style (does not grant permissions)","关闭思考":"Thinking off","最高":"Max","极低":"Minimal","超高":"Extra high","极高":"Ultra","远程授权按端点和工作区保存，可随时撤销；本地执行授权在退出后失效。":"Remote grants persist by endpoint and workspace until revoked; local grants expire on exit."});

Object.assign(I18N_EN,{"自定义":"Custom"});
