// Evaluate the production main-window companion handoff without GUI or private data.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const context={state:{ready:true,workspace:'test-workspace',conversation:{id:'draft-a'},running:false,settingsOpen:false,pendingApproval:false},terminal:false,mediaBusy:false,attachmentBusy:false,attachmentDrafts:new Map(),provider:'test-model',modal:false,input:{value:'',focus(){}},console,tr:(z,e)=>e,showToast(){},renderAttachments(){},anyModalOpen:()=>context.modal,contextId:()=>context.provider,activeAttachments:()=>context.attachmentDrafts.get(context.state.conversation.id)||[],$:()=>context.input};
let offered=[],rejects=[],removed=[],resolveConsume=null,consumeCalls=0,delayed=false;
context.window={pywebview:{api:{
  async sync_companion_context(epoch,cid,workspace,allow){offered.push({epoch,cid,workspace,allow});return {ok:true}},
  async reject_companion_drop(token){rejects.push(token);return {ok:true}},
  async consume_companion_drop(cid,token,epoch){consumeCalls++;if(delayed)return new Promise(resolve=>{resolveConsume=resolve});return {files:[{attachment:{id:'fixture-id',name:'fixture.txt'},chars:6}]}},
  async remove_attachment(cid,id){removed.push({cid,id});return {ok:true}}
}}};
const ctx=vm.createContext(context),run=s=>vm.runInContext(s,ctx);
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'..','companion.js'),'utf8'),ctx);
(async()=>{
  run('companionVisible=true');await run('syncCompanionScope()');
  assert.equal(offered.length,1);assert.equal(offered[0].allow,true);
  const initial=offered[0].epoch;
  context.state.conversation.id='draft-b';
  await run(`acceptCompanionDrop({value:'stale-token',cid:'draft-a',epoch:${initial}})`);
  assert.deepEqual(rejects,['stale-token']);assert.equal(consumeCalls,0);
  const active=offered.at(-1).epoch;
  await run(`acceptCompanionDrop({value:'good-token',cid:'draft-b',epoch:${active}})`);
  assert.equal(consumeCalls,1);assert.equal(context.attachmentDrafts.get('draft-b')[0].name,'fixture.txt');
  // Change model during read: the stale result is removed, never added to draft.
  await run('syncCompanionScope()');const epoch=offered.at(-1).epoch;delayed=true;
  const stage=run(`acceptCompanionDrop({value:'inflight-token',cid:'draft-b',epoch:${epoch}})`);
  for(let n=0;n<20&&!resolveConsume;n++)await new Promise(r=>setImmediate(r));assert.ok(resolveConsume);
  context.provider='changed-model';await run('syncCompanionScope()');
  resolveConsume({files:[{attachment:{id:'stale-id',name:'stale.txt'},chars:5}]});await stage;
  assert.deepEqual(removed,[{cid:'draft-b',id:'stale-id'}]);assert.ok(rejects.includes('inflight-token'));
  assert.equal(context.attachmentDrafts.get('draft-b').length,1);assert.equal(context.attachmentBusy,false);
  // Modal restrictions propagate to the backend; child cannot stage into it.
  context.modal=true;await run('syncCompanionScope()');assert.equal(offered.at(-1).allow,false);
  console.log('PASS: main draft scope, stale token, explicit staging, rollback on model switch, modal block');
})().catch(e=>{console.error(e);process.exit(1)});