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
