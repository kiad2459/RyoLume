Object.assign(I18N_EN,{
'获取 API Key ↗':'Get API key ↗','获取 API Key':'Get API key','已保存到本机':'Saved locally','撤销未保存更改':'Discard unsaved changes','保存外观':'Save appearance','正在保存…':'Saving…','有未保存的更改':'Unsaved changes','未保存，请重试':'Not saved; retry',
'折射刷新目标':'Optical frame-rate target','自动':'Auto','停止桌面折射':'Stop desktop refraction','真实桌面折射（实验）':'Live desktop refraction (experimental)','选择显示器并启用':'Choose display and enable','需系统选择整个显示器（单显示器预览）。画面只在本机 GPU 处理；不保存、不上传。启用时本软件暂时不出现在屏幕录制中，停止后恢复。':'Choose a full display through the system picker (single-display preview). Frames stay on the local GPU and are not saved or uploaded. This app is excluded from screen recordings only while active and restored on stop.'
});
Object.assign(I18N_EN,{'GPU 渲染策略':'GPU rendering profile','自动识别 NVIDIA 等适配器；根据实际算力选择渲染比例。':'Detect NVIDIA and other adapters; choose a raster ratio based on capability.','自动适配':'Auto adapt','性能优先':'Performance','画质优先':'Quality','玻璃层次':'Glass layers','分层玻璃':'Layered glass','全局统一':'Uniform glass','分层玻璃保留局部质感；全局统一使整窗只应用一层不透明度。':'Layered glass retains local surfaces. Uniform glass applies opacity only once to the whole window.','字体对比度':'Text contrast','定制主题':'Custom theme','导入主题文件':'Import theme file','应用随包定制':'Apply bundled theme','个性签名':'Personal signature','导入本地 SVG 或清晰签名图片；图片近似矢量描线，笔画顺序为估计。原品牌图标保持不变。':'Import a local SVG or clear signature image. Raster images are approximate vector traces with estimated stroke order; the brand icon stays unchanged.','上传签名':'Upload signature','启动签名':'Startup signature','侧栏签名':'Sidebar signature','签名书写动画':'Signature writing animation','恢复原签名':'Restore original signature','已导入矢量签名':'Vector signature imported','默认 LumeGlide 签名':'Default LumeGlide signature','系统磨砂（固定）':'System frosting (fixed level)','玻璃不透明度':'Glass opacity','透明 — 不透明':'Clear — opaque','系统磨砂独立开关；模糊滑条用于应用内材质和实验 GPU 折射。':'System frosting is independent; blur slider controls in-app material and experimental GPU refraction.','默认 · 桌面（Windows）':'Default · desktop (Windows)','主题预设':'Theme preset','全透明 · 桌面':'Clear · desktop','系统 Acrylic 模糊（固定级别）':'System Acrylic blur (fixed level)','原生桌面透视':'Native desktop view','应用内材质':'In-app material'});
// Local appearance preview; commit completed edits atomically, never on every drag frame.
Object.assign(I18N_EN,{'系统 Acrylic 模糊（固定档）':'System Acrylic blur (fixed level)','系统磨砂不可用，已改为透明玻璃':'System blur unavailable. Using clear glass.','应用内部材质':'In-app material','GPU 实时桌面玻璃':'GPU live desktop glass','桌面合成暂不可用，正尝试恢复':'Desktop composition temporarily unavailable; attempting recovery','桌面合成不可用，暂时使用实色；重新聚焦将重试':'Desktop composition unavailable; using solid colors. Refocus to retry.'});
Object.assign(I18N_EN,{'显示器授权':'Monitor authorization','尚未记住显示器。':'No monitor remembered.','已授权并记住本机显示器，可一键恢复。':'This display is authorised and remembered; restore with one click.','授权并记住此显示器':'Authorise and remember this display','重新授权此显示器':'Reauthorise this display','恢复已授权显示器':'Restore authorised display','只用本次（系统选择）':'Use once (Windows picker)','停止并忘记授权':'Stop and forget authorization','启动时恢复已授权显示器的玻璃效果':'Restore authorised desktop glass at startup','默认关闭；只恢复同一已授权显示器，显示器改变或 Windows 拒绝时停止。关闭当前折射将关闭此项。':'Off by default. Restore only the same authorised monitor; stop if it changes or Windows denies access. Stopping refraction turns this setting off.','仅支持单显示器。一次性使用需系统选择；也可明确授权并记住此显示器。画面只在本机 GPU 处理，不保存、不上传、不发送给模型。Windows 捕获指示保持开启；启用时本软件暂时不出现在屏幕录制中，停止后恢复。':'Single-monitor mode only. Choose via Windows for one-time use, or explicitly authorise and remember this monitor. Frames stay on the local GPU; never saved, uploaded or sent to a model. Windows capture indicator remains visible. The app is excluded from screen recording only while enabled.'});
 Object.assign(I18N_EN,{'录屏演示模式':'Recording demo mode','录屏演示 · 静态背景':'Recording demo · static backdrop','进入录屏演示':'Enter recording demo','恢复实时折射':'Resume live refraction','主动启用后先停止实时桌面采集，仅在 GPU 中保留最后一帧；软件界面和动画仍动态，冻结的桌面背景可随玻璃参数重新渲染。开启前请确保桌面帧中无敏感内容。':'When explicitly enabled, live capture stops first. The last frame remains only in GPU memory; UI animation continues and glass parameters can redraw the static backdrop. Ensure no sensitive content is visible on the desktop before enabling.'});
 // Local appearance preview; commit completed edits atomically, never on every drag frame.
let materialDraft=null, materialImages={}, materialSaved={}, materialKey='', selectedSlot='global';const wallpaperLumas=new Map(),wallpaperSizes=new Map();
Object.assign(I18N_EN,{'签名下划线流光':'Animate signature underline','界面材质':'Interface material','默认实色不透明；玻璃可随时调节，保留上次保存的设置。':'Solid by default; glass is adjustable and saved preferences are kept.','实色不透明':'Solid opaque','透明玻璃':'Transparent glass','当前为实色；切换透明玻璃后生效':'Solid material; takes effect in glass mode'});
const AP_DEFAULT={signature_id:'',signature_presets:[],signature_flow:true,signature_startup:true,signature_sidebar:true,signature_animate:true,background_mode:'default',backgrounds:{},material:100,native_acrylic:false,glass_scope:'layered',optical_profile:'auto',optical_target:0,background_shade:25,font_contrast:72,glass_blur:50,glass_refraction:70,background_rendering:false,background_fit:'cover',background_x:50,background_y:50,nickname:''};
let signatureCache=null,signatureCacheId='',signatureFetchId='';
function renderPersonalSignature(d){
 const brand=document.querySelector('#sidebar .brand');if(!brand)return;
 const original=brand.querySelector('svg:not(.personal-signature)'),previous=brand.querySelector('.personal-signature');
 const val=signatureCacheId===d.signature_id?signatureCache:null;
 if(d.signature_id&&signatureFetchId!==d.signature_id&&signatureCacheId!==d.signature_id){
   const id=d.signature_id;signatureFetchId=id;
   window.pywebview?.api.personal_signature(id).then(data=>{if(signatureFetchId===id)signatureFetchId='';if(materialDraft?.signature_id!==id)return;signatureCache=data;signatureCacheId=id;renderPersonalSignature(materialDraft);if($('startupVeil')?.classList.contains('startup-done'))playStartupBrand()}).catch(()=>{});
 }
 if(!d.signature_sidebar||!val){if(previous)previous.remove();if(original)original.removeAttribute('hidden');}
 else if(!previous||previous.dataset.id!==d.signature_id){
   if(previous)previous.remove();if(original)original.setAttribute('hidden','');
   const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',val.viewbox.join(' '));svg.setAttribute('class','personal-signature');svg.dataset.id=d.signature_id;svg.setAttribute('aria-label','LumeGlide personal signature');
   const g=document.createElementNS(ns,'g');g.setAttribute('stroke','currentColor');g.setAttribute('fill','none');g.setAttribute('stroke-width',val.stroke);g.setAttribute('stroke-linecap','round');g.setAttribute('stroke-linejoin','round');
   for(const d of val.paths){const path=document.createElementNS(ns,'path');path.setAttribute('d',d);g.append(path)}svg.append(g);brand.prepend(svg);applySignatureWave(svg,'sidebar');
 }
 document.documentElement.dataset.signatureFlow=String(d.signature_flow!==false);
 renderSignaturePreview(d,val,original);renderSignatureLibrary(d,original);
 const flow=$('signatureFlow');
 flow.checked=d.signature_flow!==false;
 $('signatureFlowRow').hidden=!val||!$('signaturePreviewInk').querySelector('.signature-rail');
 if($('signatureStatus'))$('signatureStatus').textContent=d.signature_id?signatureLabel(d.signature_presets?.find(p=>p.id===d.signature_id)?.name||'Imported signature'):tr('默认 LumeGlide 签名','Default LumeGlide signature');
}
Object.assign(I18N_EN,{'LumeGlide 官方签名示例':'LumeGlide Official Signature Example','签名预设':'Signature presets','签名仅保存在本机，点击即可切换。':'Signatures stay on this device. Click to switch.','默认 LumeGlide':'Default LumeGlide','已选中':'Selected','更名':'Rename','移除预设':'Remove preset','签名名称':'Signature name','已导入签名':'Imported signature'});
let signatureLibraryKey='',signatureLibraryGeneration=0;
function signatureLabel(name){return name==='Imported signature'?tr('已导入签名','Imported signature'):name==='LumeGlide Official Signature Example'?tr('LumeGlide 官方签名示例','LumeGlide Official Signature Example'):name}
function addSignaturePreset(r,name){
 const rows=materialDraft.signature_presets||[];
 if(!rows.some(p=>p.id===r.id)){
   if(rows.length>=128)throw Error('Signature library is full (128 presets).');
   materialDraft.signature_presets=[...rows,{id:r.id,name:String(name||'Imported signature').trim().slice(0,60)||'Imported signature'}];
 }
 materialDraft.signature_id=r.id;signatureCacheId=r.id;signatureCache=r.signature;signatureFetchId='';
}
function renderSignatureLibrary(d,original){
 const container=$('signatureLibrary');if(!container)return;
 const entries=[{id:'',name:tr('默认 LumeGlide','Default LumeGlide')},...(d.signature_presets||[])];
 const key=JSON.stringify([d.signature_id,entries]);if(signatureLibraryKey===key)return;signatureLibraryKey=key;
 const generation=++signatureLibraryGeneration;container.replaceChildren();
 for(const item of entries){
   const card=document.createElement('div');card.className='signature-card';
   const choose=document.createElement('button');choose.type='button';choose.className='signature-card-main';choose.setAttribute('aria-pressed',String(item.id===d.signature_id));
   const thumb=document.createElement('span');thumb.className='signature-card-ink';
   const title=document.createElement('span');title.className='signature-card-name';title.textContent=signatureLabel(item.name);
   choose.append(thumb,title);card.append(choose);
   if(item.id===d.signature_id){const selected=document.createElement('span');selected.className='signature-card-selected';selected.textContent='✓ '+tr('已选中','Selected');choose.append(selected)}
   const show=data=>{
     if(generation!==signatureLibraryGeneration)return;
     let svg;
     if(data){const ns='http://www.w3.org/2000/svg';svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',data.viewbox.join(' '));const g=document.createElementNS(ns,'g');g.setAttribute('fill','none');g.setAttribute('stroke','currentColor');g.setAttribute('stroke-width',data.stroke);g.setAttribute('stroke-linecap','round');g.setAttribute('stroke-linejoin','round');for(const p of data.paths){const el=document.createElementNS(ns,'path');el.setAttribute('d',p);g.append(el)}svg.append(g)}
     else if(!item.id&&original){svg=original.cloneNode(true);svg.removeAttribute('hidden');svg.removeAttribute('id');svg.removeAttribute('class');svg.querySelectorAll('defs,.orbit-flow,.orbit-highlight').forEach(el=>el.remove());svg.querySelectorAll('[id]').forEach(el=>el.removeAttribute('id'));svg.querySelectorAll('[stroke]').forEach(el=>el.setAttribute('stroke','currentColor'))}
     if(svg){svg.setAttribute('aria-hidden','true');thumb.replaceChildren(svg)}
   };
   if(item.id)window.pywebview?.api.personal_signature(item.id).then(show).catch(()=>{});else show(null);
   choose.onclick=()=>{if(materialDraft&&materialDraft.signature_id!==item.id){materialDraft.signature_id=item.id;renderPersonalSignature(materialDraft);saveAppearanceDraft()}};
   if(item.id&&!item.builtin){const actions=document.createElement('div');actions.className='signature-card-actions';const name=document.createElement('input');name.type='text';name.maxLength=60;name.value=item.name;name.setAttribute('aria-label',tr('签名名称','Signature name'));name.hidden=true;
     const rename=document.createElement('button');rename.type='button';rename.textContent=tr('更名','Rename');rename.onclick=()=>{name.hidden=false;name.focus();name.select()};name.onchange=()=>{const value=name.value.trim();if(value&&materialDraft){materialDraft.signature_presets=materialDraft.signature_presets.map(p=>p.id===item.id?{...p,name:value}:p);renderSignatureLibrary(materialDraft,original);saveAppearanceDraft()}name.hidden=true};name.onkeydown=e=>{if(e.key==='Enter')name.blur();if(e.key==='Escape'){name.value=item.name;name.hidden=true}};
     const remove=document.createElement('button');remove.type='button';remove.textContent=tr('移除预设','Remove preset');remove.onclick=()=>{if(!materialDraft)return;materialDraft.signature_presets=materialDraft.signature_presets.filter(p=>p.id!==item.id);if(materialDraft.signature_id===item.id)materialDraft.signature_id='';renderPersonalSignature(materialDraft);saveAppearanceDraft()};
     actions.append(rename,remove,name);card.append(actions)}
   container.append(card);
 }
}
function renderSignaturePreview(d,val,original){
 const host=$('signaturePreviewInk');if(!host)return;
 const key=val?d.signature_id:'original';
 if(host.dataset.signature===key&&host.firstChild)return;
 let svg;
 if(val){
   const ns='http://www.w3.org/2000/svg';svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',val.viewbox.join(' '));
   const g=document.createElementNS(ns,'g');g.setAttribute('fill','none');g.setAttribute('stroke','currentColor');g.setAttribute('stroke-width',val.stroke);g.setAttribute('stroke-linecap','round');g.setAttribute('stroke-linejoin','round');
   for(const path of val.paths){const p=document.createElementNS(ns,'path');p.setAttribute('d',path);g.append(p)}svg.append(g);
 }else if(original){svg=original.cloneNode(true);svg.removeAttribute('hidden');svg.removeAttribute('class');svg.removeAttribute('id');svg.querySelectorAll('[id]').forEach(e=>{const id=e.id;if(id.startsWith('ryo-orbit-gradient-')){const next=id+'-preview';e.id=next;svg.querySelectorAll('[stroke]').forEach(p=>{if(p.getAttribute('stroke')==='url(#'+id+')')p.setAttribute('stroke','url(#'+next+')')})}else e.removeAttribute('id')});}
 if(!svg)return;svg.setAttribute('aria-hidden','true');host.replaceChildren(svg);host.dataset.signature=key;
 if(val)applySignatureWave(svg,'preview');
}
$('signaturePreview').onclick=()=>{
 const svg=$('signaturePreviewInk').querySelector('svg');if(svg?.querySelector('.brand-orbit')){animateBrandWordmark(svg,{duration:1430});return;}
 const paths=[...$('signaturePreviewInk').querySelectorAll('path')].filter(p=>!p.closest('.brand-orbit')&&!p.classList.contains('signature-rail'));if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
 let delay=0;for(const p of paths){p.getAnimations().forEach(a=>a.cancel());const n=p.getTotalLength(),duration=Math.max(90,Math.min(360,n*1.6));p.animate([{strokeDasharray:n+' '+n,strokeDashoffset:n},{strokeDasharray:n+' '+n,strokeDashoffset:0}],{duration,delay,easing:'ease-out',fill:'backwards'});delay+=duration*.6}
};
Object.assign(I18N_EN,{'点击重播签名动画':'Replay signature animation','签名预览，点击重播':'Signature preview, replay animation'});
let startupBrandPlayed=false;
function playStartupBrand(){
 if(startupBrandPlayed||!materialDraft||document.documentElement.dataset.renderPaused==='true')return;
 if(materialDraft.signature_id&&materialDraft.signature_sidebar&&signatureCacheId!==materialDraft.signature_id)return;
 startupBrandPlayed=true;
 animateSidebarWordmark();
 if(materialDraft.signature_animate!==false)document.documentElement.dataset.sidebarStamp='true';
}
function animateSidebarWordmark(){if(materialDraft?.signature_animate===false||matchMedia('(prefers-reduced-motion: reduce)').matches||document.documentElement.dataset.renderPaused==='true')return;const svg=document.querySelector('#sidebar .brand svg:not([hidden])');if(svg?.querySelector('.brand-orbit')){animateBrandWordmark(svg,{duration:1430});return;}Array.from(document.querySelectorAll('#sidebar .brand svg:not([hidden]) path')).filter(p=>!p.closest('.brand-orbit')&&!p.classList.contains('signature-rail')).forEach((p,i)=>{const n=p.getTotalLength();p.animate([{strokeDasharray:n+' '+n,strokeDashoffset:n},{strokeDasharray:n+' '+n,strokeDashoffset:0}],{duration:360,delay:i*55,easing:'ease-out',fill:'none'})})}

function localImage(uri){return /^data:image\/jpeg;base64,[a-z0-9+/=]+$/i.test(uri||'')?'url("'+uri+'")':'none'}
function contrastWallpaper(d,images,t){
 const strength=Math.max(0,Math.min(1,Number(d.font_contrast??72)/100));
 const root=document.documentElement,main=document.querySelector('#shell>main'),side=$('sidebar'),title=$('titlebar'),settingsBody=$('settingsBody'),settingsNav=document.querySelector('.settingsNav');
 const set=(el,uri,glass)=>{if(!el)return;let l=uri?(wallpaperLumas.get(uri)??.20):(document.documentElement.dataset.theme==='dark'?.06:.94);
 if(uri)l=l*(1-d.background_shade/100);
 const dark=l<.48,ink=dark?'#FFFFFF':'#202332',shadow=dark?'#000A':'#FFFFFFB3';
 el.style.setProperty('--wall-ink',ink);el.style.setProperty('--wall-shadow',shadow);
 const seed=document.documentElement.dataset.accent||'#6B5BA8';el.style.setProperty('--wall-logo',brandFit(seed,dark?'#252432':'#F9F7FA',dark?'#FFFFFF':'#000000'));
 if(glass){const surface=document.documentElement.dataset.theme==='dark'?.06:.94,blend=l*(1-t)+surface*t;const level=Math.round(blend*255).toString(16).padStart(2,'0'),bg='#'+level.repeat(3),light=brandContrast('#10121C',bg)>=brandContrast('#FFFFFF',bg),strong=light?'#10121C':'#FFFFFF',soft=light?'#454853':'#D6DAE5',gi=brandFit(brandMix(soft,strong,strength),bg,strong);el.style.setProperty('--glass-ink',gi);el.style.setProperty('--glass-muted',brandFit(brandMix(gi,bg,.19*(1-strength)),bg,strong));el.style.setProperty('--glass-shadow',light?'#FFFFFF':'#000000');el.style.setProperty('--readability-rim',light?'#FFFFFF':'#000000');
 if(el===side){el.style.setProperty('--wall-ink',gi);el.style.setProperty('--wall-shadow',blend>.46?'transparent':'#0008');const channel=Math.round(blend*255).toString(16).padStart(2,'0'),bg='#'+channel.repeat(3);el.style.setProperty('--wall-logo',brandFit(seed,bg,blend>.46?'#000000':'#FFFFFF'))}
 }
 if(uri&&!wallpaperLumas.has(uri)){if(wallpaperLumas.size>=12){const oldest=wallpaperLumas.keys().next().value;wallpaperLumas.delete(oldest);wallpaperSizes.delete(oldest)}wallpaperLumas.set(uri,.2);const im=new Image();im.onload=()=>{try{wallpaperSizes.set(uri,[im.naturalWidth,im.naturalHeight]);const c=document.createElement('canvas');c.width=c.height=16;const ctx=c.getContext('2d');ctx.drawImage(im,0,0,16,16);const px=ctx.getImageData(0,0,16,16).data;let sum=0;for(let i=0;i<px.length;i+=4)sum+=(px[i]*.2126+px[i+1]*.7152+px[i+2]*.0722)/255;wallpaperLumas.set(uri,sum/(px.length/4));if(materialDraft)renderMaterial(materialDraft,materialImages)}catch(e){}};im.src=uri;}
 };
 if(d.background_mode==='global'){set(main,images.global,true);set(side,images.global,true);set(title,images.global,true)}else if(d.background_mode==='split'){set(main,images.main,true);set(side,images.sidebar,true);set(title,images.main,true)}else{set(main,'',true);set(side,'',true);set(title,'',true)}
 const bg=d.background_mode==='global'?images.global:d.background_mode==='split'?images.main:'';const nav=d.background_mode==='split'?images.sidebar:bg;set(settingsBody,bg,true);set(settingsNav,nav,true);
}
let nativeMaterialTimer=null,nativeMaterialRequest=0,nativeMaterialKey='',nativeMaterialRetry=null,nativeMaterialFailures=0;
function syncNativeGlass(d,force=false){
 if(document.documentElement.dataset.nativeBackdrop!=='true'||!window.pywebview?.api?.native_glass_preview)return;
 const root=document.documentElement,dark=root.dataset.theme==='dark';
 // Keep a stable native backing plane under the desktop source, even at 100% CSS opacity.
 // This avoids tearing down DWM midway through a slider gesture.
 const desktop=d.background_mode==='default',args=[d.background_mode,desktop?0:100,0,!!d.native_acrylic];
 const key=JSON.stringify([...args,dark]);
 if(!force&&key===nativeMaterialKey)return;
 if(key!==nativeMaterialKey){nativeMaterialFailures=0;}
 nativeMaterialKey=key;const seq=++nativeMaterialRequest;clearTimeout(nativeMaterialTimer);clearTimeout(nativeMaterialRetry);
 nativeMaterialTimer=setTimeout(async()=>{
  let r;
  try{r=await window.pywebview.api.native_glass_preview(...args,seq,dark,force)}
  catch{r={mode:'opaque',fallback:true}}
  if(seq!==nativeMaterialRequest||r.mode==='stale')return;
  const solidFallback=r.fallback&&r.mode!=='clear';
  root.dataset.nativeGlass=solidFallback?'fallback':r.mode;
  updateGlassBlurHint();
  const status=$('nativeMaterialStatus');
  if(status)status.textContent=materialDraft?.material===100?tr('实色不透明','Solid opaque'):solidFallback?(nativeMaterialFailures>=2?tr('桌面合成不可用，暂时使用实色；重新聚焦将重试','Desktop composition unavailable; using solid colors. Refocus to retry.'):tr('桌面合成暂不可用，正尝试恢复','Desktop composition temporarily unavailable; attempting recovery')):
   r.fallback?tr('系统磨砂不可用，已改为透明玻璃','System blur unavailable. Using clear glass.'):
   r.mode==='acrylic'?tr('系统 Acrylic 模糊（固定档）','System Acrylic blur (fixed level)'):
   r.mode==='clear'?tr('原生桌面透视','Native desktop view'):r.mode==='optical'?tr('GPU 实时桌面玻璃','GPU live desktop glass'):tr('应用内部材质','In-app material');
  if(solidFallback&&desktop&&nativeMaterialFailures++<2)nativeMaterialRetry=setTimeout(()=>{if(seq===nativeMaterialRequest&&materialDraft)syncNativeGlass(materialDraft,true)},350);
  if(!solidFallback)nativeMaterialFailures=0;
 },force?0:35);
}
function updateGlassBlurHint(){
 const hint=$('glassBlurHint');if(!hint||!materialDraft)return;
 const d=materialDraft,active=opticalState?.state==='active';
 if(d.material===100){hint.textContent=tr('当前为实色；切换透明玻璃后生效','Solid material; takes effect in glass mode');return;}
 const value=Number(d.glass_blur??0);
 hint.textContent=value+'% · '+(d.background_mode!=='default'?tr('图片背景模糊，可连续调整','Image backdrop: continuously adjustable'):
 active?opticalState.demo_state==='demo'?tr('GPU 静态桌面帧磨砂，可连续调整','GPU frozen backdrop frost: continuously adjustable'):tr('GPU 桌面磨砂，可连续调整','GPU desktop frost: continuously adjustable'):
 d.native_acrylic?tr('系统磨砂固定；启用 GPU 后可连续调整桌面磨砂','System frost is fixed; enable GPU to adjust desktop frost'):
 tr('当前原生透视；启用 GPU 后可调整真实桌面磨砂','Native clear view; enable GPU to adjust real desktop frost'));
}
let opticalState={available:false,state:'idle',remembered:false,auto_restore:false},opticalPoll=null,opticalSettingKey='',opticalStartupRequested=false,opticalBusy=false;
function opticalEligible(d){return !!d&&d.background_mode==='default'&&d.material>=0&&d.material<100&&(d.glass_refraction>0||d.glass_blur>0)}
function opticalEligibilityReason(d,s,active){
 if(opticalBusy)return tr('正在处理折射请求…','Processing the refraction request…');
 if(active)return '';
 if(!s.available){
  if(s.detail==='helper_missing')return tr('原生光学组件缺失或校验失败。应用内玻璃仍可用。','Native optical component missing or unverified. In-app glass still works.');
  if(s.detail==='requires_windows_2004')return tr('需要 Windows 10 2004 或更新版本。','Requires Windows 10 2004 or later.');
  if(s.detail==='status_check_failed')return tr('未能读取光学状态，请重新进入外观以重试。','Could not read optical status. Reopen Appearance to retry.');
  return tr('正在检查原生光学组件…','Checking the native optical component…');
 }
 if(!d)return tr('正在读取外观设置…','Reading appearance settings…');
 if(d.background_mode!=='default')return tr('将背景布局改为「默认·桌面」才能折射真实桌面。','Choose Default · Desktop to refract the real desktop.');
 if(!(d.material>=0&&d.material<100))return tr('将玻璃不透明度调到低于 100%。','Set glass opacity below 100%.');
 if(!(d.glass_refraction>0||d.glass_blur>0))return tr('将玻璃模糊度或折射强度至少一项调到大于 0%。','Set glass blur or refraction above 0%.');
 return '';
}
function renderOptical(){
 const active=['selecting','starting','active'].includes(opticalState.state);
 if(!$('opticalControls'))return;updateGlassBlurHint();
 $('opticalControls').hidden=false;
 $('opticalStop').hidden=!active;
 $('opticalToggle').textContent=active?tr('停止桌面折射','Stop desktop refraction'):opticalState.remembered?tr('恢复已授权显示器','Restore authorised display'):tr('选择显示器并启用','Choose display and enable');
 $('opticalToggle').disabled=opticalBusy||!opticalState.available||(!active&&!opticalEligible(materialDraft));$('opticalFps').disabled=active||!opticalState.available;$('opticalProfile').disabled=active||!opticalState.available;
 const eligibility=$('opticalEligibility');if(eligibility){const reason=opticalEligibilityReason(materialDraft,opticalState,active);eligibility.textContent=reason;eligibility.hidden=!reason;}
 $('opticalRememberStatus').textContent=opticalState.remembered?tr('已授权并记住本机显示器，可一键恢复。','This display is authorised and remembered; restore with one click.'):tr('尚未记住显示器。','No monitor remembered.');
 $('opticalRemember').textContent=opticalState.remembered?tr('重新授权此显示器','Reauthorise this display'):tr('授权并记住此显示器','Authorise and remember this display');
 $('opticalRemember').disabled=opticalBusy||active||!opticalState.available||!opticalEligible(materialDraft);
 $('opticalForgetRow').hidden=!opticalState.remembered;$('opticalForget').disabled=opticalBusy;
 $('opticalSelectOnce').disabled=opticalBusy||active||!opticalState.available||!opticalEligible(materialDraft);
 $('opticalAuto').checked=opticalState.auto_restore===true;$('opticalAuto').disabled=opticalBusy||!opticalState.remembered||!opticalState.available;
 const demonstration=opticalState.demo_state==='demo',transition=['freezing','awaiting_host','resuming'].includes(opticalState.demo_state);
 $('opticalDemoBadge').hidden=!demonstration;
 $('opticalDemoBadge').textContent=tr('录屏演示 · 静态背景','Recording demo · static backdrop');
 $('opticalDemo').textContent=demonstration?tr('恢复实时折射','Resume live refraction'):tr('进入录屏演示','Enter recording demo');
 $('opticalDemo').disabled=opticalBusy||transition||opticalState.state!=='active'||(!demonstration&&!opticalState.demo_available);
 $('opticalDemoStatus').textContent=demonstration?tr('实时采集已停止；背景为 GPU 静态帧，窗口已恢复原有录屏属性。','Live capture stopped; frozen GPU backdrop. Original recording affinity restored.'):transition?tr('正在验证录屏与实时采集互斥…','Verifying that recording and live capture are mutually exclusive…'):tr('实时折射时窗口暂时从录屏排除；有真实渲染帧后可进入演示。','Live refraction excludes the window from recording; demo is available after a complete rendered frame.');
 $('opticalGpu').textContent=opticalState.adapter||tr('启用后显示实际使用的显卡','Actual GPU shown after enabling');$('opticalMetrics').textContent=demonstration?tr('实时采集已停止 · GPU 静态帧','Live capture stopped · GPU frozen frame'):(opticalState.metrics||'');
 const phase={selecting:opticalState.mode==='restore'?tr('正在恢复已授权显示器','Restoring authorised monitor'):opticalState.mode==='remember'?tr('等待显示器授权','Waiting for monitor authorisation'):tr('等待选择显示器','Selecting monitor'),starting:tr('正在初始化','Initializing'),rendering:tr('正在渲染','Rendering'),paused:tr('暂时暂停','Paused'),demo_freezing:tr('停止采集并冻结画面','Stopping capture and freezing frame'),demo:tr('录屏演示','Recording demo'),demo_resuming:tr('恢复捕获保护','Restoring capture protection'),failed:tr('异常停止','Failed'),idle:tr('已停止','Stopped')}[opticalState.phase||opticalState.state]||'';
 $('opticalStatus').textContent=[phase,(opticalState.detail==='requires_windows_2004'?tr('真实桌面折射需要 Windows 10 2004 或更新版本；应用内玻璃仍可用。','Desktop refraction requires Windows 10 2004 or newer. In-app glass still works.'):opticalState.detail==='helper_missing'?tr('未包含或无法校验原生光学组件；应用内玻璃仍可用。','Native optical component is missing or could not be verified. In-app glass still works.'):opticalState.detail==='status_check_failed'?tr('光学状态读取失败。','Optical status unavailable.'):opticalState.detail),opticalState.consent_error].filter(Boolean).join(' · ');
}
async function refreshOptical(){
 try{const old=opticalState.state,r=await window.pywebview.api.optical_status();opticalState=r;renderOptical();
  if(['selecting','starting','active'].includes(r.state)){if(materialDraft){if(old!==r.state&&r.state==='active')syncNativeGlass(materialDraft,true);syncOpticalMaterial(materialDraft);}if(!opticalPoll)opticalPoll=setInterval(refreshOptical,800)}
  else{clearInterval(opticalPoll);opticalPoll=null;opticalSettingKey='';if(['selecting','starting','active'].includes(old)&&materialDraft){nativeMaterialKey='';syncNativeGlass(materialDraft,true);if(r.state==='failed')showToast(tr('桌面折射已安全停止。可在外观设置查看原因。','Desktop refraction stopped safely. See Appearance settings for details.'),'error',6500)}}
 }catch{
  if(!['selecting','starting','active'].includes(opticalState.state)){opticalState={...opticalState,available:false,detail:'status_check_failed'};renderOptical();}
 }
}
function opticalSurfaceGeometry(){
 const list=[],settings=!$('settingsView').hidden,selectors=settings?['#settingsView .settings-tab.active','#settingsView .primary','#settingsView .provider-card.active','#titlebar']:['#send:not(:disabled)','#newChat','#composer','#codexPick[aria-pressed=true]','.history-item.active','.message.user .bubble','#titlebar'];
 const rw=innerWidth,rh=innerHeight;
 if(materialDraft?.glass_scope==='uniform')return [[[.5,.5,.5,.5]],Number((rw/rh).toFixed(3))];
 for(const selector of selectors){for(const el of document.querySelectorAll(selector)){
  if(!el.getClientRects().length||getComputedStyle(el).visibility==='hidden')continue;
  const r=el.getBoundingClientRect();if(r.width<12||r.height<12||r.left<0||r.top<0||r.right>rw+.01||r.bottom>rh+.01)continue;
  list.push([(r.left+r.width/2)/rw,(r.top+r.height/2)/rh,r.width/2/rw,r.height/2/rh].map(x=>Number(x.toFixed(5))));
  if(list.length===8)return [list,Number((rw/rh).toFixed(3))];
 }}
 return [list,Number((rw/rh).toFixed(3))];
}
function syncOpticalMaterial(d){
 if(!['selecting','starting','active'].includes(opticalState.state)){renderOptical();return}
 if(!opticalEligible(d)){window.pywebview.api.optical_stop(false).then(refreshOptical).catch(()=>{});return}
 const [surfaces,aspect]=opticalSurfaceGeometry();const key=JSON.stringify([d.glass_refraction,d.glass_blur,!!d.background_rendering,surfaces,aspect]);
 if(key!==opticalSettingKey){opticalSettingKey=key;window.pywebview.api.optical_settings(...JSON.parse(key)).catch(()=>{})}
}
async function opticalAction(mode) {
 if(opticalBusy)return;
 const requestedAuto=$('opticalAuto').checked;
 opticalBusy=true;renderOptical();
 try{
  let r;
  if(mode==='stop')r=await window.pywebview.api.optical_stop(true);
  else if(mode==='forget')r=await window.pywebview.api.optical_forget();
  else if(mode==='auto')r=await window.pywebview.api.optical_auto(requestedAuto);
  else if(mode==='demo_on'||mode==='demo_off')r=await window.pywebview.api.optical_demo(mode==='demo_on');
  else{
   if(!opticalEligible(materialDraft))return;
   r=await window.pywebview.api.optical_start(materialDraft.material,materialDraft.glass_refraction,materialDraft.glass_blur,!!materialDraft.background_rendering,Number($('opticalFps').value),$('opticalProfile').value,mode);
  }
  if(r.error)showToast(r.error,'error',6500);await refreshOptical();
 }catch(e){showToast(String(e),'error',6500)}
 finally{opticalBusy=false;renderOptical()}
}
function toggleOptical(){
 if(['selecting','starting','active'].includes(opticalState.state))return opticalAction('stop');
 return opticalAction(opticalState.remembered?'restore':'picker');
}
window.addEventListener('pywebviewready',()=>refreshOptical());
$('opticalToggle').onclick=toggleOptical;
$('opticalStop').onclick=()=>opticalAction('stop');
$('opticalRemember').onclick=()=>opticalAction('remember');
$('opticalSelectOnce').onclick=()=>opticalAction('picker');
$('opticalForget').onclick=()=>opticalAction('forget');
$('opticalAuto').onchange=()=>opticalAction('auto');
$('opticalDemo').onclick=()=>opticalAction(opticalState.demo_state==='demo'?'demo_off':'demo_on');
function tryOpticalStartup(){
 if(opticalStartupRequested||!window.pywebview?.api)return;
 opticalStartupRequested=true;
 // The bridge reads only its saved, protected consent and persisted appearance.
 // No UI field (or imported theme) can authorise automatic restoration.
 setTimeout(async()=>{try{const r=await window.pywebview.api.optical_restore_startup();if(r.error)showToast(r.error,'error',6500);await refreshOptical()}catch{}},250);
}
function renderMaterial(d,images){
 const root=document.documentElement, t=Math.max(0,Math.min(100,Number(d.material)))/100;
 $('solidDesktop')?.setAttribute('aria-pressed',String(t===1));$('glassDesktop')?.setAttribute('aria-pressed',String(t<1));
 // Glass material is independent of custom image selection.
 root.dataset.brandMotion=String(d.signature_animate!==false);root.dataset.glassScope=d.glass_scope==='uniform'?'uniform':'layered';root.dataset.wallpaper=d.background_mode==='default'?(root.dataset.nativeBackdrop==='true'?'desktop':'glass-default'):d.background_mode;
 root.style.setProperty('--material-alpha',t);const legibility=Math.max(0,Math.min(1,Number(d.font_contrast??72)/100));const darkTheme=root.dataset.theme==='dark',plainBg=darkTheme?'#252431':'#FAF8F5',plainStrong=darkTheme?'#FFFFFF':'#10121C';root.style.setProperty('--readability-solid-ink',brandFit(brandMix(darkTheme?'#D6DAE5':'#454853',plainStrong,legibility),plainBg,plainStrong));root.style.setProperty('--readability-level',legibility);root.style.setProperty('--readability-weight',String(Math.round(400+160*legibility)));root.style.setProperty('--readability-rim-alpha',String(.18+.57*legibility));contrastWallpaper(d,images,t);if($('fontContrastValue'))$('fontContrastValue').textContent=Math.round(legibility*100)+'%';
 const blur=Math.max(0,Math.min(100,Number(d.glass_blur??50))),radius=24*blur/100;root.style.setProperty('--material-blur',radius.toFixed(2)+'px');
 root.dataset.solidMaterial=String(t===1);
 root.style.setProperty('--glass-edge-feather',(6*(1-t)).toFixed(2)+'px');
 root.style.setProperty('--glass-tint-strength',(.78+.22*t).toFixed(3));
 root.style.setProperty('--glass-tint-highlight',(.28*(1-t)).toFixed(3));
 root.style.setProperty('--glass-inner-light',(.22*(1-t)).toFixed(3));
 const pure=t===0&&!d.native_acrylic&&Number(d.glass_blur)===0&&Number(d.glass_refraction)===0;
 root.dataset.pureClear=String(pure);
 root.style.setProperty('--glass-specular',(pure?0:.32*(1-t)).toFixed(3));
 root.style.setProperty('--glass-specular-tail',(pure?0:.12*(1-t)).toFixed(3));

 root.style.setProperty('--glass-shadow-radius',(12+16*(1-Math.abs(2*t-1))).toFixed(1)+'px');
 root.style.setProperty('--glass-shadow-strength',(.08+.045*t).toFixed(3));
root.style.setProperty('--material-highlight',Math.max(0,1-t));
 root.style.setProperty('--wall-position',d.background_x+'% '+d.background_y+'%');root.style.setProperty('--wall-size',d.background_fit==='center'?'auto':d.background_fit);root.style.setProperty('--wall-shade',d.background_shade/100);
 for(const k of ['global','sidebar','main','startup'])root.style.setProperty('--wall-'+k,localImage(images[k]));
 const el=$('glassPreview');if(el){const bg=images.global||images.main||images.sidebar||images.startup;el.style.backgroundImage=bg?localImage(bg):'';const edge=el.querySelector('.glass-refraction-edge');if(edge){edge.style.backgroundImage=bg?localImage(bg):'linear-gradient(135deg,#6b5ba8,#bfd7e4 40%,#e8bba7)';edge.style.backgroundSize='cover';edge.style.backgroundPosition='center';}}
 renderComposerRefraction(d,images,t);renderPersonalSignature(d);syncNativeGlass(d);syncOpticalMaterial(d);updateReasoningGlassTone();updateRenderPolicy();
 const f=$('ryoDisplacement');if(f)f.setAttribute('scale',String(18*Math.max(0,1-t)*Math.max(0,Math.min(100,Number(d.glass_refraction??70)))/70));
 if($('materialValue'))$('materialValue').textContent=Math.round(t*100)+'%';syncSettingsRanges();
}
function renderComposerRefraction(d,images,t){
 const comp=$('composer');if(!comp)return;
 let edge=comp.querySelector(':scope > .glass-refraction-edge'),uri=d.background_mode==='global'?images.global:d.background_mode==='split'?images.main:'';
 if(d.glass_scope==='uniform'||!uri||t>=1||Number(d.glass_refraction)===0){if(edge)edge.hidden=true;return}
 if(!edge){edge=document.createElement('div');edge.className='glass-refraction-edge';edge.setAttribute('aria-hidden','true');comp.prepend(edge)}edge.hidden=false;
 // Same wallpaper source with viewport-relative positioning, restricted to the edge.
 const box=(d.background_mode==='global'?document.body:document.querySelector('#shell>main')).getBoundingClientRect(),rect=comp.getBoundingClientRect();
 const size=wallpaperSizes.get(uri)||[box.width,box.height],factor=d.background_fit==='center'?1:(d.background_fit==='contain'?Math.min:Math.max)(box.width/size[0],box.height/size[1]);
 const w=size[0]*factor,h=size[1]*factor,x=box.left+(box.width-w)*d.background_x/100-rect.left,y=box.top+(box.height-h)*d.background_y/100-rect.top;
 edge.style.backgroundImage=localImage(uri);edge.style.backgroundSize=w+'px '+h+'px';edge.style.backgroundPosition=x+'px '+y+'px';edge.style.opacity=String(.72*Math.max(0,1-t)*Math.min(1,(d.glass_refraction??70)/70));
}
let nativeResizeTimer=null;
window.addEventListener('resize',()=>{if(materialDraft){renderMaterial(materialDraft,materialImages);clearTimeout(nativeResizeTimer);nativeResizeTimer=setTimeout(()=>{if(materialDraft)syncNativeGlass(materialDraft,true)},200)}});
function updateRenderPolicy(focused=document.hasFocus(),hidden=document.hidden){
 const allow=materialDraft?.background_rendering===true;
 document.documentElement.dataset.renderPaused=String(hidden||(!focused&&!allow));
}
window.addEventListener('focus',()=>{updateRenderPolicy(true,document.hidden);if(materialDraft)syncNativeGlass(materialDraft,true);if($('startupVeil')?.classList.contains('startup-done'))playStartupBrand()});
window.addEventListener('blur',()=>updateRenderPolicy(false,document.hidden));
document.addEventListener('visibilitychange',()=>{updateRenderPolicy();if(!document.hidden&&materialDraft)syncNativeGlass(materialDraft,true)});
function updateReasoningGlassTone(strength){
 const root=document.documentElement,comp=$('composer');if(!comp)return;
 const inline=$('effortInline');const grade=Number.isFinite(strength)?strength:Math.max(0,Math.min(1,parseFloat(inline?.style.getPropertyValue('--effort-tone'))||0));
 const darkInk=brandLuminance(getComputedStyle(document.querySelector('#shell>main')).getPropertyValue('--glass-ink').trim()||'#202332')<.5;
 const bg=darkInk?'#F2EEF7':'#27263C',primary=root.dataset.accent||'#6B5BA8',neutral=darkInk?'#34353F':'#E8E7F3';
 const target=brandMix(primary,neutral,.77-.65*grade),color=brandFit(target,bg,darkInk?'#000000':'#FFFFFF');
 comp.style.setProperty('--effort-glass-bg',bg);comp.style.setProperty('--effort-glass-ink',color);
}
function syncPersonalAppearance(ap){
 if(!$('personalAppearance'))return;const next={...AP_DEFAULT,...Object.fromEntries(Object.keys(AP_DEFAULT).filter(k=>k in ap).map(k=>[k,ap[k]])),backgrounds:{...ap.backgrounds}};
 const key=JSON.stringify(next.backgrounds);
 if(materialKey!==key){materialKey=key;window.pywebview?.api.appearance_images().then(images=>{if(materialKey!==key)return;materialSaved=images||{};materialImages={...materialSaved};renderMaterial(materialDraft||next,materialImages)}).catch(()=>{});}
 if(!materialDraft){materialDraft={...next,backgrounds:{...next.backgrounds}};materialImages={...materialSaved};renderAppearanceControls();}
 renderMaterial(materialDraft,materialImages);tryOpticalStartup();
}
function renderAppearanceControls(){
 const d=materialDraft;if(!d)return;
 for(const [id,key] of Object.entries({backgroundMode:'background_mode',backgroundFit:'background_fit',backgroundX:'background_x',backgroundY:'background_y',backgroundShade:'background_shade',materialSlider:'material',glassScope:'glass_scope',opticalProfile:'optical_profile',opticalFps:'optical_target',fontContrast:'font_contrast',glassBlur:'glass_blur',glassRefraction:'glass_refraction',nickname:'nickname'}))$(id).value=d[key];
 const el=$('backgroundSlots');el.replaceChildren();const keys=d.background_mode==='global'?['global','startup']:d.background_mode==='split'?['sidebar','main','startup']:['startup'];
 const names={global:'全局',sidebar:'侧栏',main:'对话区',startup:'启动页'};
 for(const k of keys){const row=document.createElement('div');row.className='appearance-slot';const title=document.createElement('span');title.textContent=names[k]+(d.backgrounds[k]?' · 已选图片':' · 默认');const pick=document.createElement('button');pick.type='button';pick.className='secondary';pick.textContent='选择图片';pick.onclick=()=>{selectedSlot=k;$('backgroundFile').click()};const remove=document.createElement('button');remove.type='button';remove.className='secondary';remove.textContent='移除';remove.disabled=!d.backgrounds[k];remove.onclick=()=>{delete d.backgrounds[k];delete materialImages[k];renderAppearanceControls();renderMaterial(d,materialImages);saveAppearanceDraft()};row.append(title,pick,remove);el.append(row)}
 $('signatureStartup').checked=d.signature_startup;$('signatureSidebar').checked=d.signature_sidebar;$('signatureAnimate').checked=d.signature_animate; $('backgroundRendering').checked=d.background_rendering===true;$('nativeAcrylic').checked=d.native_acrylic===true;$('nativeAcrylic').disabled=d.background_mode!=='default'||document.documentElement.dataset.nativeBackdrop!=='true';renderMaterial(d,materialImages);
}
let appearanceSaveQueue=Promise.resolve();
function appearancePatch(){
 if(!materialDraft||!state.config)return {};
 return Object.fromEntries(Object.entries(materialDraft).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(state.config.appearance[k])));
}
function saveAppearanceDraft(notify=false){
 const snapshot=JSON.parse(JSON.stringify(materialDraft||{}));
 const initialPatch=appearancePatch();
 const status=$('appearanceSaveState');
 if(status&&Object.keys(initialPatch).length)status.textContent=tr('正在保存…','Saving…');
 const job=async()=>{
  const patch=Object.fromEntries(Object.entries(snapshot).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(state.config.appearance[k])));
  if(Object.keys(patch).length){
   const c=await savePrefs({appearance:patch},true,true);
   if(!c){if(status)status.textContent=tr('未保存，请重试','Not saved; retry');return false;}
   const unchanged=JSON.stringify(materialDraft)===JSON.stringify(snapshot);
   if(unchanged){materialDraft=null;materialKey='';syncPersonalAppearance(c.appearance);}
   const h=document.querySelector('.welcome h1');if(h)h.textContent=(c.appearance.nickname?c.appearance.nickname+'，':'')+tr('今天，想把什么变成现实？','What will you bring to life today?');
  }
  if(status)status.textContent=Object.keys(appearancePatch()).length?tr('有未保存的更改','Unsaved changes'):tr('已保存到本机','Saved locally');
  if(notify)showToast(tr('外观已保存','Appearance saved'));
  return true;
 };
 const result=appearanceSaveQueue.then(job,job);
 appearanceSaveQueue=result.catch(()=>false);
 return result;
}
// The close action is also completion of a live-preview edit (e.g. input
// without change). Drain both queues; retry explicit direct appearance writes,
// then commit the latest draft, never a previous snapshot. On failure stay open.
async function flushAppearanceForClose(){
 for(let attempt=0;attempt<4;attempt++){
  await appearanceSaveQueue;
  await preferencesSaveQueue;
  const direct=Object.fromEntries([...pendingDirectAppearance].map(([k,v])=>[k,v.value]));
  if(Object.keys(direct).length&&!await savePrefs({appearance:direct},true))return false;
  if(Object.keys(appearancePatch()).length&&!await saveAppearanceDraft())return false;
  await appearanceSaveQueue;await preferencesSaveQueue;
  if(!pendingDirectAppearance.size&&!Object.keys(appearancePatch()).length)return true;
 }
 return false;
}
function discardAppearanceDraft(){
 if(!materialDraft||!state.config)return;
 const old=state.config.appearance;materialDraft=null;materialKey='';
 syncPersonalAppearance(old);applyBrandAccent(old.accent_color,document.documentElement.dataset.theme==='dark');
 window.pywebview.api.cleanup_appearance_images().catch(()=>{});
}
function bindPersonalAppearance(){
 if(!$('personalAppearance')||$('personalAppearance').dataset.bound)return;$('personalAppearance').dataset.bound='1';
 const preview=$('glassPreview');preview.insertAdjacentHTML('afterbegin','<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><filter id="ryoGlassRefraction"><feTurbulence type="fractalNoise" baseFrequency=".025" numOctaves="1" seed="7" result="noise"/><feDisplacementMap id="ryoDisplacement" in="SourceGraphic" in2="noise" scale="18" xChannelSelector="R" yChannelSelector="G"/></filter></defs></svg>');const edge=document.createElement('div');edge.className='glass-refraction-edge';preview.querySelector('.glass-preview-panel').prepend(edge);
 $('materialSupport').textContent='本地图片与取色，无 API 请求；玻璃预览使用局部矢量折射，低性能环境可保留基本透明效果。';
 for(const [id,key] of Object.entries({backgroundMode:'background_mode',backgroundFit:'background_fit',backgroundX:'background_x',backgroundY:'background_y',backgroundShade:'background_shade',materialSlider:'material',glassScope:'glass_scope',opticalProfile:'optical_profile',opticalFps:'optical_target',fontContrast:'font_contrast',glassBlur:'glass_blur',glassRefraction:'glass_refraction',nickname:'nickname'})){
  const control=$(id);
  const update=()=>{if(!materialDraft)return;const value=control.type==='range'||key==='optical_target'?Number(control.value):control.value;if(materialDraft[key]===value)return;materialDraft[key]=value;if(id==='backgroundMode')renderAppearanceControls();else renderMaterial(materialDraft,materialImages);$('appearanceSaveState').textContent=tr('有未保存的更改','Unsaved changes')};
  control.addEventListener('input',update);
  control.addEventListener('change',()=>{update();saveAppearanceDraft()});
 }
 $('solidDesktop').onclick=()=>{if(materialDraft){Object.assign(materialDraft,{background_mode:'default',material:100});renderAppearanceControls();saveAppearanceDraft()}};
 $('glassDesktop').onclick=()=>{if(materialDraft){Object.assign(materialDraft,{background_mode:'default',material:materialDraft.material>=100?50:materialDraft.material,native_acrylic:false});renderAppearanceControls();saveAppearanceDraft();syncNativeGlass(materialDraft,true)}};
 $('pureDesktop').disabled=document.documentElement.dataset.nativeBackdrop!=='true';
 $('pureDesktop').onclick=()=>{if(materialDraft&&document.documentElement.dataset.nativeBackdrop==='true'){Object.assign(materialDraft,{background_mode:'default',material:0,native_acrylic:false,glass_blur:0,glass_refraction:0,background_shade:0});renderAppearanceControls();saveAppearanceDraft();}};
 $('nativeAcrylic').onchange=()=>{if(materialDraft){materialDraft.native_acrylic=$('nativeAcrylic').checked;renderMaterial(materialDraft,materialImages);saveAppearanceDraft()}};
 $('backgroundRendering').onchange=()=>{if(materialDraft){materialDraft.background_rendering=$('backgroundRendering').checked;syncOpticalMaterial(materialDraft);updateRenderPolicy();saveAppearanceDraft()}};
 async function applyPreset(b64){try{const r=await window.pywebview.api.import_personal_theme(b64);if(r.error)throw Error(r.error);
 if(!materialDraft)return;
 addSignaturePreset(r,r.name);Object.assign(materialDraft,{signature_id:r.id,signature_startup:true,signature_sidebar:true,signature_animate:true,accent_color:r.accent_color});signatureCacheId=r.id;signatureCache=r.signature;signatureFetchId='';
 applyBrandAccent(r.accent_color,document.documentElement.dataset.theme==='dark');renderAppearanceControls();saveAppearanceDraft();
 }catch(e){showToast(String(e),'error')}}
 window.addEventListener('pywebviewready',()=>{window.pywebview.api.personal_theme_available().then(r=>{$('bundledThemeApply').hidden=!r.available}).catch(()=>{})});
 $('bundledThemeApply').onclick=()=>applyPreset(null);
 $('themePresetPick').onclick=()=>$('themePresetFile').click();
 $('themePresetFile').onchange=e=>{const f=e.target.files?.[0];e.target.value='';if(!f||f.size>128*1024)return;const reader=new FileReader();reader.onload=()=>applyPreset(String(reader.result).split(',')[1]);reader.readAsDataURL(f)};
 $('signaturePick').onclick=()=>$('signatureFile').click();
 for(const [id,key] of Object.entries({signatureStartup:'signature_startup',signatureSidebar:'signature_sidebar',signatureAnimate:'signature_animate',signatureFlow:'signature_flow'}))$(id).onchange=()=>{if(materialDraft){materialDraft[key]=$(id).checked;document.documentElement.dataset.brandMotion=String(materialDraft.signature_animate!==false);renderPersonalSignature(materialDraft);saveAppearanceDraft()}};
 $('signatureRemove').onclick=()=>{if(materialDraft){materialDraft.signature_id='';renderPersonalSignature(materialDraft);saveAppearanceDraft()}};
 $('signatureFile').onchange=async e=>{const file=e.target.files?.[0];e.target.value='';if(!file||!materialDraft)return;const svg=/\.svg$/i.test(file.name)||file.type==='image/svg+xml';if(file.size>(svg?128*1024:4*1024*1024)){showToast('Signature file is too large','error');return}
 const reader=new FileReader();reader.onload=async()=>{try{const r=await window.pywebview.api.import_personal_signature(String(reader.result).split(',')[1],svg?'svg':'raster');if(r.error)throw Error(r.error);addSignaturePreset(r,file.name.replace(/\.[^.]+$/,''));renderPersonalSignature(materialDraft);saveAppearanceDraft()}catch(err){showToast(String(err),'error')}};reader.readAsDataURL(file);
 };
 $('backgroundFile').onchange=async e=>{const f=e.target.files?.[0];e.target.value='';if(!f||!materialDraft)return;if(f.size>16*1024*1024){showToast('背景图最大 16 MiB','error');return}const slot=selectedSlot;const reader=new FileReader();reader.onload=async()=>{try{const r=await window.pywebview.api.import_appearance_image(String(reader.result).split(',')[1]);if(r.error)throw Error(r.error);materialDraft.backgrounds[slot]=r.id;materialImages[slot]=r.uri;const palette=$('backgroundPalette');palette.replaceChildren();for(const c of r.palette){const b=document.createElement('button');b.type='button';b.style.backgroundColor=c;b.title='使用推荐色 '+c;b.setAttribute('aria-label',b.title);b.onclick=()=>{materialDraft.accent_color=c;applyBrandAccent(c,document.documentElement.dataset.theme==='dark');saveAppearanceDraft()};palette.append(b)}renderAppearanceControls();saveAppearanceDraft()}catch(err){showToast(String(err),'error')}};reader.readAsDataURL(f)};
 $('appearanceApply').onclick=()=>saveAppearanceDraft(true);
 $('appearanceCancel').onclick=async()=>{await appearanceSaveQueue;discardAppearanceDraft();$('appearanceSaveState').textContent=tr('已保存到本机','Saved locally')};
 $('appearanceReset').onclick=()=>{materialDraft={...AP_DEFAULT,signature_presets:materialDraft?.signature_presets||[],backgrounds:{},accent_color:'#6B5BA8'};materialImages={};renderAppearanceControls();applyBrandAccent('#6B5BA8',document.documentElement.dataset.theme==='dark')};
}

function syncSettingsRanges(){
 for(const input of document.querySelectorAll('#settingsView input[type="range"]')){
   const min=Number(input.min||0),max=Number(input.max||100);
   const ratio=Math.max(0,Math.min(1,(Number(input.value)-min)/Math.max(1,max-min)));
   input.style.setProperty('--range-progress',ratio*100+'%');
 }
}
document.addEventListener('input',e=>{if(e.target.matches('#settingsView input[type="range"]'))syncSettingsRanges()});
syncSettingsRanges();
