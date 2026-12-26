Object.assign(I18N_EN,{'打开所在文件夹 ↗':'Open containing folder ↗','文件已保存':'File saved','主题色':'Accent color','鸢尾紫':'Iris purple','克莱因蓝':'Klein blue','雾青':'Mist teal','樱雾粉':'Sakura pink','琥珀橙':'Amber orange','全局同步字标、启动墨迹、标签、按钮和推理动效。':'Applies to wordmark, startup ink, badges, buttons and reasoning effects.','自定义主题色':'Custom accent color','自定义颜色':'Custom color','主题颜色十六进制色值':'Hex accent color','请输入六位十六进制颜色':'Enter a six-digit hex color'});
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
Object.assign(I18N_EN,{'智能体工作室（实验）':'Agent Studio (Experimental)','扩展':'Extensions','返回对话':'Back to chat','添加供应商':'Add provider','停止':'Stop','用量来源':'Usage source','只读模式不允许执行命令':'Commands are disabled in read-only mode','也可在对话输入框旁逐任务选择。只读模式不会写入或执行命令。':'Change this per task below the input. Read-only blocks writes and commands.','工作区':'Workspace','本地终端':'Local terminal','切换模型':'Switch model','在本地执行 PowerShell 命令':'Run a local PowerShell command','模型与供应商设置':'Model and provider settings'});
function approvalDisplay(s){
 for(const [k,[zh,en,d,e]] of Object.entries(permissionLabels)){
  if(s.startsWith('执行权限：'+k))return tr('执行权限：'+zh+'\n'+d,'Permission: '+en+'\n'+e)+'\n'+s.split('\n').slice(2).join('\n').replace('工作区：',tr('工作区：','Workspace: ')).replace('授权仅当前窗口会话内有效，可随时在“Agent 与权限”中查看和撤销。',tr('授权仅当前窗口会话内有效，可随时在“Agent 与权限”中查看和撤销。','This window only. Revoke in Agent & permissions.'));
 }
 return s;
}
const icons={
 document:'M4 1.5h7l5 5v12H4z M11 1.5v5h5 M7 10h6 M7 13h6',
 warning:'M10 2L19 17H1ZM10 7V11M10 14V14.1',
 min:'M2.5 10h15',max:'M3 3h14v14H3Z',restore:'M3 6H14V17H3ZM6 3H17V14',close:'M3.5 3.5l13 13M16.5 3.5l-13 13',
 side:'M2 4Q2 2.5 4 2.5H16Q18 2.5 18 4V16Q18 17.5 16 17.5H4Q2 17.5 2 16ZM7 3V17',
 sun:'M14 10A4 4 0 1 1 6 10A4 4 0 1 1 14 10M10 1V3M10 17V19M1 10H3M17 10H19M4 4L5 5M15 15L16 16M4 16L5 15M15 5L16 4',
 moon:'M17.6 12A8 8 0 0 1 8 2.4A8 8 0 1 0 17.6 12Z',
 gear:'M8 2H12L12.6 4.1L14 5L16.3 4.6L18.2 8L16.6 9.5V11L18.1 12.3L16.2 15.7L14 15.2L12.5 16L12 18H8L7.5 16L6 15.2L3.8 15.7L1.9 12.3L3.4 11V9.5L1.8 8L3.7 4.6L6 5L7.4 4.1ZM13 10A3 3 0 1 1 7 10A3 3 0 1 1 13 10',
 terminal:'M2 3H18V17H2ZM5 7L8 10L5 13M11 13H15',up:'M10 17V3M4 9L10 3L16 9',down:'M5 8L10 13L15 8',right:'M7 4L13 10L7 16',star:'M10 2L12.4 7.1L18 7.9L14 11.8L14.9 17.5L10 14.8L5.1 17.5L6 11.8L2 7.9L7.6 7.1Z',
 folder:'M2 16V4H8L10 6H18V16Z',shield:'M10 2L17 5Q17 15 10 18Q3 15 3 5Z',check:'M3 10L8 15L17 5',
 box:'M10 2L18 6V14L10 18L2 14V6ZM2 6L10 10L18 6M10 10V18',
 plus:'M3 10H17M10 3V17',back:'M3 10H17M9 4L3 10L9 16',search:'M14 8A6 6 0 1 1 2 8A6 6 0 1 1 14 8M13 13L18 18',
 ext:'M2 3H8V9H2ZM12 3H18V9H12ZM2 13H8V19H2ZM12 16H18M15 13V19',
 info:'M18 10A8 8 0 1 1 2 10A8 8 0 1 1 18 10M10 9V14M10 6V6.3',
 pulse:'M1 10H6L9 3L12 17L15 10H19',stop:'M5 5H15V15H5Z',cache:'M3 4H17V9H3ZM3 12H17V17H3Z',
 cut:'M3 4L17 17M3 16L17 3M6 5A3 3 0 1 1 0 5A3 3 0 0 1 6 5M6 16A3 3 0 1 1 0 16A3 3 0 0 1 6 16',copy:'M7 7H17V17H7ZM3 13V3H13',paste:'M6 5H4V18H16V5H14M7 2H13V7H7ZM7 10H13M7 13H13',select:'M2 6V2H6M14 2H18V6M18 14V18H14M6 18H2V14M6 8H14M6 12H14',
 speed:'M2 15A8 8 0 1 1 18 15M10 12L14 8',cost:'M18 10A8 8 0 1 1 2 10A8 8 0 1 1 18 10M7 8H13M7 12H13'
};
function glyph(name){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 20 20');svg.setAttribute('class','glyph');svg.setAttribute('aria-hidden','true');p.setAttribute('d',icons[name]);svg.append(p);return svg;
}
function iconOnly(id,key){$(id).replaceChildren(glyph(key))}
for(const [id,key] of Object.entries({winMin:'min',winMax:'max',winClose:'close',sidebarToggle:'side',themeQuick:'moon',announcementQuick:'document',send:'up'}))iconOnly(id,key);
new MutationObserver(()=>iconOnly('winMax',document.body.classList.contains('maximized')?'restore':'max')).observe(document.body,{attributes:true,attributeFilter:['class']});
for(const [id,key,label] of [['settingsBtn','gear','设置'],['extensions','ext','扩展'],['addProvider','plus','添加供应商'],['stop','stop','停止'],['settingsBack','back','返回对话'],['newChat','plus','新建对话']])$(id).replaceChildren(glyph(key),mk('span',null,label));
document.querySelectorAll('.tab-mark').forEach((el,i)=>el.replaceChildren(glyph(['gear','box','shield','folder','sun','info'][i])));
document.querySelector('.search-icon').replaceChildren(glyph('search'));
document.querySelectorAll('.rs-item').forEach((el,i)=>{if(![0,2,4].includes(i))el.prepend(glyph(['pulse','box','cache','speed','side','cost'][i]))});
for(const id of ['workspaceBtn','workspaceSidebarBtn','modelChip']){
 const b=$(id);b.firstElementChild.replaceWith(glyph(id==='modelChip'?'box':'folder'));
 if(id!=='modelChip')b.lastElementChild.remove();
 const arrow=glyph('down');arrow.classList.add('dropdown-chevron');b.append(arrow);b.setAttribute('aria-haspopup','listbox');
}
let terminal=false,switching=false,agentDraft='',commandDraft='';
$('manual').setAttribute('aria-label','本地终端');$('manual').setAttribute('aria-pressed','false');
function toggleTerminal(){
 if(state.running)return;
 const input=$('input');
 if(terminal){commandDraft=input.value;input.value=agentDraft}else{agentDraft=input.value;input.value=commandDraft}
 terminal=!terminal;document.body.classList.toggle('terminal',terminal);
 $('manual').setAttribute('aria-pressed',String(terminal));$('manual').textContent=terminal?tr('返回对话','Return to chat'):tr('本地终端','Local terminal');$('termLabel').hidden=!terminal;
 $('termLabel').textContent=tr('本地 PowerShell · 不调用模型','Local PowerShell · No model');
 input.placeholder=terminal?'PowerShell >':tr('告诉 LumeGlide 你想完成什么…','What would you like LumeGlide to do?');
 $('send').setAttribute('aria-label',terminal?'在本地执行 PowerShell 命令':'发送任务');
 $('modelChip').disabled=terminal;renderAttachments();autoGrow();if(typeof renderPersistent==='function')renderPersistent();input.focus();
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
 let group=null,groupLabel=null;
 for(const item of items){
  if(item.group){if(item.group!==groupLabel){group=mk('div','choice-group');group.setAttribute('role','group');group.setAttribute('aria-label',item.group);group.dataset.title=item.group;popup.append(group);groupLabel=item.group;}}else{group=null;groupLabel=null;}
  const btn=mk('button'),text=mk('span',null,item.label);
  btn.type='button';btn.tabIndex=-1;btn.setAttribute('role','option');btn.setAttribute('aria-selected',String(!!item.on));
  if(item.help)text.append(mk('small',null,item.help));
  btn.append(text);if(item.on)btn.append(glyph('check'));
  btn.onclick=()=>{dismiss();item.run()};
  if(item.favoriteAction){
   const row=mk('div','choice-model-row');row.setAttribute('role','presentation');
   const star=mk('button','choice-star');star.type='button';star.tabIndex=-1;star.append(glyph('star'));
   star.setAttribute('aria-label',item.favorite?tr('取消收藏 '+item.label,'Unfavorite '+item.label):tr('收藏 '+item.label,'Favorite '+item.label));star.title=star.getAttribute('aria-label');star.setAttribute('aria-pressed',String(item.favorite));
   star.onclick=async e=>{e.stopPropagation();await item.favoriteAction()};btn._favoriteAction=item.favoriteAction;
   row.append(btn,star);(group||popup).append(row);
  }else (group||popup).append(btn);
 }
 const r=b.getBoundingClientRect(),above=r.top>innerHeight-r.bottom;popup.dataset.opens=above?'up':'down';
 Object.assign(popup.style,{width:Math.min(innerWidth-24,Math.max(r.width,wide?362:218))+'px',maxHeight:Math.min(410,(above?r.top:innerHeight-r.bottom)-16)+'px'});
 popup.showPopover();
 popup.style.left=Math.max(10,Math.min(innerWidth-popup.offsetWidth-10,r.left))+'px';popup.style.top=(above?r.top-popup.offsetHeight-6:r.bottom+6)+'px';
 focusChoice(popup.querySelector('[aria-selected=true]')||popup.querySelector('button'));
}
popup.onkeydown=e=>{
 if(e.key.toLowerCase()==='f'&&document.activeElement?._favoriteAction){e.preventDefault();document.activeElement._favoriteAction();return;}
 const keys=['Escape','Tab','ArrowDown','ArrowUp','Home','End'];
 if(!keys.includes(e.key))return;
 e.stopPropagation();if(e.key!=='Tab')e.preventDefault();
 if(keys.indexOf(e.key)<2){dismiss();return}
 const all=[...popup.querySelectorAll('button[role=option]')],i=all.indexOf(document.activeElement);
 focusChoice(all[e.key==='Home'?0:e.key==='End'?all.length-1:(i+(e.key==='ArrowDown'?1:-1)+all.length)%all.length]);
};
document.addEventListener('pointerdown',e=>{if(owner&&!popup.contains(e.target)&&!owner.contains(e.target))dismiss(false)},true);
window.addEventListener('resize',()=>dismiss());window.addEventListener('blur',()=>dismiss(false));
document.addEventListener('scroll',e=>{if(owner&&e.target!==popup&&e.target.contains(owner))dismiss(false)},true);
// The WebView runs trusted local UI; only a clicked text-menu action accesses
// the clipboard, and only the composer or already-visible response text.
const textMenu=$('textContextMenu');
function hideTextMenu(){if(textMenu.matches(':popover-open'))textMenu.hidePopover()}
function showTextMenu(e){
 const target=e.target instanceof Element?e.target:e.target?.parentElement;
 const input=target?.closest('#input');
 const content=target?.closest('.bubble,.log-entry,.result-table,.result-raw pre');
 if(!input&&!content)return;
 e.preventDefault();hideTextMenu();dismiss(false);
 const selected=window.getSelection()?.toString()||'';
 const start=input?input.selectionStart:0,end=input?input.selectionEnd:0,original=input?.value;
 const text=input?input.value.slice(start,end):(selected||content.innerText||content.textContent||'');
 const edit=!!(input&&!input.readOnly&&!input.disabled);
 const entries=[];
 const add=(id,label,enabled,run)=>entries.push({id,label,enabled,run});
 const write=async(value)=>{const r=await window.pywebview.api.clipboard_write_text(value);if(!r.ok)throw Error(r.error);};
 const replace=(value)=>{if(!input||input.disabled||input.readOnly||input.value!==original)throw Error('Input changed');
  input.focus();input.setRangeText(value,start,end,'end');input.dispatchEvent(new Event('input',{bubbles:true}));};
 if(input)add('textCut',tr('剪切','Cut'),edit&&!!text,async()=>{await write(text);replace('')});
 add('textCopy',tr('复制','Copy'),!!text,async()=>{await write(text);});
 if(input)add('textPaste',tr('粘贴','Paste'),edit,async()=>{const r=await window.pywebview.api.clipboard_read_text();if(!r.ok)throw Error(r.error);if(r.text)replace(r.text);});
 add('textSelectAll',tr('全选','Select all'),!!(input?input.value:content.textContent),async()=>{
  if(input){input.focus();input.select()}else{const range=document.createRange();range.selectNodeContents(content);const s=window.getSelection();s.removeAllRanges();s.addRange(range)}
 });
 textMenu.replaceChildren(mk('div','text-menu-heading',tr('文本操作','Text actions')));
 const meta={textCut:['cut','Ctrl+X'],textCopy:['copy','Ctrl+C'],textPaste:['paste','Ctrl+V'],textSelectAll:['select','Ctrl+A']};
 for(const entry of entries){const b=mk('button',null);b.id=entry.id;b.type='button';b.setAttribute('role','menuitem');b.setAttribute('aria-label',entry.label);b.disabled=!entry.enabled;
   b.append(glyph(meta[entry.id][0]),mk('span','menu-label',entry.label),mk('kbd',null,meta[entry.id][1]));
   b.onclick=async()=>{hideTextMenu();try{await entry.run()}catch{showToast(tr('剪贴板操作失败或内容已改变','Clipboard operation failed or content changed'),'error')}};textMenu.append(b)}
 textMenu.showPopover();
 const rect=target.getBoundingClientRect(),x=e.clientX||rect.left+12,y=e.clientY||rect.top+12;
 textMenu.style.left=Math.max(8,Math.min(innerWidth-textMenu.offsetWidth-8,x))+'px';
 textMenu.style.top=Math.max(8,Math.min(innerHeight-textMenu.offsetHeight-8,y))+'px';
 textMenu.querySelector('button:not(:disabled)')?.focus({preventScroll:true});
}
document.addEventListener('contextmenu',showTextMenu);
document.addEventListener('keydown',e=>{if(e.key==='ContextMenu'||(e.shiftKey&&e.key==='F10')){const t=e.target;if(t?.closest?.('#input,.bubble,.log-entry,.result-table,.result-raw pre'))showTextMenu(e)}});
textMenu.addEventListener('keydown',e=>{
 if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;
 const buttons=Array.from(textMenu.querySelectorAll('button:not(:disabled)'));if(!buttons.length)return;
 e.preventDefault();const i=buttons.indexOf(document.activeElement),n=e.key==='Home'?0:e.key==='End'?buttons.length-1:(i+(e.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length;buttons[n].focus();
});
Object.assign(I18N_EN,{'文本操作':'Text actions','剪切':'Cut','复制':'Copy','粘贴':'Paste','全选':'Select all'});
function attachSelect(s){
 const b=mk('button','pick');b.id=s.id+'Pick';b.type='button';b.setAttribute('aria-haspopup','listbox');
 s.hidden=true;s.tabIndex=-1;s.after(b);
 if(s.id==='mode'){b.append(glyph('shield'));const warning=mk('span','full-warning');warning.append(glyph('warning'));warning.hidden=true;warning.title='全机访问 · 高权限；在设置撤销 / Full access · revoke in Settings';warning.setAttribute('aria-hidden','true');b.append(warning);}
 const arrow=glyph('down');arrow.classList.add('dropdown-chevron');b.append(mk('span','pick-label'),arrow);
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
 if(window.__effortInlineReady)renderEffortSlider();
}
document.querySelectorAll('select').forEach(attachSelect);
document.addEventListener('keydown',e=>{
 const b=e.target.closest('[aria-haspopup=listbox]');
 if(b&&['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();b.click()}
});
function workspaceMenu(b){
 const rows=state.config.workspaces.map(path=>({label:state.boot?.personal_workspace&&path.toLowerCase()===state.boot.personal_workspace.toLowerCase()?tr("个人空间","Personal space"):path,on:path===state.workspace,run:()=>switchWorkspace(path,false)}));
 rows.push({label:tr('选择其他文件夹','Choose another folder'),run:()=>chooseWorkspace(false)});choices(b,rows,true);
}
let favoriteBusy=false;
async function toggleFavoriteModel(id,model){
 if(favoriteBusy||state.running)return;
 favoriteBusy=true;
 try{
  const list=(state.config.favorite_models||[]).filter(pair=>!(pair[0]===id&&pair[1]===model));
  if(list.length===(state.config.favorite_models||[]).length)list.push([id,model]);
  const saved=await savePrefs({favorite_models:list},true);
  if(saved&&owner===$('modelChip')){dismiss(false);modelMenu()}
 }finally{favoriteBusy=false}
}
function modelMenu(){
 if(!state.providers.length){openSettings('providers');startAddProvider();return}
 const sections=new Map();
 for(const p of state.providers){
  if(!state.credentialStatus[p.id]?.stored&&!/^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(p.base_url))continue;
  const group=p.kind==='chatgpt_plan'?tr('ChatGPT 订阅','ChatGPT subscription'):p.name;
  if(!sections.has(group))sections.set(group,[]);
  const rows=sections.get(group);
  for(const model of new Set([p.selected_model,...(p.models||[])].filter(Boolean))){
   rows.push({group,label:p.model_metadata?.[model]?.display_name||model,help:p.kind==='chatgpt_plan'?p.name:undefined,providerName:p.name,favorite:(state.config.favorite_models||[]).some(pair=>pair[0]===p.id&&pair[1]===model),favoriteAction:()=>toggleFavoriteModel(p.id,model),on:p.id===state.config.selected_provider&&p.selected_model===model,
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
 const models=[...sections.values()].flat();
 const favorites=models.filter(item=>item.favorite).map(item=>({...item,group:tr("★ 收藏模型","★ Favorites"),help:item.providerName}));
 const rows=[...favorites,...models];
 if(codexScope())rows.push({label:tr('Codex 设置','Codex settings'),help:codexDefaultEnabled()?tr('Agent 模式','Agent mode'):tr('当前仅对话，不执行工具','Chat only; tools unavailable'),run:()=>openCodex()});
 rows.push({label:tr('管理供应商','Manage providers'),help:currentProvider()?.name,run:()=>openSettings('providers')});
 choices($('modelChip'),rows,true);
}

let planBusy=false;
Object.assign(I18N_EN,{
 'ChatGPT 订阅（实验）':'ChatGPT plan (experimental)',
 '订阅额度由 ChatGPT 管理。此预览仅支持文字及文本附件分析，不支持本地工具和 Codex 执行引擎。':'Usage is managed by ChatGPT. This preview supports text and text attachments, not local tools or the Codex execution engine.',
 '取消登录':'Cancel sign-in','管理用量':'Manage usage','使用 ChatGPT 订阅 · 文本预览':'Using ChatGPT plan · text preview'
});
async function renderPlanAccounts(){
 if(planBusy||!$('planAccountRows'))return;
 try{
  const r=await window.pywebview.api.plan_registrations();
  const box=clear($('planAccountRows'));
  if(r.error){$('planMessage').textContent=r.error;return;}
  for(const item of r.accounts||[]){
   const card=mk('div','provider-card');
   card.append(mk('strong',null,item.label),mk('div','pc-line',item.connected?tr('已连接','Connected'):tr('未登录','Signed out')));
   const actions=mk('div','provider-actions');
   for(const [label,op] of item.connected?[[tr('刷新模型','Refresh models'),'plan_refresh_models'],[tr('退出登录','Sign out'),'plan_logout']]:[[tr('重新登录','Sign in again'),'plan_login']]){
    const b=mk('button','mini-btn',label);b.type='button';b.onclick=()=>planOperation(op,item.id);actions.append(b);
   }
   card.append(actions);box.append(card);
  }
 }catch(err){$('planMessage').textContent=tr('订阅账户不可用','Subscription accounts unavailable');}
}
async function planOperation(op,id){
 if(planBusy||state.running)return;
 planBusy=true;$('planLogin').disabled=true;$('planCancel').hidden=op!=='plan_login';
 $('planAccountRows').inert=true;
 $('planMessage').textContent=op==='plan_login'?tr('请在官方浏览器页面完成授权；不要分享验证码。','Complete authorization in the official browser page. Do not share your codes.'):tr('正在处理','Working');
 try{
  const r=await window.pywebview.api[op](id||null);
  if(r.error){$('planMessage').textContent=r.error;return;}
  if(r.config){state.credentialStatus=r.credential_status||state.credentialStatus;applyConfig(r.config);}
  $('planMessage').textContent=r.warning||tr('操作完成','Done');
  if(r.first_plan){
   const dialog=mk('dialog'),section=mk('div','card');section.append(mk('h3',null,tr('你正在使用 ChatGPT 订阅','You’re using your ChatGPT plan')),mk('p',null,tr('符合条件的请求计入你的订阅用量。可在 ChatGPT 设置管理用量。','Eligible requests count toward your ChatGPT plan. Manage usage in ChatGPT Settings.')));
   const b=mk('button','primary',tr('知道了','Got it'));b.type='button';b.onclick=()=>{dialog.close();dialog.remove()};section.append(b);dialog.append(section);document.body.append(dialog);dialog.showModal();
  }
 }catch(err){$('planMessage').textContent=tr('订阅操作未完成','Subscription operation did not complete');}
 finally{planBusy=false;$('planLogin').disabled=false;$('planCancel').hidden=true;$('planAccountRows').inert=false;renderProviderList()}
}
$('planLogin').onclick=()=>planOperation('plan_login');
$('planCancel').onclick=()=>window.pywebview.api.plan_cancel_login();
for(const id of ['planSettingsUsage','planComposerUsage'])$(id).onclick=()=>window.pywebview.api.open_plan_usage();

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
 const nav=mk('nav');nav.append(mk('b',null,'MCP'),action('Skills',()=>localExtensionsPage('skill')),action(tr('LumeGlide 插件','LumeGlide plugins'),()=>localExtensionsPage('plugin')));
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
// A queued close event can arrive after a rapid reopen. Clear only a closed dialog.
ext.addEventListener('close',()=>{if(!ext.open)ext.replaceChildren()});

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
Object.assign(I18N_EN,{'取消读取':'Cancel reading','取消下载':'Cancel download'});
Object.assign(I18N_EN,{'文字任务以 /team 开头可启用协作：规划者与审核者只读，执行者沿用当前权限，所有请求共享预算。':'Prefix a text task with /team for collaboration. Planner and reviewer have no tools; the executor keeps current permissions. All roles share the task budget.'});
const attachmentDrafts=new Map();let attachmentBusy=false,attachmentJob=null,lastAttachmentRender=null,rangeEditor=null;
function activeAttachments(){return attachmentDrafts.get(state.conversation?.id)||[];}
function attachmentRecipient(){
 const p=currentProvider(),files=activeAttachments();
 if(terminal||!p?.selected_model||!files.length)return null;
 return {cid:state.conversation.id,mode:state.mode,workspace:state.workspace,ids:files.map(a=>a.id),
  provider:p.id,base:p.base_url.replace(/\/+$/,''),model:p.selected_model};
}
function chooseAttachmentRange(item,trigger){
 const cid=state.conversation.id,strip=$('attachmentRange'),unit=item.unit==='page'?tr('页','Pages'):item.unit==='row'?tr('记录','Records'):tr('行','Lines');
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
 const signature=JSON.stringify([state.conversation?.id,state.ready,state.workspace,state.mode,state.running,terminal,attachmentBusy,mediaBusy,mediaJob?.frames,mediaJob?.controller.signal.aborted,to,items,attachmentJob?.name,attachmentJob?.cancelled,state.language]);
 const same=signature===lastAttachmentRender;lastAttachmentRender=signature;
 if(!same){
   const keepRange=rangeEditor&&rangeEditor.cid===state.conversation?.id&&rangeEditor.scope===JSON.stringify(to)&&items.some(a=>a.id===rangeEditor.id)&&!state.running&&!terminal;
   list.replaceChildren();if(!keepRange){rangeEditor=null;$('attachmentRange').hidden=true;}
 }
 notice.hidden=!to&&!attachmentBusy&&!mediaBusy;
 const hasImage=items.some(a=>a.unit==='image');
 const label=hasImage?tr('发送所选图片和资料至 ','Send selected images and materials to '):tr('发送所选内容至 ','Send selection to ');
 const cancelling=attachmentJob?.cancelled||mediaJob?.controller.signal.aborted;
 const status=cancelling?tr('正在取消…','Cancelling…'):mediaBusy&&!attachmentBusy?
   tr('本地采样视频','Sampling locally')+' · '+mediaJob.frames+'/3':attachmentBusy?tr('正在读取文档','Reading document')+(attachmentJob?.name?' · '+attachmentJob.name:''):to?label+to.base+' · '+to.model:'';
 if(notice.textContent!==status)notice.textContent=status;
 const cancel=$('cancelReading');cancel.hidden=!attachmentJob&&!mediaBusy;cancel.disabled=!!cancelling;
 cancel.textContent=tr('取消读取','Cancel reading');
 notice.dataset.scope=JSON.stringify(to);
 list.hidden=!items.length||terminal;
 button.disabled=!state.ready||!state.workspace||state.running||terminal||attachmentBusy||mediaBusy||items.length>=5;
 button.title=tr('添加或拖入文本、PDF、Word、Excel 和图片','Attach or drop text, PDF, Word, Excel or images');
 button.setAttribute('aria-label',button.title);
 if(same)return;
 for(const a of items){
   const chip=mk('div','attachment-chip');const name=mk('span','attachment-name',a.name);
   name.title=a.name+' · '+a.chars+' chars'+(a.truncated?' · excerpt':'');
   const kind=a.videoFrame?tr('视频帧','Frame'):({document:tr('文档','Doc'),sheet:tr('表格','Sheet'),
     code:tr('代码','Code'),text:tr('文本','Text'),image:tr('图片','Image')})[a.category];
   if(kind)chip.append(mk('span','attachment-kind',kind));
   chip.append(name);
   if(a.unit==='image'){
     name.title=a.name+' · '+a.width+' × '+a.height;
     chip.append(mk('span','attachment-excerpt',a.width+' × '+a.height));
   }
   if(a.unit==='row')name.title+=tr(' · 仅可见行列，公式未执行',' · Visible cells only. Formulas are not run.');
   if(a.count>1){
     const label=a.start===1&&a.end===a.count?tr('全文','All'):a.start+'–'+a.end;
     const part=mk('button','attachment-range',label+(a.unit==='page'?tr(' 页',' pp.'):a.unit==='row'?tr(' 条',' records'):tr(' 行',' lines')));
     if(label===tr('全文','All'))part.textContent=label+' · '+a.count+(a.unit==='page'?tr(' 页',' pp.'):a.unit==='row'?tr(' 条',' records'):tr(' 行',' lines'));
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
async function cancelReading(){
 if(mediaJob)cancelMedia();
 const job=attachmentJob;if(!job||job.cancelled)return;
 job.cancelled=true;renderAttachments();
 if(job.reader?.readyState===FileReader.LOADING)job.reader.abort();
 if(job.requestId)try{await window.pywebview.api.cancel_attachment(job.cid,job.requestId);}catch{}
}
function readAttachment(file,job){
 return new Promise((resolve,reject)=>{
   const reader=new FileReader();job.reader=reader;
   reader.onload=()=>resolve(reader.result.slice(reader.result.indexOf(',')+1));
   reader.onerror=()=>reject(reader.error);
   reader.onabort=()=>resolve(null);
   reader.readAsDataURL(file);
 });
}
async function addAttachmentFiles(files,batch=null){
 if(attachmentBusy||state.running||terminal||!state.ready||!state.workspace||(mediaBusy&&batch!==mediaJob))return false;
 if(!state.conversation)state.conversation=newDraft(state.workspace);
 const cid=state.conversation.id;
 const job=attachmentJob={cid,cancelled:false};
 const staged=[];
 const stale=()=>job.cancelled||cid!==state.conversation?.id||terminal||state.running||(batch&&mediaStale(batch));
 attachmentBusy=true;renderAttachments();
 try{
   for(const f of files){
     if(stale())break;
     const items=attachmentDrafts.get(cid)||[];
     if(items.length+staged.length>=5){showToast(tr('每条消息最多 5 个附件','At most 5 attachments'),'error');break;}
     const mb=/\.(pdf|docx|xlsx)$/i.test(f.name)?16:5;
     if(f.size>mb*1024*1024){showToast(f.name+' · '+mb+tr(' MiB 上限，请先拆分',' MiB limit. Split before attaching.'),'error');continue;}
     try{
       job.name=f.name;job.requestId=null;renderAttachments();
       const encoded=await readAttachment(f,job);
       if(stale()||encoded===null)break;
       job.requestId=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
       const res=await window.pywebview.api.add_attachment(cid,f.name,encoded,job.requestId);
       if(stale()||res.cancelled){
         if(res.attachment)await window.pywebview.api.remove_attachment(cid,res.attachment.id);
         break;
       }
       if(res.error){showToast(res.error,'error',6000);continue;}
       const entry={...res.attachment,chars:res.chars,videoFrame:!!batch?.samples.has(f)};
       if(batch)staged.push(entry);
       else attachmentDrafts.set(cid,[...(attachmentDrafts.get(cid)||[]),entry]);
     }catch(err){if(!stale())showToast(tr('无法读取附件','Unable to read attachment'),'error');}
   }
   if(batch){
     if(stale()||staged.length!==files.length)return false;
     attachmentDrafts.set(cid,[...(attachmentDrafts.get(cid)||[]),...staged]);
     staged.length=0;
   }
   return !job.cancelled;
 }finally{
   // A cancelled, stale or partial batch must never join a later draft.
   if(staged.length)await Promise.allSettled(staged.map(a=>window.pywebview.api.remove_attachment(cid,a.id)));
   attachmentBusy=false;attachmentJob=null;renderAttachments();
   if(job.cancelled)$('input').focus({preventScroll:true});
 }
}
function bindAttachments(){
 $('cancelReading').onclick=cancelReading;
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&(attachmentJob||mediaBusy)){e.preventDefault();e.stopPropagation();cancelReading();}},true);
 $('attach').onclick=()=>openAttachmentCategories();
 $('attachmentPicker').onchange=e=>{const files=Array.from(e.target.files||[]);e.target.value='';chooseMediaFiles(files);};
 const composer=$('composer');
 composer.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files')){e.preventDefault();composer.classList.add('drag-files');}});
 composer.addEventListener('dragleave',e=>{if(!composer.contains(e.relatedTarget))composer.classList.remove('drag-files');});
 composer.addEventListener('drop',e=>{composer.classList.remove('drag-files');if(e.dataTransfer?.files?.length){e.preventDefault();chooseMediaFiles(Array.from(e.dataTransfer.files));}});
 $('input').addEventListener('paste',e=>{if(e.clipboardData?.files?.length){e.preventDefault();chooseMediaFiles(Array.from(e.clipboardData.files));}});
 document.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});
 document.addEventListener('drop',e=>{composer.classList.remove('drag-files');e.preventDefault();});
 renderAttachments();
}

// Only actual native save receipts can open a folder. No model-provided URL
// or path is used as an open command; the bridge accepts the receipt ID.
let savedFeedbackTimer=null,savedFeedbackAction=null,pendingSavedFeedback=null;
function hideSavedFileToast(){clearTimeout(savedFeedbackTimer);$('fileSavedToast').hidden=true;savedFeedbackAction=null}
function startSavedFeedbackTimer(){clearTimeout(savedFeedbackTimer);savedFeedbackTimer=setTimeout(hideSavedFileToast,12000)}
function showSavedFileToast(path,action,count=1){
 savedFeedbackAction=action;
 $('fileSavedTitle').textContent=count>1?tr('文件已保存','Files saved')+' · '+count:tr('文件已保存','File saved');
 $('fileSavedPath').textContent=path;$('fileSavedPath').title=path;
 $('fileSavedAction').textContent=tr('打开所在文件夹 ↗','Open containing folder ↗');
 $('fileSavedToast').hidden=false;startSavedFeedbackTimer();
}
function rememberSavedFiles(task,conv,files){
 const item=files[files.length-1],workspace=conv.workspace||state.workspace||'';
 if(!item?.id||!item.path)return;
 const path=workspace.replace(/[\\/]+$/,'')+'\\'+item.path.replace(/\//g,'\\');
 pendingSavedFeedback={task,path,count:files.length,action:()=>window.pywebview.api.result_file(conv.id,item.id,'folder')};
}
function showPendingSavedFile(task){
 if(!pendingSavedFeedback||pendingSavedFeedback.task!==task)return;
 const p=pendingSavedFeedback;pendingSavedFeedback=null;showSavedFileToast(p.path,p.action,p.count);
}
$('fileSavedOpen').onclick=async()=>{const action=savedFeedbackAction;if(!action)return;
 try{const r=await action();if(!r.ok)throw Error(r.error);hideSavedFileToast()}
 catch{showToast(tr('无法打开文件夹','Could not open folder'),'error')}
};
$('fileSavedClose').onclick=hideSavedFileToast;
$('fileSavedToast').onmouseenter=()=>clearTimeout(savedFeedbackTimer);
$('fileSavedToast').onmouseleave=startSavedFeedbackTimer;
// Only server-generated receipts can become interactive file cards.
function resultCard(cid,file){
 const card=mk('section','result-card'),top=mk('div','result-head'),details=mk('div','result-title');
 const actions=mk('div','result-actions'),body=mk('div','result-body');
 const name=mk('strong',null,file.path);
 const origin=file.kind==='moved'?tr('移动后已核验','Verified after move'):file.kind==='text'?tr('写入后已回读','Verified after writing'):tr('生成时已回读','Read back on creation');
 const subtitle=mk('small',null,origin+' · '+Number(file.size).toLocaleString()+' B · SHA-256 '+file.sha256.slice(0,10));
 subtitle.title=file.sha256;details.append(name,subtitle);
 top.append(glyph('document'),details,actions);body.hidden=true;
 card.append(top,body);card.setAttribute('aria-label',file.path);
 for(const [op,label] of [['preview',tr('预览','Preview')],['open',tr('打开','Open')],['folder',tr('所在位置','Folder')],['save',tr('另存为','Save as')]]){
   if(file.kind==='moved'&&op!=='folder')continue;
   if(file.kind==='text'&&(op==='open'||(op==='save'&&!/\.(txt|md)$/i.test(file.path))))continue;
   const button=mk('button','text-button',label);button.type='button';
   if(op==='preview')button.setAttribute('aria-expanded','false');
   button.onclick=async()=>{
     if(op==='preview'&&!body.hidden){body.hidden=true;button.setAttribute('aria-expanded','false');button.textContent=label;return;}
     if(state.running||state.conversation?.id!==cid)return;
     for(const b of actions.children)b.disabled=true;
     try{
       const r=await window.pywebview.api.result_file(cid,file.id,op);
       if(r.cancelled||!card.isConnected)return;
       if(!r.ok){showToast(r.error||tr('文件不可用','File unavailable'),'error');return;}
       if(op==='preview'){
         const pre=mk('pre',null,r.text);pre.tabIndex=0;
         body.replaceChildren();
         if(r.table?.rows?.length){
           const sheet=mk('small','result-sheet',r.table.sheet);
           const scroll=mk('div','result-table-scroll');scroll.tabIndex=0;
           const table=mk('table','result-table'),head=mk('thead'),tbody=mk('tbody');
           for(const [i,row] of r.table.rows.entries()){
             const line=mk('tr');
             for(const cell of row){const td=mk(i===0?'th':'td',null,String(cell));if(i===0)td.scope='col';line.append(td);}
             (i===0?head:tbody).append(line);
           }
           table.append(head,tbody);scroll.append(table);body.append(sheet,scroll);
           if(r.table.clipped)body.append(mk('small',null,tr('仅展示前 100 行及 24,000 字符以内的完整行。打开文件可查看全部。','Preview: up to 100 complete rows and 24,000 characters. Open the file for all content.')));
           const raw=mk('details','result-raw'),summary=mk('summary',null,tr('原始读取文本','Raw extracted text'));
           raw.append(summary,pre);body.append(raw);
         }else body.append(pre);
         body.hidden=false;
         if(r.clipped)body.append(mk('small',null,tr('仅预览前 24,000 字符，打开文件可查看全文。','Preview limited to 24,000 characters. Open the file for all content.')));
         button.textContent=tr('收起','Collapse');button.setAttribute('aria-expanded','true');
         card.scrollIntoView({block:'nearest'});
       }else if(op==='save'&&r.saved_location)showSavedFileToast(r.saved_location.path,()=>window.pywebview.api.open_saved_location(r.saved_location.id));
     }catch{showToast(tr('无法处理该文件','Unable to process file'),'error');}
     finally{for(const b of actions.children)b.disabled=false;}
   };
   actions.append(button);
 }
 return card;
}
