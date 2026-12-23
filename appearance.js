// Local appearance draft, explicitly applied; no model requests.
let materialDraft=null, materialImages={}, materialSaved={}, materialKey='', selectedSlot='global';const wallpaperLumas=new Map(),wallpaperSizes=new Map();
const AP_DEFAULT={background_mode:'default',backgrounds:{},material:100,background_shade:25,glass_blur:50,glass_refraction:70,background_rendering:false,background_fit:'cover',background_x:50,background_y:50,nickname:''};
function animateSidebarWordmark(){if(matchMedia('(prefers-reduced-motion: reduce)').matches||document.documentElement.dataset.renderPaused==='true')return;document.querySelectorAll('#sidebar .brand svg path').forEach((p,i)=>{const n=p.getTotalLength();p.animate([{strokeDasharray:n+' '+n,strokeDashoffset:n},{strokeDasharray:n+' '+n,strokeDashoffset:0}],{duration:360,delay:i*65,easing:'ease-out',fill:'none'})})}
function localImage(uri){return /^data:image\/jpeg;base64,[a-z0-9+/=]+$/i.test(uri||'')?'url("'+uri+'")':'none'}
function contrastWallpaper(d,images,t){
 const root=document.documentElement,main=document.querySelector('#shell>main'),side=$('sidebar'),title=$('titlebar');
 const set=(el,uri,glass)=>{if(!el)return;let l=uri?(wallpaperLumas.get(uri)??.20):.8;
 l=l*(1-d.background_shade/100);
 const dark=l<.48,ink=dark?'#FFFFFF':'#202332',shadow=dark?'#000A':'#FFFFFFB3';
 el.style.setProperty('--wall-ink',ink);el.style.setProperty('--wall-shadow',shadow);
 const seed=document.documentElement.dataset.accent||'#6B5BA8';el.style.setProperty('--wall-logo',brandFit(seed,dark?'#252432':'#F9F7FA',dark?'#FFFFFF':'#000000'));
 if(glass){const surface=document.documentElement.dataset.theme==='dark'?.06:.94,blend=l*(1-t)+surface*t;const gi=blend>.46?'#252431':'#FFFFFF';el.style.setProperty('--glass-ink',gi);el.style.setProperty('--glass-muted',blend>.46?'#555766':'#E9EAF3');el.style.setProperty('--glass-shadow',blend>.46?'transparent':'#0005');
 if(el===side){el.style.setProperty('--wall-ink',gi);el.style.setProperty('--wall-shadow',blend>.46?'transparent':'#0008');const channel=Math.round(blend*255).toString(16).padStart(2,'0'),bg='#'+channel.repeat(3);el.style.setProperty('--wall-logo',brandFit(seed,bg,blend>.46?'#000000':'#FFFFFF'))}
 }
 if(uri&&!wallpaperLumas.has(uri)){if(wallpaperLumas.size>=12){const oldest=wallpaperLumas.keys().next().value;wallpaperLumas.delete(oldest);wallpaperSizes.delete(oldest)}wallpaperLumas.set(uri,.2);const im=new Image();im.onload=()=>{try{wallpaperSizes.set(uri,[im.naturalWidth,im.naturalHeight]);const c=document.createElement('canvas');c.width=c.height=16;const ctx=c.getContext('2d');ctx.drawImage(im,0,0,16,16);const px=ctx.getImageData(0,0,16,16).data;let sum=0;for(let i=0;i<px.length;i+=4)sum+=(px[i]*.2126+px[i+1]*.7152+px[i+2]*.0722)/255;wallpaperLumas.set(uri,sum/(px.length/4));if(materialDraft)renderMaterial(materialDraft,materialImages)}catch(e){}};im.src=uri;}
 };
 if(d.background_mode==='global'){set(main,images.global,true);set(side,images.global,true);set(title,images.global,true)}else if(d.background_mode==='split'){set(main,images.main,true);set(side,images.sidebar,true);set(title,images.main,true)}else{set(main,'',true);set(side,'',false);set(title,'',true)}
}
function renderMaterial(d,images){
 const root=document.documentElement, t=Math.max(0,Math.min(100,Number(d.material)))/100;
 root.dataset.wallpaper=d.background_mode;root.style.setProperty('--material-alpha',t);contrastWallpaper(d,images,t);
 const baseBlur=Math.max(0,18*(1-Math.abs(2*t-1))),blur=Math.max(0,Math.min(100,Number(d.glass_blur??50))),maxBlur=24*Math.min(1,2*(1-t));const radius=blur<=50?baseBlur*blur/50:baseBlur+(Math.max(baseBlur,maxBlur)-baseBlur)*(blur-50)/50;root.style.setProperty('--material-blur',radius.toFixed(2)+'px');
 root.dataset.solidMaterial=String(t===1);
 root.style.setProperty('--glass-edge-feather',(6*(1-t)).toFixed(2)+'px');
 root.style.setProperty('--glass-tint-strength',(.78+.22*t).toFixed(3));
 root.style.setProperty('--glass-tint-highlight',(.28*(1-t)).toFixed(3));
 root.style.setProperty('--glass-inner-light',(.22*(1-t)).toFixed(3));
 root.style.setProperty('--glass-shadow-radius',(12+16*(1-Math.abs(2*t-1))).toFixed(1)+'px');
 root.style.setProperty('--glass-shadow-strength',(.08+.045*t).toFixed(3));
root.style.setProperty('--material-highlight',Math.max(0,1-t*2));
 root.style.setProperty('--wall-position',d.background_x+'% '+d.background_y+'%');root.style.setProperty('--wall-size',d.background_fit==='center'?'auto':d.background_fit);root.style.setProperty('--wall-shade',d.background_shade/100);
 for(const k of ['global','sidebar','main','startup'])root.style.setProperty('--wall-'+k,localImage(images[k]));
 const el=$('glassPreview');if(el){const bg=images.global||images.main||images.sidebar||images.startup;el.style.backgroundImage=bg?localImage(bg):'';const edge=el.querySelector('.glass-refraction-edge');if(edge){edge.style.backgroundImage=bg?localImage(bg):'linear-gradient(135deg,#6b5ba8,#bfd7e4 40%,#e8bba7)';edge.style.backgroundSize='cover';edge.style.backgroundPosition='center';}}
 renderComposerRefraction(d,images,t);updateReasoningGlassTone();updateRenderPolicy();
 const f=$('ryoDisplacement');if(f)f.setAttribute('scale',String(18*Math.max(0,1-t*2)*Math.max(0,Math.min(100,Number(d.glass_refraction??70)))/70));
 if($('materialValue'))$('materialValue').textContent=Math.round(t*100)+'%';
}
function renderComposerRefraction(d,images,t){
 const comp=$('composer');if(!comp)return;
 let edge=comp.querySelector(':scope > .glass-refraction-edge'),uri=d.background_mode==='global'?images.global:d.background_mode==='split'?images.main:'';
 if(!uri||t>=.5){if(edge)edge.hidden=true;return}
 if(!edge){edge=document.createElement('div');edge.className='glass-refraction-edge';edge.setAttribute('aria-hidden','true');comp.prepend(edge)}edge.hidden=false;
 // Same wallpaper source with viewport-relative positioning, restricted to the edge.
 const box=(d.background_mode==='global'?document.body:document.querySelector('#shell>main')).getBoundingClientRect(),rect=comp.getBoundingClientRect();
 const size=wallpaperSizes.get(uri)||[box.width,box.height],factor=d.background_fit==='center'?1:(d.background_fit==='contain'?Math.min:Math.max)(box.width/size[0],box.height/size[1]);
 const w=size[0]*factor,h=size[1]*factor,x=box.left+(box.width-w)*d.background_x/100-rect.left,y=box.top+(box.height-h)*d.background_y/100-rect.top;
 edge.style.backgroundImage=localImage(uri);edge.style.backgroundSize=w+'px '+h+'px';edge.style.backgroundPosition=x+'px '+y+'px';edge.style.opacity=String(.72*Math.max(0,1-t*2)*Math.min(1,(d.glass_refraction??70)/70));
}
window.addEventListener('resize',()=>{if(materialDraft)renderMaterial(materialDraft,materialImages)});
function updateRenderPolicy(focused=document.hasFocus(),hidden=document.hidden){
 const allow=materialDraft?.background_rendering===true;
 document.documentElement.dataset.renderPaused=String(hidden||(!focused&&!allow));
}
window.addEventListener('focus',()=>updateRenderPolicy(true,document.hidden));
window.addEventListener('blur',()=>updateRenderPolicy(false,document.hidden));
document.addEventListener('visibilitychange',()=>updateRenderPolicy());
function updateReasoningGlassTone(strength){
 const root=document.documentElement,comp=$('composer');if(!comp)return;
 const inline=$('effortInline');const grade=Number.isFinite(strength)?strength:Math.max(0,Math.min(1,parseFloat(inline?.style.getPropertyValue('--effort-tone'))||0));
 const darkInk=getComputedStyle(document.querySelector('#shell>main')).getPropertyValue('--glass-ink').trim()!=='#FFFFFF';
 const bg=darkInk?'#F2EEF7':'#27263C',primary=root.dataset.accent||'#6B5BA8',neutral=darkInk?'#34353F':'#E8E7F3';
 const target=brandMix(primary,neutral,.77-.65*grade),color=brandFit(target,bg,darkInk?'#000000':'#FFFFFF');
 comp.style.setProperty('--effort-glass-bg',bg);comp.style.setProperty('--effort-glass-ink',color);
}
function syncPersonalAppearance(ap){
 if(!$('personalAppearance'))return;const next={...AP_DEFAULT,...Object.fromEntries(Object.keys(AP_DEFAULT).filter(k=>k in ap).map(k=>[k,ap[k]])),backgrounds:{...ap.backgrounds}};
 const key=JSON.stringify(next.backgrounds);
 if(materialKey!==key){materialKey=key;window.pywebview?.api.appearance_images().then(images=>{if(materialKey!==key)return;materialSaved=images||{};materialImages={...materialSaved};renderMaterial(materialDraft||next,materialImages)}).catch(()=>{});}
 if(!materialDraft){materialDraft={...next,backgrounds:{...next.backgrounds}};materialImages={...materialSaved};renderAppearanceControls();}
 renderMaterial(materialDraft,materialImages);
}
function renderAppearanceControls(){
 const d=materialDraft;if(!d)return;
 for(const [id,key] of Object.entries({backgroundMode:'background_mode',backgroundFit:'background_fit',backgroundX:'background_x',backgroundY:'background_y',backgroundShade:'background_shade',materialSlider:'material',glassBlur:'glass_blur',glassRefraction:'glass_refraction',nickname:'nickname'}))$(id).value=d[key];
 const el=$('backgroundSlots');el.replaceChildren();const keys=d.background_mode==='global'?['global','startup']:d.background_mode==='split'?['sidebar','main','startup']:['startup'];
 const names={global:'全局',sidebar:'侧栏',main:'对话区',startup:'启动页'};
 for(const k of keys){const row=document.createElement('div');row.className='appearance-slot';const title=document.createElement('span');title.textContent=names[k]+(d.backgrounds[k]?' · 已选图片':' · 默认');const pick=document.createElement('button');pick.type='button';pick.className='secondary';pick.textContent='选择图片';pick.onclick=()=>{selectedSlot=k;$('backgroundFile').click()};const remove=document.createElement('button');remove.type='button';remove.className='secondary';remove.textContent='移除';remove.disabled=!d.backgrounds[k];remove.onclick=()=>{delete d.backgrounds[k];delete materialImages[k];renderAppearanceControls();renderMaterial(d,materialImages)};row.append(title,pick,remove);el.append(row)}
 $('backgroundRendering').checked=d.background_rendering===true;renderMaterial(d,materialImages);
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
 for(const [id,key] of Object.entries({backgroundMode:'background_mode',backgroundFit:'background_fit',backgroundX:'background_x',backgroundY:'background_y',backgroundShade:'background_shade',materialSlider:'material',glassBlur:'glass_blur',glassRefraction:'glass_refraction',nickname:'nickname'}))$(id).addEventListener('input',()=>{if(!materialDraft)return;materialDraft[key]=$(id).type==='range'?Number($(id).value):$(id).value;if(id==='backgroundMode')renderAppearanceControls();else renderMaterial(materialDraft,materialImages)});
 $('backgroundRendering').onchange=()=>{if(materialDraft){materialDraft.background_rendering=$('backgroundRendering').checked;updateRenderPolicy()}};
 $('backgroundFile').onchange=async e=>{const f=e.target.files?.[0];e.target.value='';if(!f||!materialDraft)return;if(f.size>16*1024*1024){showToast('背景图最大 16 MiB','error');return}const slot=selectedSlot;const reader=new FileReader();reader.onload=async()=>{try{const r=await window.pywebview.api.import_appearance_image(String(reader.result).split(',')[1]);if(r.error)throw Error(r.error);materialDraft.backgrounds[slot]=r.id;materialImages[slot]=r.uri;const palette=$('backgroundPalette');palette.replaceChildren();for(const c of r.palette){const b=document.createElement('button');b.type='button';b.style.backgroundColor=c;b.title='使用推荐色 '+c;b.setAttribute('aria-label',b.title);b.onclick=()=>{materialDraft.accent_color=c;applyBrandAccent(c,document.documentElement.dataset.theme==='dark')};palette.append(b)}renderAppearanceControls()}catch(err){showToast(String(err),'error')}};reader.readAsDataURL(f)};
 $('appearanceApply').onclick=async()=>{if(!materialDraft)return;const c=await savePrefs({appearance:materialDraft},true);if(c){materialDraft=null;materialKey='';syncPersonalAppearance(c.appearance);await window.pywebview.api.cleanup_appearance_images();const h=document.querySelector('.welcome h1');if(h)h.textContent=(c.appearance.nickname?c.appearance.nickname+'，':'')+tr('今天，想把什么变成现实？','What will you bring to life today?');showToast('外观已保存')}};
 $('appearanceCancel').onclick=()=>{materialDraft=null;materialKey='';syncPersonalAppearance(state.config.appearance);applyBrandAccent(state.config.appearance.accent_color,document.documentElement.dataset.theme==='dark');window.pywebview.api.cleanup_appearance_images();};
 $('appearanceReset').onclick=()=>{materialDraft={...AP_DEFAULT,backgrounds:{},accent_color:'#6B5BA8'};materialImages={};renderAppearanceControls();applyBrandAccent('#6B5BA8',document.documentElement.dataset.theme==='dark')};
}
function openAttachmentCategories(){
 const el=$('attachmentCategories'),picker=$('attachmentPicker');if(!el.hidden){el.hidden=true;return;}const all=picker.dataset.all||picker.accept;picker.dataset.all=all;el.replaceChildren();
 const categories=[['文档','.pdf,.docx,.txt,.md'],['表格','.xlsx,.csv,.tsv'],['图片','.png,.jpeg,.jpg,.webp'],['代码与文本',all.split(',').filter(v=>!['.pdf','.docx','.xlsx','.png','.jpeg','.jpg','.webp'].includes(v)).join(',')],['视频关键帧','.mp4,.webm,.mov,.m4v'],['全部支持文件',all]];
 for(const [label,accept] of categories){const b=document.createElement('button');b.type='button';b.setAttribute('role','menuitem');b.textContent=label;b.onclick=()=>{el.hidden=true;if(!accept){showToast('尚未接入可验证的视频解析运行时','error');return}picker.accept=accept;picker.click()};el.append(b)}el.hidden=false;el.firstElementChild.focus();
}
document.addEventListener('click',e=>{const el=$('attachmentCategories');if(el&&!el.hidden&&!el.contains(e.target)&&!$('attach').contains(e.target))el.hidden=true});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('attachmentCategories')&&!$('attachmentCategories').hidden){$('attachmentCategories').hidden=true;$('attach').focus()}});

// Browser decodes chosen video locally. Only timestamped still frames go through
// the existing attachment/vision permission path, never the video itself.
let mediaBusy=false,mediaGeneration=0;
function cancelMedia(){mediaGeneration++;mediaBusy=false;renderAttachments();}
async function chooseMediaFiles(files){
 if(mediaBusy){showToast('正在提取视频帧，请稍候','error');return}
 const plain=files.filter(f=>!/\.(mp4|mov|webm|m4v)$/i.test(f.name)),videos=files.filter(f=>/\.(mp4|mov|webm|m4v)$/i.test(f.name));
 if(plain.length)await addAttachmentFiles(plain);
 if(!videos.length)return;
 if(videos.length!==1){showToast('每次仅提取一个视频','error');return}
 const provider=currentProvider();if(!provider||provider.kind==='chatgpt_plan'){showToast('当前模型未开放图片输入','error');return}const capabilities=await window.pywebview.api.provider_capabilities(provider.id,provider.selected_model);if(!capabilities.capabilities?.vision?.supported){showToast('当前模型未确认图片输入能力','error');return}
 const f=videos[0];if(f.size>50*1024*1024){showToast('视频上限 50 MiB，请先剪辑','error');return}
 const generation=++mediaGeneration,cid=state.conversation?.id;mediaBusy=true;const v=document.createElement('video');v.muted=true;v.preload='metadata';const url=URL.createObjectURL(f);v.src=url;
 $('cancelReading').hidden=false;const cancel=$('cancelReading');const listener=()=>cancelMedia();cancel.addEventListener('click',listener);
 function event(name,action){return new Promise((resolve,reject)=>{let timer=setTimeout(()=>done(new Error('视频解码超时')),15000);function done(err){clearTimeout(timer);v.removeEventListener(name,ok);v.removeEventListener('error',bad);if(err)reject(err);else resolve()}function ok(){done()}function bad(){done(new Error('本地 WebView 不支持该视频编码'))}v.addEventListener(name,ok,{once:true});v.addEventListener('error',bad,{once:true});if(action)action()})}
 try{
 if(v.readyState<1)await event('loadedmetadata');
 if(v.duration===Infinity){try{await event('seeked',()=>{v.currentTime=301})}catch(e){throw Error('视频时长无法读取，请转为标准 MP4 或 WebM')}}
 if(!Number.isFinite(v.duration)||v.duration<=0||v.duration>300||!v.videoWidth||!v.videoHeight)throw Error('请选最长 5 分钟的有效视频');
 const canvas=document.createElement('canvas'),scale=Math.min(1,960/Math.max(v.videoWidth,v.videoHeight));canvas.width=Math.max(1,Math.round(v.videoWidth*scale));canvas.height=Math.max(1,Math.round(v.videoHeight*scale));const ctx=canvas.getContext('2d');const frames=[];
 for(const fraction of [.12,.50,.88]){if(generation!==mediaGeneration)return;const time=v.duration*fraction;await event('seeked',()=>{v.currentTime=time});if(generation!==mediaGeneration)return;ctx.drawImage(v,0,0,canvas.width,canvas.height);const blob=await new Promise(r=>canvas.toBlob(r,'image/jpeg',.82));if(!blob)throw Error('关键帧提取失败');frames.push(new File([blob],f.name.replace(/\.[^.]+$/,'').slice(0,120)+'-frame-'+time.toFixed(1)+'s.jpg',{type:'image/jpeg'}))}
 if(generation!==mediaGeneration||state.conversation?.id!==cid)return;
 await addAttachmentFiles(frames);showToast('已提取 3 张视频静态采样帧；无音频或完整视频分析，仅在支持图片的模型上发送');
 }catch(err){if(generation===mediaGeneration)showToast(String(err),'error',6000)}finally{URL.revokeObjectURL(url);v.removeAttribute('src');v.load();cancel.removeEventListener('click',listener);if(generation===mediaGeneration){mediaBusy=false;renderAttachments()}}
}
