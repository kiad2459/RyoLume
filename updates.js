// Update checks never use the model API and never auto-install.
Object.assign(I18N_EN,{'软件更新':'Software update','检查更新':'Check for updates','发布页':'Release page','下载更新':'Download update','打开安装包位置':'Open installer folder'});
let updateState=null,updateBusy=false,downloadBusy=false,downloadedVersion=null;
function renderReleaseNotice(){
  const info=state.boot?.release_notice;
  const english=document.documentElement.lang.startsWith('en');
  $('releaseNoticeTitle').textContent=tr('版本更新公告','What’s new');
  $('releaseNoticeVersion').textContent=info?"RyoLume "+info.version:"";
  $('releaseNoticeClose').textContent=tr('知道了','Got it');
  $('releaseNoticeDismiss').textContent=tr('本版本不再提醒','Do not remind for this version');
  const rows=info?((info.notes||{})[english?"en":"zh-CN"]||[tr('你正在使用新版本，可在发布页查看具体更新信息。','You are using a new version. See the release page for details.')]):[];
  const list=clear($('releaseNoticeNotes'));for(const row of rows)list.append(mk('li',null,row));
}
function showReleaseNotice(){
  const info=state.boot?.release_notice,d=$('releaseNoticeDialog');
  renderReleaseNotice();
  if(!state.ready||!info||info.version!==state.boot.app_version||state.config?.dismissed_release_notice===info.version||d.open)return false;
  d.showModal();return true;
}
$('releaseNoticeClose').onclick=()=>$('releaseNoticeDialog').close();
$('releaseNoticeDismiss').onclick=async()=>{
  const b=$('releaseNoticeDismiss');if(b.disabled)return;b.disabled=true;
  try{
    const r=await window.pywebview.api.dismiss_release_notice();
    if(!r.ok)throw Error();
    state.config.dismissed_release_notice=r.version;
    $('releaseNoticeDialog').close();
  }catch{showToast(tr('无法保存提示偏好','Could not save announcement preference'),'error')}
  finally{b.disabled=false}
};
function selectedUpdateChannel(){return state.config?.update_channel==="beta"?"beta":"stable"}
async function changeUpdateChannel(channel){
  if(updateBusy||downloadBusy||channel===selectedUpdateChannel())return;
  updateBusy=true;renderUpdate();
  let changed=false;
  try{
    const r=await window.pywebview.api.set_update_channel(channel);
    if(!r.ok)throw Error(r.error||"Save failed");
    state.config.update_channel=r.channel;updateState=null;downloadedVersion=null;changed=true;
  }catch{showToast(tr('无法保存更新渠道','Could not save the update channel'),'error');}
  finally{updateBusy=false;renderUpdate();}
  if(changed)await checkUpdates(false);
}
$('updateStable').onclick=()=>changeUpdateChannel("stable");
$('updateBeta').onclick=()=>changeUpdateChannel("beta");
function renderUpdate(){
  const channel=selectedUpdateChannel();
  const s=updateState?.channel&&updateState.channel!==channel?{}:(updateState||{});const available=s.status==='available';
  const lanes=updateState?.channels||{};
  for(const [id,key,text] of [['updateStable','stable',tr('正式版','Stable')],['updateBeta','beta',tr('测试版','Beta')]]){
    const b=$(id),lane=lanes[key];
    b.textContent=text+(lane?.status==='available'?' · '+lane.version:lane?.status==='current'?tr(' · 无新版',' · Current'):'');
    b.disabled=updateBusy||downloadBusy;b.setAttribute('aria-pressed',String(channel===key));
  }
  $('updateChannelHint').textContent=channel==="beta"?tr('选中测试版下载；实验功能可能不稳定。正式版仍单独显示。','Beta selected for download; experiments may be unstable. Stable updates remain separate.'):tr('正式版优先。测试版单独显示，不会强制切换或自动降级。','Stable selected; beta is shown separately. No forced switching or automatic downgrade.');
  const btn=$('updateBtn');
  const stableAvailable=lanes.stable?.status==='available',betaAvailable=lanes.beta?.status==='available';
  btn.classList.toggle('has-update',!!(stableAvailable||betaAvailable));$('updateDot').hidden=!stableAvailable;$('updateBetaDot').hidden=!betaAvailable;
  const badges=[];
  if(stableAvailable)badges.push(tr('正式版更新','Stable update')+' · '+lanes.stable.version);
  if(betaAvailable)badges.push(tr('Beta 版更新','Beta update')+' · '+lanes.beta.version);
  btn.title=badges.length?badges.join(' / '):tr('检查更新','Check for updates');
  btn.setAttribute('aria-label',btn.title);
  $('updateTitle').textContent=tr('软件更新','Software update');
  if(!downloadBusy){
    $('updateStatus').textContent=updateBusy?tr('正在检查更新…','Checking for updates…'):
      available?tr('发现新版本 ','New version ')+s.version+(s.prerelease?tr('（测试版）',' (beta)'):''):
      s.status==='current'?tr('所选渠道没有更高版本','No newer release in this channel'):
      s.reason==='rate_limit'?tr('GitHub 暂时限制了更新检查，稍后再试。','GitHub has limited update checks. Try later.'):
      s.status==='error'?tr('暂时无法连接 GitHub，请稍后重试。','GitHub is unavailable. Try again later.'):tr('正在准备检查','Ready to check');
  }
  const notes=$('updateNotes');notes.textContent=available?s.notes||'':'';notes.hidden=!available||!notes.textContent;
  $('updateDownload').hidden=!available||!s.asset?.sha256||downloadedVersion===s.version;
  $('updateDownload').disabled=downloadBusy||updateBusy;
  $('updateCancel').hidden=!downloadBusy;
  $('updateCancel').textContent=tr('取消下载','Cancel download');
  $('updateFolder').hidden=!available||downloadedVersion!==s.version;
  $('updateCheck').disabled=updateBusy||downloadBusy;
  $('updateHint').textContent=available?(s.asset?(s.asset.sha256?tr('校验成功后保存 MSI；请退出旧版再手动安装。','The verified MSI will be saved. Exit the old app before installing.') :tr('此安装包暂无 SHA-256 校验信息，请从官方发布页获取。','No SHA-256 digest is available; use the official release page.')):tr('源码已发布，安装包尚未就绪。','The release exists, but its installer is not available.')):'';
}
async function checkUpdates(force=false){
  if(updateBusy||downloadBusy)return;
  updateBusy=true;renderUpdate();
  try{updateState=await window.pywebview.api.check_updates(force);}
  catch{updateState={status:'error'};}
  finally{updateBusy=false;renderUpdate();}
}
$('updateBtn').onclick=()=>{const d=$('updateDialog');if(!d.open)d.showModal();renderUpdate();if(!updateState)checkUpdates(false);};
$('updateClose').onclick=()=>$('updateDialog').close();
$('updateCheck').onclick=()=>checkUpdates(true);
$('updatePage').onclick=async()=>{try{await window.pywebview.api.open_update_page();}catch{showToast(tr('无法打开发布页','Could not open release page'),'error')}};
$('updateFolder').onclick=async()=>{try{const r=await window.pywebview.api.open_update_folder();if(!r.ok)throw Error();}catch{showToast(tr('无法打开安装包位置','Could not open installer folder'),'error')}};
$('updateCancel').onclick=async()=>{
  if(downloadBusy && (await window.pywebview.api.cancel_update()).ok)
    $('updateStatus').textContent=tr('正在取消下载…','Cancelling download…');
};
$('updateDownload').onclick=async()=>{
  if(downloadBusy||!updateState?.asset?.sha256)return;
  downloadBusy=true;renderUpdate();$('updateStatus').textContent=tr('正在下载并校验更新…','Downloading and verifying…');
  try{const r=await window.pywebview.api.download_update(updateState.version);
    if(!r.ok){if(r.error==='Download cancelled.'){showToast(tr('已取消下载','Download cancelled'));return;}showToast(tr('下载失败：','Download failed: ')+r.error,'error');return;}
    downloadedVersion=updateState.version;showToast(tr('安装包已下载并通过 SHA-256 校验','Installer downloaded and SHA-256 verified'));
  }catch{showToast(tr('下载失败，请稍后重试。','Download failed. Try again later.'),'error');}
  finally{downloadBusy=false;renderUpdate();}
};
new MutationObserver(()=>{renderUpdate();renderReleaseNotice();}).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
window.addEventListener('pywebviewready',()=>{setTimeout(()=>checkUpdates(false),2500);setInterval(()=>checkUpdates(false),1800000);});
