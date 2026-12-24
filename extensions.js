
let nextSkill='',nextPlugins=new Set(),nextExtensionScope='';
function extensionTaskOptions(consume=true){const data=nextExtensionScope===contextId()?{skill_id:nextSkill,plugin_ids:[...nextPlugins]}:{};if(consume){nextSkill='';nextPlugins.clear();nextExtensionScope=''}return data}
async function extRequest(op,data={}){
 const r=await window.pywebview.api.extension_manage(op,data);
 if(r.error)throw Error(r.error);return r;
}
async function localExtensionsPage(kind){
 ext.replaceChildren();
 const head=mk('header');head.append(mk('h2',null,kind==='skill'?'Skills':tr('RyoLume 插件','RyoLume plugins')),action(tr('返回','Back'),()=>manage('list')));ext.append(head);
 const intro=kind==='skill'?tr('导入 SKILL.md 内容，可按需用于下一次任务。不会自动执行附带脚本或读取其他文件。','Import SKILL.md content for the next task. Attached scripts and files are not executed or read automatically.'):tr('声明式本地文本工具：不运行外部代码，不访问网络或文件。启用后可选用于下一次任务。','Declarative text tools only; no external code, network or file access. Select enabled tools for the next task.');
 ext.append(mk('p',null,intro));
 const input=mk('textarea');input.id='localExtText';input.rows=8;input.placeholder=kind==='skill'?'Paste SKILL.md':'{"name":"my-tools","version":"1.0.0","description":"Count characters","tool":"plume_chars","operation":"character_count"}';
 const bar=mk('div','actions');bar.append(action(tr('选择文件','Select file'),async()=>{try{const result=await window.pywebview.api.select_extension_file(kind);if(result.error)throw Error(result.error);if(!result.cancelled)input.value=result.text}catch(e){showToast(String(e),'error')}}),action(tr('导入','Import'),async()=>{try{await extRequest(kind==='skill'?'add_skill':'add_plugin',{text:input.value});await localExtensionsPage(kind)}catch(e){showToast(String(e),'error')}},'primary'),action(tr('添加示例','Add example'),async()=>{try{await extRequest(kind==='skill'?'example_skill':'example_plugin');await localExtensionsPage(kind)}catch(e){showToast(String(e),'error')}}));
 ext.append(input,bar);
 try{
 const data=await extRequest('list');
 for(const row of data.rows.filter(r=>r.kind===kind)){
  const card=mk('section');card.append(mk('h3',null,row.name),mk('small',null,row.description),mk('span','badge',row.enabled?tr('已启用','Enabled'):tr('已禁用','Disabled')));
  const detail=mk('details');detail.append(mk('summary',null,tr('查看内容和权限','Contents & permissions')),mk('pre',null,kind==='skill'?row.body:JSON.stringify({tool:row.tool,operation:row.operation,version:row.version,permissions:[]},null,2)));card.append(detail);
  const buttons=mk('div','actions');
  buttons.append(action(row.enabled?tr('禁用','Disable'):tr('启用','Enable'),async()=>{if(!row.enabled&&!(await reviewExtension(tr('启用扩展','Enable extension'),row.description,tr('启用','Enable'))))return;await extRequest('enable',{id:row.id,enabled:!row.enabled});await localExtensionsPage(kind)}),
   action(tr('下次使用','Use next task'),()=>{if(!row.enabled)return showToast(tr('请先启用','Enable first'));if(nextExtensionScope!==contextId()){nextSkill='';nextPlugins.clear();nextExtensionScope=contextId()}if(kind==='skill')nextSkill=row.id;else nextPlugins.add(row.id);showToast(tr('已为下一次任务选择','Selected for next task'));ext.close()}),
   action(tr('移除','Remove'),async()=>{if(!(await askConfirm(tr('移除扩展？','Remove extension?'),row.name,tr('移除','Remove'))))return;await extRequest('remove',{id:row.id});await localExtensionsPage(kind)}));card.append(buttons);ext.append(card)
 }
 }catch(e){ext.append(mk('p','notice',String(e)))}
}

document.addEventListener('contextmenu',e=>{
 if(!e.target.closest('.bubble,.log-entry,pre,code,input,textarea,#approvalText,#confirmText,#usageDetailBody'))e.preventDefault()
});
Object.assign(I18N_EN,{"今天，想把什么变成现实？":"What will you bring to life today?","RyoLume 插件":"RyoLume plugins"});
