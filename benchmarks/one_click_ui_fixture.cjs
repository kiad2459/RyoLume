const fs=require('fs'),vm=require('vm'),assert=require('assert');
const nodes={};const $=id=>nodes[id]??=( {hidden:false,textContent:'',value:0,style:{},classList:{toggle(){},add(){}},setAttribute(){},replaceChildren(){this.textContent=''},close(){},showModal(){}} );
const events=[];const state={running:false,config:{update_channel:'beta'},boot:{}};
const context={$,state,I18N_EN:{},tr:(cn,en)=>en,showToast(){},flushAppearanceForClose:async()=>true,drawProse(el,t){el.textContent=t},document:{documentElement:{lang:'en'}},MutationObserver:class{observe(){}},window:{addEventListener(){},pywebview:{api:{download_update:async v=>{events.push(['download',v]);return{ok:true}},install_update_and_restart:async v=>{events.push(['install',v]);return{ok:true}}}}},setInterval(){return 1},clearInterval(){},setTimeout(){return 1},clearTimeout(){},performance:{now:()=>0},Error,String,Math,console};
vm.createContext(context);vm.runInContext(fs.readFileSync('updates.js','utf8'),context);
(async()=>{
 const init=auto=>vm.runInContext(`updateState={channel:'beta',version:'0.4.2.06beta',status:'available',asset:{sha256:'verified'},auto_restart_available:${auto}};downloadedVersion=null;downloadBusy=false;updateBusy=false;downloadError=null`,context);
 init(true);await $('updateDownload').onclick();assert.deepStrictEqual(events.splice(0),[['download','0.4.2.06beta'],['install','0.4.2.06beta']]);
 init(false);await $('updateDownload').onclick();assert.deepStrictEqual(events.splice(0),[['download','0.4.2.06beta']]);
 init(true);state.running=true;await $('updateDownload').onclick();assert.deepStrictEqual(events.splice(0),[]);state.running=false;
 init(true);vm.runInContext("updateState.status='switch_available'",context);await $('updateDownload').onclick();assert.deepStrictEqual(events.splice(0),[['download','0.4.2.06beta']]);
 init(true);context.flushAppearanceForClose=async()=>false;await $('updateDownload').onclick();assert.deepStrictEqual(events.splice(0),[['download','0.4.2.06beta']]);context.flushAppearanceForClose=async()=>true;
 init(true);context.window.pywebview.api.download_update=async()=>({ok:false,error:'Checksum failed'});await $('updateDownload').onclick();assert.deepStrictEqual(events,[]);
 console.log('One-click frontend fixture: 6 cases PASS (safe auto, manual, active task, independent channel, unsaved appearance, failed download)');
})().catch(e=>{console.error(e);process.exitCode=1});
