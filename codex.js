// No CLI discovery, catalog queries or authorization on launch.
let codexChoice=null,codexCandidate=null,codexSequence=0,codexTextModel=null,codexPrefs=null;
function codexScope(){
 const p=currentProvider();
 return !terminal&&p?.kind==='chatgpt_plan'&&p.selected_model?
   [state.conversation?.id||'',state.workspace,p.id,p.selected_model,state.mode]:null;
}
function codexModelKey(){const p=currentProvider();return p?.kind==='chatgpt_plan'?JSON.stringify([p.id,p.selected_model]):null}
function codexDefaultEnabled(){const key=codexModelKey();return !!key&&codexTextModel!==key}
function renderCodex(){
 const scope=codexScope(),b=$('codexPick'),key=codexModelKey();
 if(codexTextModel&&codexTextModel!==key)codexTextModel=null;
 if(codexChoice&&JSON.stringify(scope)!==codexChoice.scope){codexChoice=null;quickKey=null;}
 const active=!!scope&&codexDefaultEnabled();
 // Text-only mode remains explicit in Model settings, not a separate composer chip.
 b.hidden=!scope||!active;b.disabled=state.running||terminal;
 b.setAttribute('aria-pressed',String(active));
 b.textContent='Codex';
 b.title=active?tr('官方 Codex Agent · 设置','Official Codex Agent · settings'):tr('文本预览 · 切换到 Codex','Text preview · switch to Codex');
 b.setAttribute('aria-label',b.title);return active;
}
function resetCodex(disconnect){
 codexChoice=null;codexCandidate=null;codexSequence++;
 if(disconnect)window.pywebview.api.codex_disconnect().catch(()=>{});
 quickKey=null;renderCodex();refreshQuickEffort();
}
async function bindCodex(opts){
 if(!codexDefaultEnabled())return true;
 const scope=codexScope();if(!scope)return false;
 const scopeKey=JSON.stringify(scope),seq=++codexSequence;
 let choice=codexChoice;
 if(!choice||choice.scope!==scopeKey){
   const r=await window.pywebview.api.codex_probe(...scope,true);
   if(seq!==codexSequence||JSON.stringify(codexScope())!==scopeKey||state.task?.state==='stopping')return false;
   if(!r.ok){showToast(r.error||tr('Codex 验证已取消','Codex verification cancelled'),'error',6500);return false;}
   const c=r.capabilities,existing=$('quickEffort').value,key=codexModelKey();
   const preferred=existing||(codexPrefs?.key===key?codexPrefs.effort:'')||c.default;
   const effort=c.levels.includes(preferred)?preferred:c.default||'';
   choice={ticket:r.ticket,caps:c,scope:scopeKey,effort,fast:!!(c.fast&&codexPrefs?.key===key&&codexPrefs.fast)};
   codexChoice=choice;
   if(preferred&&!c.levels.includes(preferred)){
      refreshQuickEffort();showToast(tr('当前官方接口不支持所选思考档位，请重新选择后发送','The official runtime does not support that reasoning level. Choose again and send.'),'error',6500);return false;
   }
 }
 opts.codex={ticket:choice.ticket,fast:choice.fast};
 const desired=$('quickEffort').value||choice.effort;
 opts.effort=choice.caps.levels.includes(desired)?desired:choice.effort||'';
 return true;
}
async function openCodex(){
 if(state.running||terminal)return;
 if(!state.conversation)state.conversation=newDraft(state.workspace);
 const scope=codexScope();if(!scope)return;
 const p=currentProvider(),seq=++codexSequence;
 const label=(id,zh,en)=>$(id).textContent=tr(zh,en);
 codexCandidate=null;
 label('codexTitle','Codex Agent 设置','Codex Agent settings');
 label('codexDescription','本地检测不使用订阅额度。发送消息后，官方进程将使用当前 ChatGPT 订阅。工具沿用当前权限，工作区数据传输仍需授权。',
   'Checking locally uses no quota. Sending uses the selected ChatGPT plan. Tools follow current permissions. Workspace transfers still require authorization.');
 $('codexName').textContent=(p.model_metadata?.[p.selected_model]?.display_name||p.selected_model)+' · '+p.name;
 const folder=basename(state.workspace);
 $('codexScope').textContent=localize(permissionLabels[state.mode]?.[0]||state.mode)+' · '+(folder.toLowerCase()==='workspace'?tr('工作区','Workspace'):folder);
 $('codexScope').title=state.workspace;
 label('codexStatus','正在检查本地运行时与隔离能力…','Checking the local runtime and tool isolation…');
 label('codexEffortLabel','推理强度','Reasoning effort');
 label('codexFastLabel','快速模式','Fast mode');
 label('codexLimitsLabel','持续模式及可用工具限制','Persistent mode and tool limits');
 label('codexLimits','当前隔离线程不支持 Goal。此版本未验证原生 Persistent 与 Ultra，仅列出可用推理档。可用 RyoLume 内置工具和文本附件。扩展、协作与图片输入未接入此路径。',
 'Isolated threads reject Goal. Native Persistent and Ultra are unavailable in this build. Built-in tools and text attachments are supported. Extensions, team mode and images are unavailable here.');
 label('codexQuota','本地目录不能证明账号额度或具体模型可用。失败不会切换为付费 API。','The catalog cannot confirm account access or quota. Failures never switch to a paid API.');
 label('codexUsage','管理用量','Manage usage');
 label('codexCancel','取消','Cancel');
 label('codexEnable','仅下一条','Use Codex');
 $('codexText').textContent=tr('文本预览','Text preview');$('codexEnable').disabled=true;$('codexControls').hidden=true;
 $('codexFast').checked=false;$('codexControls').querySelector('details').open=false;
 $('codexDialog').showModal();$('codexCancel').focus();
 try{
   const r=await window.pywebview.api.codex_probe(...scope);
   if(seq!==codexSequence||!$('codexDialog').open)return;
   if(!r.ok||JSON.stringify(codexScope())!==JSON.stringify(scope)){
     $('codexStatus').textContent=r.error||tr('已取消或范围变化，请重试','Cancelled or scope changed. Try again.');return;
   }
   const c=r.capabilities;
   $('codexStatus').textContent='Codex '+c.version+' · '+tr('工具已隔离','Isolated tools');
   $('codexControls').hidden=false;
   $('codexFast').disabled=!c.fast;
   $('codexFastNote').textContent=c.fast?tr('快速模式可能使用更多额度，实际速度由服务决定。','Fast may use more quota. Actual speed depends on the service.'):
      tr('订阅与运行时未同时确认支持快速模式。','The account and runtime have not both advertised Fast.');
   const existing=$('quickEffort').value,el=$('codexEffort');
   el.closest('label').hidden=!c.levels.length;
   setEffortOptions(el,{values:c.levels,default:c.default},c.levels.includes(existing)?existing:c.default);
   if(!c.levels.length&&(c.ultra_listed||c.persistent_listed)){
     label('codexStatus','没有经过验证的可用推理档','No verified reasoning level is available');return;
   }
   const limits=state.config.budgets;
   $('codexQuota').textContent=tr('额度和模型权限以实际响应为准。上限为 ','Account access is verified on use. Limits are ')+
      [limits.max_model_requests+tr(' 次请求',' requests'),limits.max_total_tokens.toLocaleString()+' Token',limits.max_seconds+' s'].join(' · ')+
      tr('。仅统计已报告用量。',' based on reported usage.');
   codexCandidate={ticket:r.ticket,caps:c,scope:JSON.stringify(scope)};
   $('codexEnable').disabled=false;
 }catch{
   if(seq===codexSequence)label('codexStatus','无法连接到本地运行时','Could not connect to the local runtime');
 }
}
$('codexPick').onclick=openCodex;
$('codexUsage').onclick=()=>window.pywebview.api.open_plan_usage();
$('codexCancel').onclick=()=>$('codexDialog').close();
$('codexText').onclick=()=>{codexTextModel=codexModelKey();resetCodex(true);$('codexDialog').close();};
$('codexDialog').onclose=()=>{
 if(!codexChoice)resetCodex(true);
};
$('codexEnable').onclick=()=>{
 if(!codexCandidate||state.running||codexCandidate.scope!==JSON.stringify(codexScope()))return;
 codexTextModel=null;codexChoice={...codexCandidate,effort:$('codexEffort').value,fast:$('codexFast').checked};
 codexPrefs={key:codexModelKey(),effort:codexChoice.effort,fast:codexChoice.fast};
 codexCandidate=null;
 $('codexDialog').close();refreshQuickEffort();$('input').focus();
};
$('mode').addEventListener('change',()=>{if(codexChoice)refreshQuickEffort()});
