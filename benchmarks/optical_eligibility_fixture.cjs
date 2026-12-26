const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('appearance.js','utf8'),html=fs.readFileSync('desktop_ui.html','utf8');
const ids=new Map(),el=id=>{if(!ids.has(id))ids.set(id,{textContent:'',hidden:false,disabled:false,checked:false});return ids.get(id)};
const context=vm.createContext({$:el,tr:(zh,en)=>zh,updateGlassBlurHint(){},materialDraft:null,clearInterval(){},setInterval(){},window:{pywebview:{api:{}}}});
vm.runInContext(source.slice(source.indexOf('let opticalState='),source.indexOf('function opticalSurfaceGeometry()')),context);
const render=(draft,status={available:true,state:'idle'})=>{
 context.materialDraft=draft;context.status=status;vm.runInContext('opticalState=status;renderOptical()',context);
 return {disabled:el('opticalToggle').disabled,reason:el('opticalEligibility').textContent,hidden:el('opticalEligibility').hidden};
};
const ready={background_mode:'default',material:40,glass_refraction:50,glass_blur:20};
assert.match(render(null).reason,/读取外观/);
for(const [change,match] of [
 [{background_mode:'global'},/默认·桌面/],
 [{material:100},/低于 100%/],
 [{glass_refraction:0,glass_blur:0},/模糊度或折射强度/],
]){const r=render({...ready,...change});assert.equal(r.disabled,true);assert.match(r.reason,match);assert.equal(r.hidden,false);}
const enabled=render(ready);assert.equal(enabled.disabled,false);assert.equal(enabled.hidden,true);
assert.match(render(ready,{available:false,state:'idle',detail:'helper_missing'}).reason,/原生光学组件/);
assert.match(render(ready,{available:false,state:'idle',detail:'requires_windows_2004'}).reason,/Windows 10 2004/);
assert.match(render(ready,{available:false,state:'idle',detail:'status_check_failed'}).reason,/重新进入外观/);
assert.match(render(ready,{available:false,state:'idle'}).reason,/正在检查/);
const active=render({...ready,material:100},{available:true,state:'active',phase:'paused'});assert.equal(active.disabled,false);assert.equal(active.hidden,true);
assert.match(html,/id="opticalEligibility"[^>]*role="status"/);
(async()=>{
 context.materialDraft=ready;context.status={available:false,state:'idle'};
 vm.runInContext('opticalState=status',context);
 context.window.pywebview.api.optical_status=async()=>{throw Error('fixture bridge not ready')};
 await vm.runInContext('refreshOptical()',context);
 assert.match(el('opticalEligibility').textContent,/重新进入外观/);
 assert.match(el('opticalStatus').textContent,/光学状态读取失败/);
 context.window.pywebview.api.optical_status=async()=>({available:true,state:'idle'});
 await vm.runInContext('refreshOptical()',context);
 assert.equal(el('opticalToggle').disabled,false);
 assert.equal(el('opticalEligibility').hidden,true);
 // A status read interrupted during live capture must not block Stop.
 context.status={available:true,state:'active'};
 vm.runInContext('opticalState=status',context);
 context.window.pywebview.api.optical_status=async()=>{throw Error('temporary failure')};
 await vm.runInContext('refreshOptical()',context);
 assert.equal(vm.runInContext('opticalState.state',context),'active');
 console.log('PASS optical disabled eligibility: native state, pause, failed status and retry; no implicit activation');
})().catch(e=>{console.error(e);process.exitCode=1});
