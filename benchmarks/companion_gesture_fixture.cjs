// Exercise actual companion UI with a deterministic clock, no HWND, model, or network.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'..','companion_ui.html'),'utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
let now=0,serial=0;const timers=new Map();
function setTimeoutFake(fn,ms){const id=++serial;timers.set(id,{at:now+ms,fn});return id}
function clearTimeoutFake(id){timers.delete(id)}
async function micro(){for(let i=0;i<8;i++)await Promise.resolve()}
async function tick(ms){const end=now+ms;for(;;){const next=[...timers.entries()].sort((a,b)=>a[1].at-b[1].at)[0];if(!next||next[1].at>end)break;now=next[1].at;timers.delete(next[0]);await next[1].fn();await micro()}now=end;await micro()}
const elements=new Map();function el(id){if(!elements.has(id)){const classes=new Set(),props=new Map();elements.set(id,{classes,props,listeners:{},dataset:{},classList:{add(...names){names.forEach(n=>classes.add(n))},remove(...names){names.forEach(n=>classes.delete(n))},toggle(n,v){if(v===undefined)v=!classes.has(n);if(v)classes.add(n);else classes.delete(n);return v},contains(n){return classes.has(n)}},style:{setProperty(k,v){props.set(k,v)}},setPointerCapture(){},setAttribute(k,v){this[k]=v},addEventListener(k,fn){this.listeners[k]=fn},contains(){return false}})}return elements.get(id)}
const calls=[];const waiting=new Map();
const api={open_main(){calls.push('open')},async drag_start(){calls.push('start');return {ok:true}},async drag_move(){calls.push('move');return {ok:true}},async drag_end(){calls.push('end');return {ok:true}},avatar(id){calls.push('local-avatar:'+id);return new Promise(resolve=>waiting.set(id,resolve))}};
const win={pywebview:{api},listeners:{},addEventListener(n,fn){this.listeners[n]=fn}};
const doc={getElementById:el,body:el('body'),documentElement:el('documentElement'),listeners:{},hidden:false,addEventListener(n,fn){this.listeners[n]=fn}};
const ctx={document:doc,window:win,setTimeout:setTimeoutFake,clearTimeout:clearTimeoutFake,setInterval:setTimeoutFake,clearInterval:clearTimeoutFake,console,Math};
vm.createContext(ctx);vm.runInContext(script,ctx);
const run=s=>vm.runInContext(s,ctx);
const fig=el('figure'),root=el('companion'),f=fig.listeners;
const p=(x=0,y=0,type='pointerup')=>({button:0,pointerId:1,screenX:x,screenY:y,currentTarget:fig,type,preventDefault(){}});
const down=()=>f.pointerdown(p(0,0,'pointerdown')),up=()=>f.pointerup(p()),tap=async()=>{down();await up();await micro()};
const opens=()=>calls.filter(x=>x==='open').length;
(async()=>{
 await tap();assert.equal(root.dataset.gesture,'tap');await tick(319);assert.equal(opens(),0);await tick(1);assert.equal(root.dataset.gesture,'settling');await tick(240);assert.equal(root.dataset.gesture,'idle');
 await tap();await tick(100);await tap();f.dblclick(p());await tick(319);assert.equal(opens(),0);await tick(1);assert.equal(opens(),1);await tick(240);
 await tap();await tick(90);await tap();await tick(90);await tap();f.dblclick(p());await tick(320);assert.equal(root.dataset.gesture,'rapid');assert.equal(opens(),1);await tick(640);assert.equal(root.dataset.gesture,'idle');
 for(let i=0;i<5;i++){await tap();await tick(45)}await tick(320);assert.equal(opens(),1);await tick(640);
 down();await tick(419);assert.notEqual(root.dataset.gesture,'held');await tick(1);assert.equal(root.dataset.gesture,'held');assert.equal(calls.filter(x=>x==='start').length,0);
 f.pointermove(p(20,0,'pointermove'));await micro();assert.equal(root.dataset.gesture,'dragging');assert.equal(root.props.get('--gesture-tilt'),'14deg');
 f.pointermove(p(-5,0,'pointermove'));await micro();assert.equal(root.props.get('--gesture-tilt'),'-14deg');await f.pointerup(p(-5,0));assert.equal(root.dataset.gesture,'settling');assert.equal(calls.filter(x=>x==='start').length,1);assert.equal(calls.filter(x=>x==='end').length,1);await tick(240);
 down();await tick(200);run('setCompanionVisible(false)');await tick(1000);assert.equal(root.dataset.gesture,'idle');assert.equal(timers.size,0);assert.equal(opens(),1);
 run('companionShown=true');await tap();await tick(60);await tap();win.listeners.blur();await tick(1000);assert.equal(opens(),1);assert.equal(run('tapCount'),0);
 down();doc.hidden=true;doc.listeners.visibilitychange();await tick(1000);assert.equal(root.dataset.gesture,'idle');assert.equal(timers.size,0);doc.hidden=false;run('companionShown=true;snap.locked=true');
 down();await tick(500);assert.notEqual(root.dataset.gesture,'held');f.pointermove(p(30,0,'pointermove'));await f.pointerup(p(30,0));await tick(700);assert.equal(calls.filter(x=>x==='start').length,1);assert.equal(opens(),1);
 await tap();await tick(50);await tap();await tick(320);assert.equal(opens(),2,'locked companion remains clickable');await tick(240);
 run("snap={phase:'waiting_model',avatar:'task-art',interaction_avatars:{tap:'tap-art'}};root.dataset.phase='waiting_model';setGesture('tap')");
 run("setGesture('idle')");waiting.get('task-art')('data:image/png;base64,task');await micro();waiting.get('tap-art')('data:image/png;base64,stale');await micro();assert.equal(el('customAvatar').href,'data:image/png;base64,task');assert.equal(root.dataset.phase,'waiting_model');
 run("setCompanionVisible(false);snap={avatar:''};setCompanionVisible(true);renderAvatar()");await micro();assert.equal(el('customAvatar').href,'');assert.equal(root.classes.has('custom'),false);run('setCompanionVisible(false)');assert.equal(timers.size,0);
 assert.match(html,/prefers-reduced-motion:reduce[\s\S]*#gesturePose/);
 console.log('PASS: tap, double/triple/rapid arbitration, hold, tilt, release, no model, hidden/blur/lock timer cancellation, stale local avatar and task status');
})().catch(e=>{console.error(e);process.exitCode=1});
