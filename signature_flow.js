// Safe signature strokes were normalized on import. This augments only the paint
// of one existing independent underline. No geometry is synthesized or persisted.
function applySignatureWave(svg,slot){
 if(!svg||!['startup','sidebar','preview'].includes(slot))return false;
 if(svg.querySelector('.signature-rail'))return true;
 const paths=[...svg.querySelectorAll('path')],view=svg.viewBox.baseVal;
 if(paths.length<2||!view.width||!view.height)return false;
 try{
  const lines=[],ink=[];
  for(const p of paths){
   const length=p.getTotalLength(),data=p.getAttribute('d')||'';
   if(!Number.isFinite(length)||length<=0)continue;
   const a=p.getPointAtLength(0),b=p.getPointAtLength(length);
   const dx=Math.abs(b.x-a.x);
   let box=p.getBBox();
   // Previews can be prepared while the settings panel has display:none.
   // WebView2 then returns an empty layout box although the path has length.
   if(!box.width&&!box.height){
    const points=Array.from({length:33},(_,i)=>p.getPointAtLength(length*i/32));
    const xs=points.map(r=>r.x),ys=points.map(r=>r.y),x=Math.min(...xs),y=Math.min(...ys);
    box={x,y,width:Math.max(...xs)-x,height:Math.max(...ys)-y};
   }
   if(box.height>=view.height*.19&&box.width>=view.width*.06)ink.push(box);
   // A single open, almost horizontal sweep beneath the handwriting.
   if((data.match(/[Mm]/g)||[]).length!==1||/[Zz]/.test(data)||
      dx<view.width*.52||length>dx*1.075||box.height>Math.min(view.height*.15,dx*.16)||
      box.y<view.y+view.height*.61||box.y+box.height>view.y+view.height*1.03||
      Math.min(a.x,b.x)<view.x-view.width*.03||Math.max(a.x,b.x)>view.x+view.width*1.03)continue;
   let x=a.x,monotone=true;
   for(let i=1;i<=24;i++){
    const point=p.getPointAtLength(length*i/24);
    if((point.x-x)*Math.sign(b.x-a.x)<0){monotone=false;break}
    x=point.x;
   }
   if(monotone)lines.push({p,box,a,b});
  }
  if(lines.length!==1||!ink.length)return false;
  const {p,box,a,b}=lines[0];
  const left=Math.min(...ink.map(r=>r.x)),right=Math.max(...ink.map(r=>r.x+r.width));
  const bottom=Math.max(...ink.map(r=>r.y+r.height));
  if(right-left<view.width*.25||bottom>box.y+view.height*.04||
     Math.min(right,box.x+box.width)-Math.max(left,box.x)<(right-left)*.6)return false;
  const node=tag=>document.createElementNS('http://www.w3.org/2000/svg',tag);
  const defs=node('defs'),gradient=node('linearGradient');
  gradient.id='ryo-signature-wave-'+slot;
  gradient.setAttribute('gradientUnits','userSpaceOnUse');
  gradient.setAttribute('x1',Math.min(a.x,b.x));gradient.setAttribute('x2',Math.max(a.x,b.x));
  gradient.setAttribute('y1','0');gradient.setAttribute('y2','0');
  for(let i=0;i<=10;i++){
   const stop=node('stop');stop.setAttribute('offset',String(i/10));
   stop.setAttribute('class','signature-tone');stop.style.animationDelay=(-4.2+i*.42)+'s';
   gradient.append(stop);
  }
  defs.append(gradient);svg.append(defs);
  p.classList.add('signature-rail');p.setAttribute('stroke','url(#'+gradient.id+')');
  return true;
 }catch{ return false }
}
applySignatureWave(document.querySelector('#startupInk[data-personal]'),'startup');

// Default identity only: e -> two connected orbit curves -> separately pressed star.
const brandInkRuns=new WeakMap();
function brandInkPaths(svg){
 if(!svg?.querySelector('.brand-orbit'))return [];
 const letters=[...svg.querySelectorAll('path')].filter(p=>!p.closest('.brand-orbit,#startupPen')&&!p.classList.contains('signature-rail'));
 return [...letters,...svg.querySelectorAll('.brand-orbit .orbit-base')];
}
function animateBrandWordmark(svg,{duration=1950,pen=null}={}){
 const paths=brandInkPaths(svg);if(!paths.length||matchMedia('(prefers-reduced-motion: reduce)').matches)return Promise.resolve();
 brandInkRuns.get(svg)?.();
 return new Promise(resolve=>{
  const lengths=paths.map(p=>Math.max(1,p.getTotalLength())),total=lengths.reduce((a,b)=>a+b,0),motions=[];
  const stars=[...svg.querySelectorAll('.brand-orbit .orbit-star,.brand-orbit .orbit-spark')];
  let finished=false,frame=0,deadline=0;
  function finish(){if(finished)return;finished=true;cancelAnimationFrame(frame);clearTimeout(deadline);motions.forEach(a=>a.cancel());
    paths.forEach(p=>{p.style.strokeDashoffset=0;p.style.removeProperty('stroke-dasharray')});
    if(pen)pen.style.opacity='0';svg.classList.remove('brand-writing','brand-stamping');if(brandInkRuns.get(svg)===finish)brandInkRuns.delete(svg);resolve();}
  brandInkRuns.set(svg,finish);svg.classList.add('brand-writing');
  paths.forEach((p,i)=>{p.style.strokeDasharray=lengths[i]+' '+lengths[i];p.style.strokeDashoffset=lengths[i]});
  if(pen)pen.style.opacity='1';
  requestAnimationFrame(()=>{
   if(finished)return;const start=performance.now();let elapsed=0;
   paths.forEach((p,i)=>{const ms=duration*lengths[i]/total;motions.push(p.animate([{strokeDashoffset:lengths[i]},{strokeDashoffset:0}],{duration:ms,delay:elapsed,easing:'linear',fill:'both'}));elapsed+=ms});
   if(pen&&getComputedStyle(pen).display!=='none'){
    let active=0,offset=0;function track(t){if(finished)return;const distance=Math.max(0,Math.min(1,(t-start)/duration))*total;while(active<paths.length-1&&distance>offset+lengths[active])offset+=lengths[active++];const point=paths[active].getPointAtLength(Math.max(0,Math.min(lengths[active],distance-offset)));pen.setAttribute('transform','translate('+point.x+' '+point.y+')');if(distance<total)frame=requestAnimationFrame(track);}frame=requestAnimationFrame(track);
   }
   Promise.allSettled(motions.map(a=>a.finished)).then(()=>{
    if(finished)return;if(pen)pen.style.opacity='0';svg.classList.add('brand-stamping');
    // A single independent press: approach, compress, rebound, settle. Only
    // after stamping do the gradient rails and regular star twinkle resume.
    const stamped=stars.map((star,i)=>star.animate([{opacity:0,transform:'translateY(-5px) scale(1.32)'},{opacity:1,transform:'scale(.82)',offset:.52},{opacity:1,transform:'scale(1.06)',offset:.82},{opacity:1,transform:'scale(1)'}],{duration:265,delay:i*18,easing:'cubic-bezier(.19,.7,.22,1)',fill:'both'}));motions.push(...stamped);Promise.allSettled(stamped.map(a=>a.finished)).then(finish);
   });
  });
  deadline=setTimeout(finish,duration+850);
 });
}
