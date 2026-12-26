// Updates install only after an explicit user click and verified download.
Object.assign(I18N_EN,{'安装并重启':'Install and restart'});
Object.assign(I18N_EN,{'更多':'More','桌宠':'Companion','已开启':'On','已关闭':'Off','软件更新':'Software update','检查更新':'Check for updates','发布页':'Release page','下载更新':'Download update','打开安装包位置':'Open installer folder','打开所在文件夹 ↗':'Open containing folder ↗','发现软件更新':'Software update available','下载进度':'Download progress','校验通过':'Verified'});
let updateState=null,updateBusy=false,downloadBusy=false,downloadedVersion=null,downloadCancelPending=false,downloadError=null,downloadEpoch=0;
const notifiedUpdateVersions=new Set();let updateNudgeTimer=null,nudgeChoices=[];
function hideUpdateNudge(){nudgeChoices=[];clearTimeout(updateNudgeTimer);$('updateNudge').hidden=true;$('updateNudgeTitle').textContent='';$('updateNudgeText').textContent=''}
function renderUpdateNudge(){if($('updateNudge').hidden&&!nudgeChoices.length)return;$('updateNudgeTitle').textContent=tr('发现软件更新','Software update available');$('updateNudgeText').textContent=nudgeChoices.map(([key,lane])=>(key==='beta'?'Beta':tr('正式版','Stable'))+' '+lane.version).join(' · ')}
function notifyAvailableUpdate(){
  const lanes=updateState?.channels||{};
  const choices=Object.entries(lanes).filter(([key,lane])=>(lane.status==='available'||lane.status==='switch_available')&&!notifiedUpdateVersions.has(key+':'+lane.version));
  if(!choices.length)return;
  for(const [key,lane] of choices)notifiedUpdateVersions.add(key+':'+lane.version);
  nudgeChoices=choices;renderUpdateNudge();
  $('updateNudge').hidden=false;clearTimeout(updateNudgeTimer);updateNudgeTimer=setTimeout(hideUpdateNudge,20000);
}
$('updateNudgeClose').onclick=hideUpdateNudge;
$('updateNudgeOpen').onclick=()=>{hideUpdateNudge();$('updateBtn').click()};
$('updateNudge').onmouseenter=()=>clearTimeout(updateNudgeTimer);
$('updateNudge').onmouseleave=()=>{clearTimeout(updateNudgeTimer);updateNudgeTimer=setTimeout(hideUpdateNudge,12000)};
function renderReleaseNotice(){
  const info=state.boot?.release_notice_manual||state.boot?.release_notice;
  const b=$('announcementQuick');b.title=tr('版本公告','Release notes');b.setAttribute('aria-label',b.title);
  const english=document.documentElement.lang.startsWith('en');
  $('releaseNoticeTitle').textContent=tr('版本更新公告','What’s new');
  $('releaseNoticeVersion').textContent=info?"LumeGlide "+info.version:"";
  $('releaseNoticeClose').textContent=tr('知道了','Got it');
  $('releaseNoticeDismiss').textContent=tr('本版本不再提醒','Do not remind for this version');
  const rows=info?((info.notes||{})[english?"en":"zh-CN"]||[tr('你正在使用新版本，可在发布页查看具体更新信息。','You are using a new version. See the release page for details.')]):[];
  const list=clear($('releaseNoticeNotes'));for(const row of rows)list.append(mk('li',null,row));
}
function showReleaseNotice(manual=false){
  const info=manual?state.boot?.release_notice_manual:state.boot?.release_notice,d=$('releaseNoticeDialog');
  renderReleaseNotice();
  if(!state.ready||!info||info.version!==state.boot.app_version||(!manual&&state.config?.dismissed_release_notice===info.version)||d.open)return false;
  d.showModal();return true;
}
$('announcementQuick').onclick=()=>showReleaseNotice(true);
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
    state.config.update_channel=r.channel;downloadError=null;updateState=null;downloadedVersion=null;changed=true;
  }catch{showToast(tr('无法保存更新渠道','Could not save the update channel'),'error');}
  finally{updateBusy=false;renderUpdate();}
  if(changed)await checkUpdates(false);
}
$('updateStable').onclick=()=>changeUpdateChannel("stable");
$('updateBeta').onclick=()=>changeUpdateChannel("beta");
function renderUpdate(){
  const channel=selectedUpdateChannel();
  const s=updateState?.channel&&updateState.channel!==channel?{}:(updateState||{});const switching=s.status==='switch_available',available=s.status==='available'||switching;
  const lanes=updateState?.channels||{};
  for(const [id,key,text] of [['updateStable','stable',tr('正式版','Stable')],['updateBeta','beta',tr('测试版','Beta')]]){
    const b=$(id),lane=lanes[key];
    b.textContent=text+((lane?.status==='available'||lane?.status==='switch_available')?' · '+lane.version:lane?.status==='current'?tr(' · 无新版',' · Current'):'');
    b.disabled=updateBusy||downloadBusy;b.setAttribute('aria-pressed',String(channel===key));
  }
  $('updateChannelHint').textContent=channel==="beta"?tr('选中测试版下载；实验功能可能不稳定。正式版仍单独显示。','Beta selected for download; experiments may be unstable. Stable updates remain separate.'):tr('正式版优先。测试版单独显示，不会强制切换或自动降级。','Stable selected; beta is shown separately. No forced switching or automatic downgrade.');
  const btn=$('updateBtn');
  const laneAvailable=lane=>lane?.status==='available'||lane?.status==='switch_available';
  const stableAvailable=laneAvailable(lanes.stable),betaAvailable=laneAvailable(lanes.beta);
  btn.classList.toggle('has-update',!!(stableAvailable||betaAvailable));$('updateDot').hidden=!stableAvailable;$('updateBetaDot').hidden=!betaAvailable;
  const more=$('moreBtn');more.classList.toggle('has-update',!!(stableAvailable||betaAvailable));$('moreUpdateDot').hidden=!stableAvailable;$('moreBetaDot').hidden=!betaAvailable;
  const badges=[];
  if(stableAvailable)badges.push(tr('正式版更新','Stable update')+' · '+lanes.stable.version);
  if(betaAvailable)badges.push(tr('Beta 版更新','Beta update')+' · '+lanes.beta.version);
  btn.title=badges.length?badges.join(' / '):tr('检查更新','Check for updates');
  btn.setAttribute('aria-label',btn.title);
  more.title=badges.length?tr('更多','More')+' · '+badges.join(' / '):tr('更多','More');more.setAttribute('aria-label',more.title);
  $('updateTitle').textContent=tr('软件更新','Software update');
  if(!downloadBusy){
    $('updateStatus').textContent=downloadError|| (updateBusy?tr('正在检查更新…','Checking for updates…'):
      switching?(s.prerelease?tr('最新测试版 ','Latest beta version '):tr('最新正式版 ','Latest stable version '))+s.version+tr('（独立安装）',' (separate installation)'):
      available?tr('发现新版本 ','New version ')+s.version+(s.prerelease?tr('（测试版）',' (beta)'):''):
      s.status==='current'?(s.source==='mirror'?tr('备用索引未发现更高版本；GitHub 实时查询暂不可用。','No newer release in fallback index; live GitHub check is unavailable.'):tr('所选渠道没有更高版本','No newer release in this channel')):
      s.reason==='rate_limit'?tr('GitHub 暂时限制了更新检查，稍后再试。','GitHub has limited update checks. Try later.'):
      s.status==='error'?tr('暂时无法连接 GitHub，请稍后重试。','GitHub is unavailable. Try again later.'):tr('正在准备检查','Ready to check'));
  }
  const notes=$('updateNotes'),source=available?String(s.notes||''):'';
  if(source){drawProse(notes,source.replace(/<!--\s*ryolume-legacy-bridge:.*?-->/g,''));notes.classList.add('prose');}
  else notes.replaceChildren();
  notes.hidden=!available||!notes.textContent.trim();
  $('updateTransfer').hidden=!(downloadBusy||(available&&downloadedVersion===s.version));$('updateProgress').setAttribute('aria-label',tr('下载进度','Download progress'));
  $('updateDownload').hidden=!available||!s.asset?.sha256||downloadedVersion===s.version;
  $('updateDownload').textContent=downloadError?tr('重试下载','Retry download'):switching?(s.prerelease?tr('下载测试版','Download beta version'):tr('下载正式版','Download stable version')):tr('下载更新','Download update');
  if(s.auto_restart_available&&!switching)$('updateDownload').textContent=downloadError?tr('重试更新','Retry update'):tr('更新并重启','Update and restart');
  $('updateDownload').disabled=downloadBusy||updateBusy||(s.auto_restart_available&&state.running);
  $('updateCancel').hidden=!downloadBusy;
  $('updateCancel').textContent=tr('取消下载','Cancel download');
  $('updateFolder').hidden=!available||downloadedVersion!==s.version;
  $('updateInstall').hidden=!available||downloadedVersion!==s.version||!s.auto_restart_available;
  $('updateInstall').disabled=downloadBusy||updateBusy||state.running;
  $('updateCheck').disabled=updateBusy||downloadBusy;
  $('updateHint').textContent=s.auto_restart_available?tr('更新文件校验后自动替换并重启。请先结束正在运行的任务。','After verification, update and restart automatically. Finish active tasks first.'):switching?tr('正式版与 Beta 使用独立安装。从已校验的安装包独立安装，保留原 Beta 和正式版资料；不会自动降级或覆盖资料。','Stable and Beta install separately. Open the verified installer to switch manually; your Beta and existing stable data are retained. No automatic rollback or data overwrite.'):available?(s.asset?(s.asset.sha256?tr('校验成功后保存 MSI；请退出旧版再手动安装。','The verified MSI will be saved. Exit the old app before installing.') :tr('此安装包暂无 SHA-256 校验信息，请从官方发布页获取。','No SHA-256 digest is available; use the official release page.')):tr('源码已发布，安装包尚未就绪。','The release exists, but its installer is not available.')):'';
}
async function checkUpdates(force=false){
  if(updateBusy||downloadBusy)return;
  downloadError=null;updateBusy=true;renderUpdate();
  try{updateState=await window.pywebview.api.check_updates(force);}
  catch{updateState={status:'error'};}
  finally{updateBusy=false;renderUpdate();notifyAvailableUpdate();}
}
$('updateBtn').onclick=()=>{closeMenus();const d=$('updateDialog');if(!d.open)d.showModal();renderUpdate();if(!updateState)checkUpdates(false);};
$('updateClose').onclick=()=>$('updateDialog').close();
$('updateCheck').onclick=()=>checkUpdates(true);
$('updatePage').onclick=async()=>{try{await window.pywebview.api.open_update_page();}catch{showToast(tr('无法打开发布页','Could not open release page'),'error')}};
$('updateFolder').onclick=async()=>{try{const r=await window.pywebview.api.open_update_folder();if(!r.ok)throw Error();}catch{showToast(tr('无法打开安装包位置','Could not open installer folder'),'error')}};
$('updateCancel').onclick=async()=>{
  if(downloadBusy && (await window.pywebview.api.cancel_update()).ok){downloadCancelPending=true;$('updateStatus').textContent=tr('正在取消下载…','Cancelling download…');}
};
$('updateDownload').onclick=async()=>{
  if(downloadBusy||!updateState?.asset?.sha256)return;
  const requestedVersion=updateState.version, requestedChannel=selectedUpdateChannel(), autoInstall=updateState.status==='available'&&updateState.auto_restart_available===true;
  if(autoInstall&&state.running)return;
  let installAfterDownload=false;
  downloadBusy=true;downloadCancelPending=false;downloadError=null;const epoch=++downloadEpoch;$('updateProgress').value=0;$('updatePercent').textContent='0%';$('updateSpeed').textContent='';renderUpdate();$('updateStatus').textContent=tr('正在下载并校验更新…','Downloading and verifying…');
  let polling=false,lastBytes=null,lastTime=performance.now();
  const progressTimer=setInterval(async()=>{
    if(!downloadBusy||downloadCancelPending||polling)return;
    polling=true;
    try{const p=await window.pywebview.api.update_download_progress();
      if(downloadBusy&&epoch===downloadEpoch&&!downloadCancelPending&&p.active&&p.total>0){
        const pct=Math.min(100,Math.floor(100*p.received/p.total)),now=performance.now();
        const bytesPerSecond=lastBytes===null||p.received<lastBytes?null:Math.max(0,(p.received-lastBytes)*1000/Math.max(1,now-lastTime));
        lastBytes=p.received;lastTime=now;
        $('updateProgress').value=pct;$('updatePercent').textContent=pct+'%';
        $('updateSpeed').textContent=pct===100?tr('校验中','Verifying'):(bytesPerSecond===null?'—':bytesPerSecond>=1048576?(bytesPerSecond/1048576).toFixed(2)+' MiB/s':(bytesPerSecond/1024).toFixed(1)+' KiB/s');
        $('updateStatus').textContent=pct===100?tr('正在校验安装包…','Verifying installer…'):tr('正在下载 ','Downloading ')+pct+'% · '+(p.received/1048576).toFixed(1)+' / '+(p.total/1048576).toFixed(1)+' MiB';
      }
    }catch{}finally{polling=false}
  },400);
  try{const r=await window.pywebview.api.download_update(requestedVersion);
    if(!r.ok){if(r.error==='Download cancelled.'){showToast(tr('已取消下载','Download cancelled'));return;}downloadError=r.reason==='interrupted'?tr('下载连接中断；已保存进度，点击重试继续下载。','Connection interrupted. Retry to resume saved bytes.'):r.reason==='timeout'?tr('下载超时，请检查网络后重试。也可打开官方发布页下载。','Download timed out. Retry after checking your network, or use the official release page.'):tr('下载失败：','Download failed: ')+r.error;showToast(downloadError,'error');return;}
    downloadedVersion=requestedVersion;installAfterDownload=autoInstall;$('updateProgress').value=100;$('updatePercent').textContent='100%';$('updateSpeed').textContent=tr('校验通过','Verified');showToast(tr('安装包已下载并通过 SHA-256 校验','Installer downloaded and SHA-256 verified'));
  }catch{downloadError=tr('下载失败，请稍后重试。','Download failed. Try again later.');showToast(downloadError,'error');}
  finally{clearInterval(progressTimer);downloadBusy=false;downloadCancelPending=false;renderUpdate();}
  if(installAfterDownload&&requestedChannel===selectedUpdateChannel()&&requestedVersion===updateState?.version){
    if(state.running){showToast(tr("当前任务结束后可点击安装并重启","Finish the current task, then install and restart"));return;}
    await installVerifiedUpdate(requestedVersion);
  }
};
new MutationObserver(()=>{renderUpdate();renderReleaseNotice();renderUpdateNudge();}).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
window.addEventListener('pywebviewready',()=>{setTimeout(()=>checkUpdates(false),2500);setInterval(()=>checkUpdates(false),1800000);});

async function installVerifiedUpdate(version){
 if(updateBusy||downloadBusy||state.running||updateState?.status!=="available"||!updateState?.auto_restart_available||downloadedVersion!==version||version!==updateState.version)return;
 updateBusy=true;renderUpdate();$('updateStatus').textContent=tr('正在准备更新并重启…','Preparing update and restart…');
 try{
   if(!await flushAppearanceForClose()){showToast(tr('外观尚未保存，暂不重启。','Appearance is not saved; restart postponed.'),'error',5000);return;}
   const r=await window.pywebview.api.install_update_and_restart(version);
   if(!r.ok){downloadError=r.error||tr('安装失败','Installation failed');showToast(downloadError,'error',7000);}
 }catch(e){showToast(String(e),'error')}
 finally{updateBusy=false;renderUpdate();}
}
$('updateInstall').onclick=()=>installVerifiedUpdate(downloadedVersion);
