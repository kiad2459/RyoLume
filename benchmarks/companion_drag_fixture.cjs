// Isolated evaluation of the actual companion UI script. No web request or desktop mutation.
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
const html=fs.readFileSync(require("node:path").join(__dirname,"..","companion_ui.html"),"utf8");
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const el=new Map();
function get(id){if(!el.has(id))el.set(id,{listeners:{},classList:{add(){},remove(){},toggle(){},contains(){return false}},addEventListener(n,cb){this.listeners[n]=cb},setPointerCapture(){},setAttribute(){},dataset:{},style:{setProperty(){}},contains(){return false}});return el.get(id)}
const calls=[];
let resolveStart;
const api={drag_start(){calls.push("start");return new Promise(resolve=>{resolveStart=()=>{calls.push("started");resolve({ok:true})}})},async drag_move(){calls.push("move");return {ok:true}},async drag_end(){calls.push("end");return {ok:true}}}
const ctx={document:{getElementById:get,documentElement:get("root"),body:get("body"),addEventListener(){}},window:{pywebview:{api},addEventListener(){}},setTimeout,clearTimeout,setInterval,clearInterval,console,Math};
vm.createContext(ctx);vm.runInContext(script,ctx,{filename:"companion_ui.js"});
const f=get("figure").listeners;
const p=(x,y)=>({button:0,pointerId:1,screenX:x,screenY:y,currentTarget:get("figure"),type:"pointerup"});
(async()=>{
 f.pointerdown(p(0,0));f.pointermove(p(8,8));f.pointermove(p(25,25));f.pointermove(p(40,40));
 const ending=f.pointerup(p(42,42));
 assert.deepEqual(calls,["start"]);
 resolveStart();await ending;
 assert.deepEqual(calls,["start","started","move","end"]);
 const before=calls.length;
 f.pointerdown(p(0,0));f.pointermove(p(3,3));await f.pointerup(p(3,3));
 assert.equal(calls.length,before,"click must not drag");
 console.log("PASS: rapid release ordering and threshold");
 process.exit(0);
})().catch(e=>{console.error(e);process.exit(1)});
