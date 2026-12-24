// File categories and local video sampling share only the normal image consent path.
const videoExts=['.mp4','.webm','.mov','.m4v'];
function closeAttachmentMenu(focus=false){
  $('attachmentCategories').hidden=true;
  $('attach').setAttribute('aria-expanded','false');
  if(focus)$('attach').focus({preventScroll:true});
}
function openAttachmentCategories(){
  const el=$('attachmentCategories'),picker=$('attachmentPicker'),trigger=$('attach');
  if(!el.hidden){closeAttachmentMenu(true);return}
  const extensions=(picker.dataset.all||picker.accept).split(',').filter(Boolean);
  const all=[...new Set([...extensions,...videoExts])];
  picker.dataset.all=all.join(',');
  const text=all.filter(s=>!['.pdf','.docx','.xlsx','.png','.jpeg','.jpg','.webp',...videoExts].includes(s));
  const categories=[
    [tr('文档','Documents'),'.pdf,.docx,.txt,.md'],
    [tr('表格','Spreadsheets'),'.xlsx,.csv,.tsv'],
    [tr('图片','Images'),'.png,.jpeg,.jpg,.webp'],
    [tr('代码与文本','Code and text'),text.join(',')],
    [tr('视频关键帧','Video frames'),videoExts.join(',')],
    [tr('全部支持文件','All supported files'),picker.dataset.all]
  ];
  el.replaceChildren();
  for(const [label,accept] of categories){
    const button=mk('button',null,label);
    button.type='button';button.setAttribute('role','menuitem');
    button.onclick=()=>{closeAttachmentMenu(true);picker.accept=accept;picker.click()};
    el.append(button);
  }
  el.onkeydown=e=>{
    const items=[...el.children],n=items.indexOf(document.activeElement);
    const next={ArrowDown:(n+1)%items.length,ArrowUp:(n+items.length-1)%items.length,Home:0,End:items.length-1};
    if(e.key==='Tab'){closeAttachmentMenu();return}
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeAttachmentMenu(true);return}
    if(Object.hasOwn(next,e.key)){e.preventDefault();e.stopPropagation();items[next[e.key]].focus()}
  };
  document.body.append(el);
  el.hidden=false;
  trigger.setAttribute('aria-haspopup','menu');trigger.setAttribute('aria-controls',el.id);trigger.setAttribute('aria-expanded','true');
  const rect=trigger.getBoundingClientRect(),up=rect.top>innerHeight-rect.bottom;
  const space=up?rect.top:innerHeight-rect.bottom;
  el.style.maxHeight=Math.max(52,space-18)+'px';
  el.style.left=Math.max(8,Math.min(innerWidth-el.offsetWidth-8,rect.left-4))+'px';
  el.style.top=(up?Math.max(8,rect.top-el.offsetHeight-7):rect.bottom+7)+'px';
  el.firstElementChild.focus({preventScroll:true});
}
document.addEventListener('click',e=>{
  const el=$('attachmentCategories');
  if(el&&!el.hidden&&!el.contains(e.target)&&!$('attach').contains(e.target))closeAttachmentMenu();
});
window.addEventListener('resize',()=>{if(!$('attachmentCategories').hidden)closeAttachmentMenu(true)});

let mediaBusy=false, mediaJob=null;
function cancelMedia(){
  if(!mediaJob)return;
  mediaJob.controller.abort();
  renderAttachments();
}
function mediaStale(job){
  return mediaJob!==job||job.controller.signal.aborted||job.cid!==state.conversation?.id||
    contextId()!==job.scope||terminal||state.running||!state.ready;
}
function waitForFrame(video,name,signal,action){
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>finish(Error(tr('视频解码超时','Video decode timed out'))),15000);
    const ok=()=>finish(),bad=()=>finish(Error(tr('本机无法解码该视频，文件可能已损坏','The video is damaged or its codec is unavailable')));
    const stop=()=>finish(Error('cancelled'));
    function finish(error){
      clearTimeout(timer);
      video.removeEventListener(name,ok);video.removeEventListener('error',bad);
      signal.removeEventListener('abort',stop);
      if(error)reject(error);else resolve();
    }
    if(signal.aborted){stop();return}
    signal.addEventListener('abort',stop,{once:true});
    video.addEventListener(name,ok,{once:true});video.addEventListener('error',bad,{once:true});
    try{if(action)action()}catch(err){finish(err)}
  });
}
async function sampleLocalVideo(file,job){
  const v=document.createElement('video'),url=URL.createObjectURL(file);
  const signal=job.controller.signal;
  v.muted=true;v.preload='metadata';
  try{
    await waitForFrame(v,'loadedmetadata',signal,()=>{v.src=url});
    if(!v.videoWidth||!v.videoHeight||v.videoWidth*v.videoHeight>12000000){
      throw Error(tr('视频像素过多或尺寸无效，请先缩小至 1200 万像素以内','Resize the video to at most 12 megapixels'));
    }
    if(v.duration===Infinity)await waitForFrame(v,'seeked',signal,()=>{v.currentTime=301});
    if(!Number.isFinite(v.duration)||v.duration<=0||v.duration>300)throw Error(tr('请选择不超过 5 分钟的有效视频','Choose a valid video up to 5 minutes'));
    const canvas=document.createElement('canvas'),scale=Math.min(1,960/Math.max(v.videoWidth,v.videoHeight));
    canvas.width=Math.max(1,Math.round(v.videoWidth*scale));canvas.height=Math.max(1,Math.round(v.videoHeight*scale));
    const ctx=canvas.getContext('2d'),frames=[];
    for(const fraction of [.12,.50,.88]){
      if(mediaStale(job))throw Error('cancelled');
      const time=v.duration*fraction;
      await waitForFrame(v,'seeked',signal,()=>{v.currentTime=time});
      if(mediaStale(job))throw Error('cancelled');
      ctx.drawImage(v,0,0,canvas.width,canvas.height);
      const blob=await new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>finish(null),10000);
        function finish(result){clearTimeout(timer);signal.removeEventListener('abort',stop);resolve(result)}
        const stop=()=>finish(null);
        signal.addEventListener('abort',stop,{once:true});
        try{canvas.toBlob(finish,'image/jpeg',.88)}catch(e){clearTimeout(timer);signal.removeEventListener('abort',stop);reject(e)}
      });
      if(!blob)throw Error(tr('无法提取视频帧','Frame extraction failed'));
      frames.push(new File([blob],file.name.replace(/\.[^.]+$/,'').slice(0,120)+'-frame-'+time.toFixed(2)+'s.jpg',{type:'image/jpeg'}));
      job.frames=frames.length;
      renderAttachments();
    }
    return frames;
  }finally{
    v.removeAttribute('src');v.load();URL.revokeObjectURL(url);
  }
}
async function chooseMediaFiles(files){
  if(mediaBusy||attachmentBusy||state.running||terminal||!state.ready||!state.workspace)return;
  const video=f=>videoExts.some(ext=>f.name.toLowerCase().endsWith(ext));
  const plain=files.filter(f=>!video(f)),videos=files.filter(video);
  if(!videos.length)return addAttachmentFiles(plain);
  if(videos.length!==1){showToast(tr('一次只能选一个视频','Select one video per batch'),'error');return}
  if(activeAttachments().length+plain.length+3>5){
    showToast(tr('视频需要三个附件位置，请减少文件后重选','Video requires three free attachment slots'),'error');return;
  }
  const file=videos[0];
  if(!file.size||file.size>50*1024*1024){showToast(tr('视频为空或大于 50 MiB','Video is empty or exceeds 50 MiB'),'error');return}
  if(!state.conversation)state.conversation=newDraft(state.workspace);
  const cid=state.conversation.id,scope=contextId();
  if(scope!==contextId()||cid!==state.conversation?.id||attachmentBusy||mediaBusy||state.running||terminal)return;
  const job=mediaJob={controller:new AbortController(),scope,cid,frames:0,samples:new Set()};
  mediaBusy=true;renderAttachments();
  try{
    const provider=currentProvider();
    const caps=provider&&provider.kind!=='chatgpt_plan'&&provider.selected_model&&
      await window.pywebview.api.provider_capabilities(provider.id,provider.selected_model);
    if(mediaStale(job))return;
    if(!caps?.capabilities?.vision?.supported){
      throw Error(tr('当前模型未确认图片输入能力，请先选择视觉模型','Select a model with verified image input first'));
    }
    const frames=await sampleLocalVideo(file,job);
    if(mediaStale(job))return;
    job.samples=new Set(frames);
    const staged=await addAttachmentFiles([...plain,...frames],job);
    if(staged&&!mediaStale(job))showToast(tr('已加入 3 张静态采样帧。不会发送完整视频或音频。','Added 3 sampled frames. Video and audio stay local.'));
  }catch(err){if(!mediaStale(job))showToast(err.message||String(err),'error',6000)}
  finally{
    if(mediaJob===job){mediaJob=null;mediaBusy=false;renderAttachments()}
  }
}
