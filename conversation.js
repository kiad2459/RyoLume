// Render a closed set of Markdown tokens. Model HTML, navigation and remote
// images never enter the privileged WebView. KaTeX creates MathML locally.
const proseParser=window.markdownit({html:false,linkify:false,typographer:false,breaks:true,maxNesting:36});
proseParser.inline.ruler.before('escape','formula',(s,silent)=>{
 const from=s.pos,src=s.src;
 if(!['$','\\'].includes(src[from]))return false;
 const start=['$$','\\[','\\(','$'].find(x=>src.startsWith(x,from));
 if(!start)return false;
 if(start==='$'&&(/\s/.test(src[from+1])||src[from-1]==='$'))return false;
 const end=({'\\[':'\\]','\\(':'\\)'})[start]||start;
 let pos=from+start.length;
 const stop=Math.min(pos+4096,s.posMax);
 while(pos<stop){
   if(src.startsWith(end,pos)){
     const value=src.slice(from+start.length,pos);
     if(!value.trim()||pos+end.length>s.posMax)return false;
     if(start==='$'&&(/\s/.test(src[pos-1])||/\d/.test(src[pos+1])||value.includes('\n')))return false;
     if(!silent){const token=s.push('formula','math',0);token.content=value;token.block=start==='$$'||start==='\\[';}
     s.pos=pos+end.length;return true;
   }
   pos+=src[pos]==='\\'?2:1;
 }
 return false;
});
function proseButton(label,raw,cls){
 const b=mk('button',cls||'prose-copy',label);b.type='button';
 b.onclick=()=>copyText(raw);return b;
}
function renderMath(token){
 const math=mk('span',token.block?'math-display':'math-inline');
 try{
   katex.render(token.content,math,{output:'mathml',displayMode:token.block,trust:false,
     strict:'error',throwOnError:true,maxSize:12,maxExpand:300,globalGroup:false});
   if(math.querySelector('a,img,script,style,svg,[href],[src]')||!math.querySelector('math'))throw Error();
   math.title=token.content;
 }catch(_){math.replaceChildren(mk('code',null,token.content));}
 return math;
}
const proseTags=new Set(['p','em','strong','s','blockquote','ul','ol','li','table','thead','tbody','th','td','tr','h1','h2','h3','h4','h5','h6']);
function drawTokens(root,tokens,live){
 let parent=root;
 const levels=[];
 for(const t of tokens){
   if(t.type==='inline'){drawTokens(parent,t.children||[],live);continue;}
   if(t.type==='text'){parent.append(t.content);continue;}
   if(t.type==='formula'){parent.append(renderMath(t));continue;}
   if(t.type==='code_inline'){parent.append(mk('code',null,t.content));continue;}
   if(t.type==='image'){parent.append(mk('span','image-label',t.content||tr('图片','Image')));continue;}
   if(t.type==='softbreak'||t.type==='hardbreak'||t.type==='hr'){parent.append(mk(t.type==='hr'?'hr':'br'));continue;}
   if(t.type==='code_block'||t.type==='fence'){
     const block=mk('div','prose-code'),header=mk('div','code-heading'),pre=mk('pre');
     const lang=t.info.trim().split(/\s+/)[0].slice(0,36);
     header.append(mk('span',null,lang||tr('代码','Code')));
     if(!live)header.append(proseButton(tr('复制代码','Copy code'),t.content));
     pre.append(mk('code',null,t.content));block.append(header,pre);parent.append(block);continue;
   }
   if(t.type==='link_open'){
     const href=t.attrGet('href')||'';
     let safe=false;
     try{const u=new URL(href);safe=['https:','http:'].includes(u.protocol)&&!u.username&&!u.password}catch(_){}
     const label=safe&&!live?proseButton('',href,'prose-source'):mk('span');
     if(safe)label.title=tr('复制链接','Copy link')+' · '+href;
     parent.append(label);levels.push(parent);parent=label;continue;
   }
   if(t.type==='link_close'||(t.nesting===-1&&proseTags.has(t.tag))){
     parent=levels.pop()||root;continue;
   }
   if(t.nesting!==1||!proseTags.has(t.tag))continue;
   const el=mk(t.tag);
   if(t.tag==='ol'&&t.attrGet('start'))el.start=Number(t.attrGet('start'));
   if(['th','td'].includes(t.tag)){
     const align=t.attrGet('style')?.match(/^text-align:(left|center|right)$/);
     if(align)el.style.textAlign=align[1];
   }
   if(t.hidden)el.className='list-compact';
   if(t.tag==='table'){
     const wrap=mk('div','tableScroll');wrap.tabIndex=0;wrap.append(el);parent.append(wrap);
   }else parent.append(el);
   levels.push(parent);parent=el;
 }
}
function drawProse(box,text,live=false){
 const content=document.createDocumentFragment();
 try{drawTokens(content,proseParser.parse(String(text),{}),live)}
 catch(_){content.replaceChildren(mk('p','prose-plain',text))}
 box.replaceChildren(content);
}
function answerBubble(text,live=false){
 const box=mk('div','bubble prose');
 drawProse(box,text,live);
 return box;
}
function agentRow(text,live=false){
 const row=mk('div','message agent'),av=mk('img','avatar');
 av.dataset.brandImage='true';av.src=themedBrandIcon();av.alt='';row.append(av,answerBubble(text,live));
 if(!live){
   const copy=proseButton('',text,'copy-answer');
   copy.title=tr('复制回复','Copy reply');copy.setAttribute('aria-label',copy.title);
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
   svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
   const p=document.createElementNS(svg.namespaceURI,'path');
   p.setAttribute('d','M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM16 5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2');
   svg.append(p);copy.append(svg);row.append(copy);
   const voice=mk('button','speak-answer');voice.type='button';voice.title=tr('朗读回复','Read reply');voice.setAttribute('aria-label',voice.title);voice.textContent='◖))';voice.onclick=()=>speakLocal(text);row.append(voice);
 }
 return row;
}

let streaming=null;
function nearEnd(){const s=$('scroll');return s.scrollHeight-s.clientHeight-s.scrollTop<64;}
function clearStream(){
 if(!streaming)return;
 clearTimeout(streaming.timer);streaming.row.remove();streaming=null;
}
function paintStream(draft){
 if(draft!==streaming)return;
 draft.timer=null;
 const follow=nearEnd()||!draft.row.isConnected;
 if(!draft.row.isConnected)$('chat').append(draft.row);
 drawProse(draft.row.querySelector('.bubble'),draft.text,true);
 draft.last=performance.now();
 if(follow)$('scroll').scrollTop=$('scroll').scrollHeight;
}
function receiveText(event){
 if(!event.value||!state.running||event.task_id!==liveTask||state.pendingApproval)return;
 if(!streaming){
   const row=agentRow('',true);row.classList.add('streaming');row.setAttribute('aria-busy','true');
   streaming={row,text:'',timer:null,last:0};
   setTaskState('writing',tr('正在回答','Replying'));
 }
 const draft=streaming;
 draft.text+=event.value;
 if(!draft.last){paintStream(draft);return;}
 const interval=draft.text.length<12000?48:Math.min(350,60+draft.text.length/500);
 if(!draft.timer)draft.timer=setTimeout(()=>paintStream(draft),Math.max(0,interval-(performance.now()-draft.last)));
}
