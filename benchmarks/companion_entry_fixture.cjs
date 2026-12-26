const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const elements=new Map(),el=id=>{if(!elements.has(id))elements.set(id,{disabled:id==='companionMenuBtn',textContent:'',attrs:{'aria-pressed':'false','aria-checked':'false'},setAttribute(k,v){this.attrs[k]=v},getAttribute(k){return this.attrs[k]},addEventListener(){},click(){if(!this.disabled)return this.onclick?.()}});return elements.get(id)};
const listeners=new Map(),setTimeouts=[];let enabled=false,toggles=0;
const ctx=vm.createContext({$:el,tr:(z,e)=>e,window:{addEventListener:(name,f)=>listeners.set(name,f)},setInterval(){},closeMenus(){},showToast(){},state:{ready:false,workspace:'w',conversation:{id:'c'}},terminal:false,mediaBusy:false,attachmentBusy:false,activeAttachments:()=>[],anyModalOpen:()=>false,contextId:()=>null});
vm.runInContext(fs.readFileSync('companion.js','utf8'),ctx);vm.runInContext('bindCompanion()',ctx);
assert.equal(el('companionMenuBtn').disabled,true,'unsupported/uninitialized menu is disabled');
assert.ok(listeners.has('pywebviewready'),'retry disabled menu after native bridge becomes ready');
ctx.window.pywebview={api:{companion_info:async()=>({supported:true,visible:enabled}),set_companion_enabled:async v=>{toggles++;enabled=v;return {ok:true}}}};
(async()=>{
 await listeners.get('pywebviewready')();
 assert.equal(el('companionMenuBtn').disabled,false);
 assert.equal(el('companionMenuBtn').getAttribute('aria-checked'),'false');
 el('companionMenuBtn').click();
 for(let i=0;i<10&&el('companionMenuBtn').disabled;i++)await new Promise(r=>setImmediate(r));
 assert.equal(toggles,1);assert.equal(el('companionMenuBtn').getAttribute('aria-checked'),'true');
 assert.equal(el('companionToggle').getAttribute('aria-pressed'),'true');
 console.log('PASS companion More entry becomes available when the native bridge loads and shares one toggle');
})().catch(e=>{console.error(e);process.exitCode=1});
