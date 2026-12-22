// Update checks never use the model API and never auto-install.
Object.assign(I18N_EN,{'软件更新':'Software update','检查更新':'Check for updates','发布页':'Release page','下载更新':'Download update','打开安装包位置':'Open installer folder'});
let updateState=null,updateBusy=false,downloadBusy=false,downloadedVersion=null;
function renderUpdate(){
  const s=updateState||{};const available=s.status==='available';
  const btn=$('updateBtn');
  btn.classList.toggle('has-update',available);$('updateDot').hidden=!available;
  btn.title=available?tr('发现新版 · ','Update available · ')+s.version:tr('检查更新','Check for updates');
  btn.setAttribute('aria-label',btn.title);
  $('updateTitle').textContent=tr('软件更新','Software update');
  if(!downloadBusy){
    $('updateStatus').textContent=updateBusy?tr('正在检查更新…','Checking for updates…'):
      available?tr('发现新版本 ','New version ')+s.version+(s.prerelease?tr('（预览版）',' (preview)'):''):
      s.status==='current'?tr('当前已是最新版本','You are up to date'):
      s.status==='error'?tr('暂时无法连接 GitHub，请稍后重试。','GitHub is unavailable. Try again later.'):tr('正在准备检查','Ready to check');
  }
  const notes=$('updateNotes');notes.textContent=available?s.notes||'':'';notes.hidden=!available||!notes.textContent;
  $('updateDownload').hidden=!available||!s.asset?.sha256||downloadedVersion===s.version;
  $('updateDownload').disabled=downloadBusy||updateBusy;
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
$('updateDownload').onclick=async()=>{
  if(downloadBusy||!updateState?.asset?.sha256)return;
  downloadBusy=true;renderUpdate();$('updateStatus').textContent=tr('正在下载并校验更新…','Downloading and verifying…');
  try{const r=await window.pywebview.api.download_update(updateState.version);
    if(!r.ok){showToast(tr('下载失败：','Download failed: ')+r.error,'error');return;}
    downloadedVersion=updateState.version;showToast(tr('安装包已下载并通过 SHA-256 校验','Installer downloaded and SHA-256 verified'));
  }catch{showToast(tr('下载失败，请稍后重试。','Download failed. Try again later.'),'error');}
  finally{downloadBusy=false;renderUpdate();}
};
new MutationObserver(()=>renderUpdate()).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
window.addEventListener('pywebviewready',()=>{setTimeout(()=>checkUpdates(false),2500);setInterval(()=>checkUpdates(false),1800000);});
