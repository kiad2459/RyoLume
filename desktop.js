// Keep persisted permission values stable across locales.
const permissionLabels={
 '只读规划':['只读模式','Read-only','仅分析和读取允许的文件，不写入、不运行命令。','Analyze and read allowed files only. No edits or commands.'],
 '严格确认':['逐项审批','Ask for approval','每次写入文件和执行命令都要确认。','Confirm every file write and command.'],
 '受信任工作区':['工作区编辑','Workspace editing','自动编辑授权工作区内允许的文件，命令仍需审批。','Edit allowed workspace files automatically. Confirm every command.'],
 '低打扰':['受信任执行','Trusted execution','自动编辑授权工作区，仅白名单低风险命令免批。','Edit authorized workspace files automatically. Only allowlisted low-risk commands skip approval.'],
 '全机访问':['全机访问','Full computer access','本窗口主动选择；当前账户可访问的本地路径。工作区自动编辑，支持跨目录读取和公开搜索。外部修改、外传及其他命令在输入框确认。','Opt in for this window. Access account-readable local paths; ordinary workspace edits are granted once; external transfer, outside edits and non-allowlisted commands still require review.']
};
const tr=(zh,en)=>resolveLocale()==='en'?en:zh;
for(const [k,[zh,en,d,e]] of Object.entries(permissionLabels)){
 Object.assign(I18N_EN,{[zh]:en,[d]:e});
 const card=document.querySelector('[data-mode="'+k+'"]');
 card.querySelector('h4').textContent=zh;card.querySelector('p').textContent=d;$('modeCards').append(card);
}
Object.assign(I18N_EN,{'扩展':'Extensions','返回对话':'Back to chat','添加供应商':'Add provider','停止':'Stop','用量来源':'Usage source','只读模式不允许执行命令':'Commands are disabled in read-only mode','也可在对话输入框旁逐任务选择。只读模式不会写入或执行命令。':'Change this per task below the input. Read-only blocks writes and commands.','工作区':'Workspace','本地终端':'Local terminal','切换模型':'Switch model','在本地执行 PowerShell 命令':'Run a local PowerShell command','模型与供应商设置':'Model and provider settings'});
function approvalDisplay(s){
 for(const [k,[zh,en,d,e]] of Object.entries(permissionLabels)){
  if(s.startsWith('执行权限：'+k))return tr('执行权限：'+zh+'\n'+d,'Permission: '+en+'\n'+e)+'\n'+s.split('\n').slice(2).join('\n').replace('工作区：',tr('工作区：','Workspace: ')).replace('授权仅当前窗口会话内有效，可随时在“Agent 与权限”中查看和撤销。',tr('授权仅当前窗口会话内有效，可随时在“Agent 与权限”中查看和撤销。','This window only. Revoke in Agent & permissions.'));
 }
 return s;
}
const icons={
 warning:'M10 2L19 17H1ZM10 7V11M10 14V14.1',
 min:'M2.5 10h15',max:'M3 3h14v14H3Z',restore:'M3 6H14V17H3ZM6 3H17V14',close:'M3.5 3.5l13 13M16.5 3.5l-13 13',
 side:'M2 4Q2 2.5 4 2.5H16Q18 2.5 18 4V16Q18 17.5 16 17.5H4Q2 17.5 2 16ZM7 3V17',
 sun:'M14 10A4 4 0 1 1 6 10A4 4 0 1 1 14 10M10 1V3M10 17V19M1 10H3M17 10H19M4 4L5 5M15 15L16 16M4 16L5 15M15 5L16 4',
 moon:'M17.6 12A8 8 0 0 1 8 2.4A8 8 0 1 0 17.6 12Z',
 gear:'M8 2H12L12.6 4.1L14 5L16.3 4.6L18.2 8L16.6 9.5V11L18.1 12.3L16.2 15.7L14 15.2L12.5 16L12 18H8L7.5 16L6 15.2L3.8 15.7L1.9 12.3L3.4 11V9.5L1.8 8L3.7 4.6L6 5L7.4 4.1ZM13 10A3 3 0 1 1 7 10A3 3 0 1 1 13 10',
 terminal:'M2 3H18V17H2ZM5 7L8 10L5 13M11 13H15',up:'M10 17V3M4 9L10 3L16 9',down:'M5 8L10 13L15 8',
 folder:'M2 16V4H8L10 6H18V16Z',shield:'M10 2L17 5Q17 15 10 18Q3 15 3 5Z',check:'M3 10L8 15L17 5',
 box:'M10 2L18 6V14L10 18L2 14V6ZM2 6L10 10L18 6M10 10V18',
 plus:'M3 10H17M10 3V17',back:'M3 10H17M9 4L3 10L9 16',search:'M14 8A6 6 0 1 1 2 8A6 6 0 1 1 14 8M13 13L18 18',
 ext:'M2 3H8V9H2ZM12 3H18V9H12ZM2 13H8V19H2ZM12 16H18M15 13V19',
 info:'M18 10A8 8 0 1 1 2 10A8 8 0 1 1 18 10M10 9V14M10 6V6.3',
 pulse:'M1 10H6L9 3L12 17L15 10H19',stop:'M5 5H15V15H5Z',cache:'M3 4H17V9H3ZM3 12H17V17H3Z',
 speed:'M2 15A8 8 0 1 1 18 15M10 12L14 8',cost:'M18 10A8 8 0 1 1 2 10A8 8 0 1 1 18 10M7 8H13M7 12H13'
};
function glyph(name){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 20 20');svg.setAttribute('class','glyph');svg.setAttribute('aria-hidden','true');p.setAttribute('d',icons[name]);svg.append(p);return svg;
}
function iconOnly(id,key){$(id).replaceChildren(glyph(key))}
for(const [id,key] of Object.entries({winMin:'min',winMax:'max',winClose:'close',sidebarToggle:'side',themeQuick:'moon',send:'up',manual:'terminal'}))iconOnly(id,key);
new MutationObserver(()=>iconOnly('winMax',document.body.classList.contains('maximized')?'restore':'max')).observe(document.body,{attributes:true,attributeFilter:['class']});
for(const [id,key,label] of [['settingsBtn','gear','设置'],['extensions','ext','扩展'],['addProvider','plus','添加供应商'],['stop','stop','停止'],['settingsBack','back','返回对话'],['newChat','plus','新建对话']])$(id).replaceChildren(glyph(key),mk('span',null,label));
document.querySelectorAll('.tab-mark').forEach((el,i)=>el.replaceChildren(glyph(['gear','box','shield','folder','sun','info'][i])));
document.querySelector('.search-icon').replaceChildren(glyph('search'));
document.querySelectorAll('.rs-item').forEach((el,i)=>{if(![0,2,4].includes(i))el.prepend(glyph(['pulse','box','cache','speed','side','cost'][i]))});
for(const id of ['workspaceBtn','workspaceSidebarBtn','modelChip']){
 const b=$(id);b.firstElementChild.replaceWith(glyph(id==='modelChip'?'box':'folder'));
 if(id!=='modelChip')b.lastElementChild.remove();
 b.append(glyph('down'));b.setAttribute('aria-haspopup','listbox');
}
let terminal=false,switching=false,agentDraft='',commandDraft='';
$('manual').setAttribute('aria-label','本地终端');$('manual').setAttribute('aria-pressed','false');
function toggleTerminal(){
 if(state.running)return;
 const input=$('input');
 if(terminal){commandDraft=input.value;input.value=agentDraft}else{agentDraft=input.value;input.value=commandDraft}
 terminal=!terminal;document.body.classList.toggle('terminal',terminal);
 $('manual').setAttribute('aria-pressed',String(terminal));$('termLabel').hidden=!terminal;
 $('termLabel').textContent=tr('本地 PowerShell · 不调用模型','Local PowerShell · No model');
 input.placeholder=terminal?'PowerShell >':tr('告诉 RyoLume 你想完成什么…','What would you like RyoLume to do?');
 $('send').setAttribute('aria-label',terminal?'在本地执行 PowerShell 命令':'发送任务');
 $('modelChip').disabled=terminal;renderAttachments();autoGrow();input.focus();
}
const popup=mk('div');popup.id='choice';popup.popover='manual';popup.setAttribute('role','listbox');document.body.append(popup);
let owner=null;
function dismiss(focus=true){
 if(!owner)return;
 const old=owner;owner=null;popup.hidePopover();old.setAttribute('aria-expanded','false');if(focus)old.focus({preventScroll:true});
}
function focusChoice(button){
 if(!button)return;
 button.focus({preventScroll:true});
 const item=button.getBoundingClientRect(),box=popup.getBoundingClientRect();
 if(item.bottom>box.bottom)popup.scrollTop+=item.bottom-box.bottom+4;
 else if(item.top<box.top)popup.scrollTop+=item.top-box.top-4;
}
function choices(b,items,wide=false){
 if(owner===b){dismiss();return}
 dismiss(false);closeMenus();owner=b;popup.replaceChildren();
 b.setAttribute('aria-controls','choice');b.setAttribute('aria-expanded','true');
 popup.setAttribute('aria-label',b.getAttribute('aria-label')||b.textContent);
 for(const item of items){
  const btn=mk('button'),text=mk('span',null,item.label);
  btn.type='button';btn.tabIndex=-1;btn.setAttribute('role','option');btn.setAttribute('aria-selected',String(!!item.on));
  if(item.help)text.append(mk('small',null,item.help));
  btn.append(text);if(item.on)btn.append(glyph('check'));
  btn.onclick=()=>{dismiss();item.run()};popup.append(btn);
 }
 const r=b.getBoundingClientRect(),above=r.top>innerHeight-r.bottom;
 Object.assign(popup.style,{width:Math.min(innerWidth-24,Math.max(r.width,wide?362:218))+'px',maxHeight:Math.min(410,(above?r.top:innerHeight-r.bottom)-16)+'px'});
 popup.showPopover();
 popup.style.left=Math.max(10,Math.min(innerWidth-popup.offsetWidth-10,r.left))+'px';popup.style.top=(above?r.top-popup.offsetHeight-6:r.bottom+6)+'px';
 focusChoice(popup.querySelector('[aria-selected=true]')||popup.firstElementChild);
}
popup.onkeydown=e=>{
 const keys=['Escape','Tab','ArrowDown','ArrowUp','Home','End'];
 if(!keys.includes(e.key))return;
 e.stopPropagation();if(e.key!=='Tab')e.preventDefault();
 if(keys.indexOf(e.key)<2){dismiss();return}
 const all=[...popup.children],i=all.indexOf(document.activeElement);
 focusChoice(all[e.key==='Home'?0:e.key==='End'?all.length-1:(i+(e.key==='ArrowDown'?1:-1)+all.length)%all.length]);
};
document.addEventListener('pointerdown',e=>{if(owner&&!popup.contains(e.target)&&!owner.contains(e.target))dismiss(false)},true);
window.addEventListener('resize',()=>dismiss());window.addEventListener('blur',()=>dismiss(false));
document.addEventListener('scroll',e=>{if(owner&&e.target!==popup&&e.target.contains(owner))dismiss(false)},true);
function attachSelect(s){
 const b=mk('button','pick');b.id=s.id+'Pick';b.type='button';b.setAttribute('aria-haspopup','listbox');
 s.hidden=true;s.tabIndex=-1;s.after(b);
 if(s.id==='mode'){b.append(glyph('shield'));const warning=mk('span','full-warning');warning.append(glyph('warning'));warning.hidden=true;warning.title='全机访问 · 高权限；在设置撤销 / Full access · revoke in Settings';warning.setAttribute('aria-hidden','true');b.append(warning);}
 b.append(mk('span','pick-label'),glyph('down'));
 b.onclick=()=>choices(b,[...s.options].filter(o=>!o.disabled).map(o=>({
  label:o.text,on:o.selected,help:permissionLabels[o.value]?localize(permissionLabels[o.value][2]):'',
  run:()=>{s.value=o.value;s.dispatchEvent(new Event('change',{bubbles:true}));syncSelects()}
 })),['mode','prefPermission','prefDefaultWorkspace'].includes(s.id));
 s.onchange=syncSelects;
 for(const prop of ['value','disabled']){
  const d=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,prop);
  Object.defineProperty(s,prop,{get:d.get,set(v){d.set.call(this,v);syncSelects()}});
 }
}
function syncSelects(){
 for(const s of document.querySelectorAll('select')){
  const b=$(s.id+'Pick');if(!b)continue;
  const label=s.selectedOptions[0]?.text||'—',span=b.querySelector('.pick-label');
  const warning=b.querySelector('.full-warning');if(warning)warning.hidden=s.value!=='全机访问';
  if(span.textContent!==label)span.textContent=label;
  if(b.disabled!==s.disabled)b.disabled=s.disabled;
  const title=(s.getAttribute('aria-label')||s.closest('label')?.firstElementChild.textContent||'')+' '+label;
  if(b.getAttribute('aria-label')!==title)b.setAttribute('aria-label',title);
 }
}
document.querySelectorAll('select').forEach(attachSelect);
document.addEventListener('keydown',e=>{
 const b=e.target.closest('[aria-haspopup=listbox]');
 if(b&&['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();b.click()}
});
function workspaceMenu(b){
 const rows=state.config.workspaces.map(path=>({label:path,on:path===state.workspace,run:()=>switchWorkspace(path,false)}));
 rows.push({label:tr('选择其他文件夹','Choose another folder'),run:()=>chooseWorkspace(false)});choices(b,rows,true);
}
function modelMenu(){
 if(!state.providers.length){openSettings('providers');startAddProvider();return}
 const rows=[];
 for(const p of state.providers){
  if(!state.credentialStatus[p.id]?.stored&&!/^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(p.base_url))continue;
  for(const model of new Set([p.selected_model,...(p.models||[])].filter(Boolean))){
   rows.push({label:model,help:p.name,on:p.id===state.config.selected_provider&&p.selected_model===model,
    run:async()=>{
     if(state.running||switching)return;
     switching=true;
     try{const res=await window.pywebview.api.select_provider(p.id,model);
      if(res.error)return showToast(res.error,'error');
      state.lastMetrics=null;applyConfig(res.config);renderAttachments();renderRuntimeStatus();
     }finally{switching=false}
    }});
  }
 }
 rows.push({label:tr('管理供应商','Manage providers'),help:currentProvider()?.name,run:()=>openSettings('providers')});
 choices($('modelChip'),rows,true);
}

const ext=mk('dialog');ext.id='extPanel';document.body.append(ext);
// Extension center. Server text is always inserted as text, never HTML.
let serverState,connecting=false;
ext.addEventListener('cancel',e=>{if(connecting)e.preventDefault()});
$('extensions').onclick=()=>manage('list');
async function manage(op,data={},secret=''){
 if(connecting||state.running)return;
 connecting=true;ext.inert=true;
 try{
  const res=await window.pywebview.api.mcp_manage(op,data,secret);
  if(res.error){if(!ext.open){showToast(res.error,'error');return}const n=mk('p','notice',res.error);n.role='alert';ext.prepend(n);ext.scrollTop=0;return}
  if(res.review)return res;
  serverState=res;extensionsPage();if(!ext.open)ext.showModal();
 }finally{connecting=false;ext.inert=false}
}
function action(label,fn,style='secondary',id){
 const b=mk('button',style,label);b.type='button';b.onclick=fn;if(id)b.id=id;return b;
}
function extensionsPage(){
 ext.replaceChildren();
 const head=mk('header');head.append(mk('h2',null,tr('扩展','Extensions')),action(tr('返回','Back'),()=>ext.close(),'secondary','extClose'));
 const nav=mk('nav');nav.append(mk('b',null,'MCP'),action('Skills',()=>localExtensionsPage('skill')),action(tr('RyoLume 插件','RyoLume plugins'),()=>localExtensionsPage('plugin')));
 const bar=mk('div','actions');
 bar.append(action(tr('添加服务器','Add server'),()=>serverForm({}),'primary','addMcp'),action(tr('添加只读示例','Add read-only example'),()=>serverForm(serverState.example),'secondary','exampleMcp'));
 ext.append(head,nav,mk('small',null,tr('默认禁用。测试和调用时短暂连接，结束即断开。启用仅在当前窗口生效。','Disabled by default. Test and tool sessions disconnect automatically. Enablement lasts only for this window.')),bar);
 for(const srv of serverState.servers){
  const panel=mk('section'),title=mk('h3',null,srv.name),buttons=mk('div','actions');
  const status=srv.enabled?tr('已启用','Enabled'):tr('已禁用','Disabled');
  panel.append(mk('span','badge',status),title,mk('small',null,(srv.transport==='http'?'Streamable HTTP':'stdio')+' · '+(srv.url||srv.command)+' · '+srv.timeout+' s'+(srv.auth?' · Bearer':'')));
  if(srv.args)panel.append(mk('small',null,JSON.stringify(srv.args)));
  if(srv.tools){
   panel.append(mk('p',null,'MCP '+srv.protocol+' · '+srv.tools.length+tr(' 个工具 · 已断开',' tools · Disconnected')));
   for(const tool of srv.tools){
    const detail=mk('details');detail.append(mk('summary',null,tool.name),mk('p',null,tool.description),mk('pre',null,JSON.stringify(tool.schema,null,2)));panel.append(detail)
   }
  }
  const id=srv.id;
  buttons.append(action(tr('测试连接','Test connection'),async()=>{
   const review=await manage('review',{id});if(!review)return;
   const warning=srv.command?tr('将以当前用户权限运行此程序，没有系统沙箱。仅信任已核实的程序。','Runs with your OS privileges without a sandbox. Trust only verified programs.'):tr('将连接该 URL 并发送为此服务保存的凭据（如有）。','Connect to this URL with its stored credentials, if any.');
   if(await reviewExtension(tr('授权连接','Authorize connection'),warning+'\n\n'+JSON.stringify(review.review,null,2)+'\n\n'+tr('仅协商协议与发现工具。测试会重置启用状态。','Negotiate and discover tools only. Testing resets enablement.'),tr('授权测试','Allow test'))){
    panel.prepend(mk('p',null,tr('连接中…','Connecting…')));await manage('test',{id,nonce:review.nonce});
    if(panel.isConnected){panel.firstChild.remove();const err=ext.querySelector('.notice');await manage('list');if(err)ext.prepend(err)}
   }
  },'secondary'));
  if(srv.tools?.length)buttons.append(action(srv.enabled?tr('禁用','Disable'):tr('启用','Enable'),async()=>{
   if(srv.enabled||await reviewExtension(tr('启用外部工具','Enable external tools'),srv.name+'\n'+tr('此窗口内所有非只读任务可向所选模型发送工具名称、描述和参数结构。每次调用前单独审批，结果会返回该模型。','All non-read-only tasks in this window share tool names, descriptions and schemas with the selected model. Each call requires approval and its result goes to that model.'),tr('启用','Enable')))manage(srv.enabled?'disable':'enable',{id})
  },'primary'));
  buttons.append(action(tr('编辑','Edit'),()=>serverForm(srv)),action(tr('移除','Remove'),async()=>{
   if(await askConfirm(tr('移除服务器及其凭据','Remove server and credentials'),srv.name,tr('移除','Remove')))manage('remove',{id})
  },'secondary danger'));
  panel.insertBefore(buttons,panel.querySelector("details"));ext.append(panel);
 }
 ext.scrollTop=0;
}
function serverForm(srv){
 ext.replaceChildren(mk('h2',null,tr('MCP 服务器','MCP server')));
 const form=mk('section');ext.append(form);
 function field(title,key,value,type='text'){
  const l=mk('label',null,title),f=mk(type==='textarea'?'textarea':'input');f.id='mc'+key;
  if(type!=='textarea')f.type=type;
  f.autocomplete='off';f.value=value||'';l.append(f);form.append(l);return f;
 }
 const name=field(tr('名称','Name'),'Name',srv.name);
 let transport=srv.transport||'stdio';
 const kind=action('',()=>choices(kind,['stdio','http'].map(t=>({label:t==='http'?'Streamable HTTP':t,on:t===transport,run(){transport=t;refresh()}}))),'pick');
 kind.setAttribute('aria-haspopup','listbox');form.append(kind);
 const cmd=field(tr('可执行文件绝对路径','Absolute executable path'),'Cmd',srv.command);
 const args=field(tr('参数，每行一项，不填凭据','Arguments, one per line. No secrets.'),'Args',srv.args?.join('\n'),'textarea');
 const url=field('URL','Url',srv.url);
 const token=field(tr('Bearer 令牌 · 留空保留同地址凭据','Bearer token · Leave empty to keep for same URL'),'Key','','password');
 const forget=field(tr('清除已存令牌','Clear saved token'),'Clear','','checkbox');
 const timeout=field(tr('超时（秒，1–120）','Timeout (seconds, 1–120)'),'Timeout',srv.timeout||20,'number');
 function refresh(){
  const http=transport==='http';kind.replaceChildren(document.createTextNode(http?'Streamable HTTP':'stdio'),glyph('down'));
  for(const f of [cmd,args])f.parentNode.hidden=http;
  for(const f of [url,token,forget])f.parentNode.hidden=!http;
 }
 refresh();
 const bar=mk('div','actions');bar.append(action(tr('保存并禁用','Save disabled'),()=>{
  const secret=token.value;token.value='';
  manage('save',{id:srv.id,name:name.value,transport,command:cmd.value,args:args.value?args.value.split('\n'):[],url:url.value,clear:forget.checked,timeout:timeout.value},secret)
 },'primary','mcSave'),action(tr('取消','Cancel'),extensionsPage));form.append(bar);name.focus();
}
ext.addEventListener('close',()=>ext.replaceChildren());

Object.assign(I18N_EN,{'添加模型':'Add model','自定义 OpenAI-compatible':'Custom OpenAI-compatible','手动配置':'Manual setup','测试并获取模型':'Test & load models','还没有供应商。点击“添加供应商”开始。':'No providers yet. Add a provider to get started.'});
$('pfModel').addEventListener('click',()=>{
 const items=[...$('pfModelList').options].map(o=>({label:o.value,on:o.value===$('pfModel').value,run:()=>{$('pfModel').value=o.value;scheduleCapabilities()}}));
 if(items.length&&!$('pfManual').checked)choices($('pfModel'),items,true);
});
$('pfModel').setAttribute('aria-haspopup','listbox');
$('pfKind').addEventListener('change',()=>{state.ticket=null});
$('pfBase').addEventListener('input',()=>{state.ticket=null});
$('pfSecret').addEventListener('input',()=>{state.ticket=null});
function renderTemplates(){
 const row=mk('div','buttonRow');row.id='templateRow';
 for(const [kind,t] of Object.entries(state.boot.provider_templates)){
  const btn=action(kind==='custom'?tr('自定义','Custom'):t.name,()=>{
   $('pfKind').value=kind;$('pfKind').dispatchEvent(new Event('change',{bubbles:true}));
   for(const other of row.children)other.className=other===btn?'primary':'secondary';
   $('pfSecret').focus();
  });
  row.append(btn)
 }
 $('providerForm').before(row);
}


// Attachments are scoped to a draft; only explicitly selected bytes reach Python.
const attachmentDrafts=new Map();let attachmentBusy=false,lastAttachmentRender=null,rangeEditor=null;
function activeAttachments(){return attachmentDrafts.get(state.conversation?.id)||[];}
function attachmentRecipient(){
 const p=currentProvider(),files=activeAttachments();
 if(terminal||!p?.selected_model||!files.length)return null;
 return {cid:state.conversation.id,mode:state.mode,workspace:state.workspace,ids:files.map(a=>a.id),
  provider:p.id,base:p.base_url.replace(/\/+$/,''),model:p.selected_model};
}
function chooseAttachmentRange(item,trigger){
 const cid=state.conversation.id,strip=$('attachmentRange'),unit=item.unit==='page'?tr('页','Pages'):tr('行','Lines');
 const previousFocus=document.activeElement,editor={cid,id:item.id,scope:JSON.stringify(attachmentRecipient())};rangeEditor=editor;
 function closeRange(){if(rangeEditor===editor)rangeEditor=null;strip.hidden=true;}
 strip.replaceChildren();strip.hidden=false;
 strip.setAttribute('aria-label',item.name+' · '+unit);
 function number(label,value){
   const n=mk('input');n.setAttribute('aria-label',label);n.inputMode='numeric';n.type='number';
   n.min=1;n.max=item.count;n.step=1;n.value=value;return n;
 }
 const start=number(tr('起始','Start')+unit,item.start),end=number(tr('结束','End')+unit,item.end);
 const apply=mk('button','primary',tr('应用','Apply')),cancel=mk('button','secondary',tr('取消','Cancel'));
 apply.type=cancel.type='button';
 cancel.onclick=()=>{closeRange();const button=trigger.isConnected?trigger:[...document.querySelectorAll('.attachment-range')].find(x=>x.dataset.attachment===item.id);(button||$('attach')).focus({preventScroll:true})};
 apply.onclick=async()=>{
   if(attachmentBusy||state.conversation?.id!==cid)return;
   if(!start.checkValidity()||!end.checkValidity()||+start.value<1||+start.value>+end.value){
     showToast(tr('请检查范围','Check the range'),'error');return;
   }
   attachmentBusy=true;apply.disabled=true;cancel.disabled=true;
   try{
     const res=await window.pywebview.api.select_attachment_range(cid,item.id,+start.value,+end.value);
     if(res.error){showToast(res.error,'error');return}
     const items=attachmentDrafts.get(cid)||[],i=items.findIndex(x=>x.id===item.id);
     if(i>=0)items[i]={...res.attachment,chars:res.chars};
     closeRange();
   }finally{attachmentBusy=false;apply.disabled=false;cancel.disabled=false;if(strip.hidden){renderAttachments();$('input').focus()}}
 };
 strip.onkeydown=e=>{if(e.key==='Escape'||e.key==='Enter'){e.preventDefault();e.stopPropagation();(e.key==='Escape'?cancel:apply).click()}};
 strip.append(mk('span',null,unit+' · 1–'+item.count),start,mk('span',null,'–'),end,apply,cancel);
 function focusRange(){
   if(rangeEditor!==editor||strip.hidden||!start.isConnected)return;
   if(strip.contains(document.activeElement))return;
   if([previousFocus,trigger,document.body].includes(document.activeElement)){
     start.focus({preventScroll:true});
   }
 }
 // Native WebView can apply focus after layout. Do not steal focus from a
 // deliberately selected different control or from a closed/replaced editor.
 focusRange();requestAnimationFrame(focusRange);setTimeout(focusRange,80);
}
let composerHitRefreshQueued=false;
function queueComposerHitRefresh(){
 if(composerHitRefreshQueued)return;
 composerHitRefreshQueued=true;
 requestAnimationFrame(async()=>{
   const wrap=$('composerWrap');
   await Promise.allSettled(wrap.getAnimations().map(a=>a.finished));
   requestAnimationFrame(()=>{
     composerHitRefreshQueued=false;
     if(state.running||state.settingsOpen||document.querySelector(':modal,:popover-open'))return;
     const target=wrap.querySelector('.attachment-range:not(:disabled)')||$('input');
     const r=target.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;
     if(!r.width||!r.height)return;
     const hit=document.elementFromPoint(x,y);
     // WebView2 can retain a stale hit-test layer after the interactive
     // composer moves/reflows. Only rebuild its size containment when the
     // painted control's center resolves to an ancestor instead of a child.
     if(!hit||hit===wrap||!hit.contains(wrap))return;
     const previous=wrap.style.containerType;
     wrap.style.containerType='normal';
     void wrap.offsetWidth;
     requestAnimationFrame(()=>{wrap.style.containerType=previous;});
   });
 });
}
function renderAttachments(){
 const list=$('attachmentList'),button=$('attach');if(!list||!button)return;
 const items=activeAttachments(),to=attachmentRecipient(),notice=$('attachmentDestination');
 // Polling may call render repeatedly: preserve the range editor and focus
 // while this exact draft, recipient, state and attachment data are unchanged.
 const signature=JSON.stringify([state.conversation?.id,state.ready,state.workspace,state.mode,state.running,terminal,attachmentBusy,to,items]);
 const same=signature===lastAttachmentRender;lastAttachmentRender=signature;
 if(!same){
   const keepRange=rangeEditor&&rangeEditor.cid===state.conversation?.id&&rangeEditor.scope===JSON.stringify(to)&&items.some(a=>a.id===rangeEditor.id)&&!state.running&&!terminal;
   list.replaceChildren();if(!keepRange){rangeEditor=null;$('attachmentRange').hidden=true;}
 }
 notice.hidden=!to&&!attachmentBusy;
 notice.textContent=to?tr('发送或按 Enter 将本批附件文本发至 ','Send or Enter shares this batch of extracted text with ')+to.base+' · '+to.model:'';
 if(attachmentBusy)notice.textContent=tr('正在读取文档','Reading document');
 notice.dataset.scope=JSON.stringify(to);
 list.hidden=!items.length||terminal;
 button.disabled=!state.ready||!state.workspace||state.running||terminal||attachmentBusy||items.length>=5;
 button.title=tr('添加附件（文本、PDF、DOCX）','Add attachments (text, PDF, DOCX)');
 button.setAttribute('aria-label',button.title);
 if(same)return;
 for(const a of items){
   const chip=mk('div','attachment-chip');const name=mk('span','attachment-name',a.name);
   name.title=a.name+' · '+a.chars+' chars'+(a.truncated?' · excerpt':'');
   chip.append(name);
   if(a.count>1){
     const label=a.start===1&&a.end===a.count?tr('全文','All'):a.start+'–'+a.end;
     const part=mk('button','attachment-range',label+(a.unit==='page'?tr(' 页',' pp.'):tr(' 行',' lines')));
     if(label===tr('全文','All'))part.textContent=label+' · '+a.count+(a.unit==='page'?tr(' 页',' pp.'):tr(' 行',' lines'));
     part.type='button';part.dataset.attachment=a.id;part.disabled=state.running||attachmentBusy;
     part.title=tr('选择发送范围','Choose what to share')+' · '+a.chars+' '+tr('字符','characters');
     part.setAttribute('aria-label',a.name+' · '+part.title);
     part.onclick=()=>chooseAttachmentRange(a,part);chip.append(part);
   }
   if(a.truncated)chip.append(mk('span','attachment-excerpt',tr('节选','Excerpt')));
   const b=mk('button','attachment-remove','×');b.type='button';b.disabled=state.running;
   b.setAttribute('aria-label',tr('移除附件','Remove attachment')+' '+a.name);
   b.onclick=async()=>{const cid=state.conversation?.id;if(!cid)return;await window.pywebview.api.remove_attachment(cid,a.id);
     attachmentDrafts.set(cid,(attachmentDrafts.get(cid)||[]).filter(x=>x.id!==a.id));renderAttachments();};
   chip.append(b);list.append(chip);
 }
 queueComposerHitRefresh();
}
function clearAttachments(cid){attachmentDrafts.delete(cid);renderAttachments();}
async function addAttachmentFiles(files){
 if(attachmentBusy||state.running||terminal||!state.ready||!state.workspace)return;
 if(!state.conversation)state.conversation=newDraft(state.workspace);
 const cid=state.conversation.id;attachmentBusy=true;renderAttachments();
 try{
   for(const f of files){
     const items=attachmentDrafts.get(cid)||[];
     if(items.length>=5){showToast(tr('每条消息最多 5 个附件','At most 5 attachments'),'error');break;}
     if(f.size>5*1024*1024){showToast(f.name+' · 5 MiB limit','error');continue;}
     try{
       const bytes=new Uint8Array(await f.arrayBuffer());let raw='';
       for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384));
       const res=await window.pywebview.api.add_attachment(cid,f.name,btoa(raw));
       if(res.error){showToast(res.error,'error',6000);continue;}
       const entry={...res.attachment,chars:res.chars};items.push(entry);attachmentDrafts.set(cid,items);
     }catch(err){showToast(tr('无法读取附件：','Unable to read attachment: ')+err,'error');}
   }
 }finally{attachmentBusy=false;renderAttachments();}
}
function bindAttachments(){
 $('attach').onclick=()=>$('attachmentPicker').click();
 $('attachmentPicker').onchange=e=>{const files=Array.from(e.target.files||[]);e.target.value='';addAttachmentFiles(files);};
 const composer=$('composer');
 composer.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});
 composer.addEventListener('drop',e=>{if(e.dataTransfer?.files?.length){e.preventDefault();addAttachmentFiles(Array.from(e.dataTransfer.files));}});
 $('input').addEventListener('paste',e=>{if(e.clipboardData?.files?.length){e.preventDefault();addAttachmentFiles(Array.from(e.clipboardData.files));}});
 document.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});
 document.addEventListener('drop',e=>{if(e.dataTransfer?.files?.length)e.preventDefault();});
 renderAttachments();
}
