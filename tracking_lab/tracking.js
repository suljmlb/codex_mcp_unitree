'use strict';
const $=id=>document.getElementById(id);
const names={left:'Raise left arm',right:'Raise right arm',forward:'Both arms forward'};
const cases=Object.keys(names);
const fmt=(n,d=2)=>n==null?'—':n.toFixed(d);
const deg=n=>n==null?'—':fmt(n)+'°';
const sonic=r=>r?.controller==='GEAR-SONIC v1.1';
const source=r=>r.source==='simulation'?(sonic(r)?'SONIC v1.1 · Sim':'Decoupled WBC · Sim'):'Lab recording';
let state,cam,choice='left',current=null,rows=[],playing=false,runKey='',wanted='',pending=false,timer;
const videos=()=>state.runs.filter(r=>r.status==='completed'&&r.source==='simulation'&&sonic(r));
const pick=k=>videos().find(r=>r.case===k);
function notice(s){$('notice').textContent=s;$('notice').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('notice').hidden=true,5500)}
async function api(path,req,signal){
 const options=req?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(req)}:{cache:'no-store'};
 const res=await fetch(path,{...options,signal});
 const data=await res.json();
 if(!res.ok)throw Error(data.error||'Local request failed.');
 return data;
}
function list(){
 const covered=cases.filter(pick).length;
 const real=state.runs.filter(r=>r.source==='passive'&&r.status==='completed').length;
 $('subtitle').textContent='GEAR-SONIC v1.1 · '+covered+' of 3 simulated · '+real+' lab recording'+(real===1?'':'s');
 $('motions').innerHTML=cases.map((k,i)=>{
  const r=pick(k);
  return '<button data-case="'+k+'" class="motion '+(choice===k?'selected':'')+'">'+
    (r?'<img src="track/'+r.id+'/'+Math.floor(r.frames/2)+'.jpg" alt="">':'')+
    '<div><span class="code">0'+(i+1)+'</span><b>'+names[k]+'</b><small>'+(r?'Arm RMSE '+deg(r.score.arm):'No simulation')+'</small></div></button>'
 }).join('');
 $('history').innerHTML=state.runs.map(r=>'<button class="run" data-id="'+r.id+'" '+(r.status==='completed'?'':'disabled')+'><b>'+names[r.case]+'</b><span>'+source(r)+'</span><small>'+new Date(r.created*1000).toLocaleString()+'</small><span class="tag '+(r.status==='completed'?'complete':r.status==='running'?'running':'failed')+'">'+(r.status==='completed'?'Review':r.status)+'</span></button>').join('')||'<p class="empty">No recordings yet.</p>';
}
async function choose(k,r=pick(k)){
 playing=false;rows=[];current=r;choice=k;list();
 $('motion').textContent=names[k];$('mode').textContent=r?source(r):'Simulation';
 $('placeholder').textContent=r?'Recorded angles below · No video saved':'Run the simulation to preview this motion.';
 $('pose').hidden=$('angles').hidden=$('phase').hidden=$('placeholder').hidden=true;
 document.querySelector('.player').hidden=!r;
 $('download').hidden=!r;
 $('simulate').textContent='Start live simulation';
 const old=r?.frames&&!sonic(r);
 $('timing').textContent=(r?Math.round(r.duration):16)+'-second '+(r&&!r.frames?'recording':'sequence');
 $('sequence').textContent=old?'1 s neutral · 2 s reach · 2 s hold · 2 s return · 1 s settle':r&&!r.frames?'Measured joint data only.':'2 s neutral · 5 s reach · 2 s hold · 5 s return · 2 s settle';
 $('scope').textContent=old?'Archived Decoupled WBC trial. New simulations use SONIC.':r&&!r.frames?'No motion commands were sent.':'20° shoulder excursion from neutral. Left and right refer to the robot’s sides.';
 $('speeds').hidden=!sonic(r);
 if(sonic(r))$('speeds').textContent='Peak speed · Reference '+fmt(r.reference_peak_deg_s,1)+'°/s · Simulated arm joints '+fmt(r.peak_arm_speed_deg_s,1)+'°/s ('+r.peak_joint.replaceAll('_',' ')+'). Warm-up peaked at '+fmt(r.warmup_peak_deg_s,1)+'°/s.'+(r.score.opposite!=null?' Opposite arm changed by up to '+deg(r.score.opposite)+'.':'')+(r.other_contact_steps||r.missing_contact_steps?' Review contact changes.':'');
 $('joint').value=r?.score.active??(k==='left'?16:k==='right'?23:15);
 $('metrics').innerHTML='';$('stamp').textContent='';$('jointScore').textContent='';$('sampleInfo').textContent='';
 if(!r){$('placeholder').hidden=false;plot();return}
 const score=r.score;
 const stats=r.frames?[['Arm RMSE',deg(score.arm)],['Body RMSE',deg(score.body)],['Peak tilt',deg(score.tilt)]]:
   [['Peak tilt',deg(score.tilt)],['Return error',deg(score.return_error)],['Longest gap',fmt(score.gap,0)+' ms']];
 $('metrics').innerHTML=stats.map(([a,b])=>'<div><small>'+a+'</small><b>'+b+'</b></div>').join('');
 $('sampleInfo').textContent=r.samples+' samples · '+(r.frames?'Peak ankle drift '+fmt(score.drift,3)+' mm · Both feet in contact '+score.contact+'%':'Measured only · No controller targets');
 $('download').href='track/'+r.id+'/trace.csv';$('download').download=k+'-'+r.id+'.csv';
 $('time').max=r.duration;$('time').value=r.duration/2;
 const data=await api('track/'+r.id+'/trace.json');
 if(current!==r)return;
 rows=data;show();
}
function show(){
 const r=current;if(!rows.length)return;
 const t=+$('time').value,j=+$('joint').value;
 $('play').textContent=playing?'Ⅱ':'▶';
 $('stamp').textContent=fmt(t,1)+' / '+fmt(r.duration,1)+' s';
 $('pose').hidden=$('phase').hidden=!r.frames;$('placeholder').hidden=true;
 $('angles').hidden=!!r.frames;
 if(!r.frames)drawBody(rows.find(v=>v.t>=t)||rows.at(-1),j);
 if(r.frames){
  $('phase').textContent=sonic(r)?(t<2?'Neutral':t<7?'Reach':t<9?'Hold':t<14?'Return':'Settle'):(t<1?'Neutral':t<3?'Reach':t<5?'Hold':t<7?'Return':'Settle');
  const idx=Math.min(r.frames-1,Math.max(0,Math.round((50*t-1)/3)));
  const path='track/'+r.id+'/'+idx+'.jpg';
  if($('pose').getAttribute('src')!==path)$('pose').src=path;
 }
 $('target').hidden=!r.frames;
 $('jointScore').textContent=r.frames?'RMSE '+deg(r.score.joints[j]):'Peak change '+deg(r.score.travel[j]);
 plot();
}
function drawBody(row,j){
 const g=$('angles').getContext('2d');
 g.fillStyle='#16223b';g.fillRect(0,0,800,600);
 g.fillStyle='#cad6ff';g.font='bold 19px sans-serif';
 g.fillText('MEASURED JOINTS',30,40);
 g.fillText('Pelvis tilt '+deg(row.tilt),549,40);
 const order=[15,16,17,18,19,20,21,0,1,2,3,4,5,12,13,22,23,24,25,26,27,28,6,7,8,9,10,11,14];
 order.forEach((id,i)=>{
  const x=i<15?30:420,y=83+(i%15)*35,a=row.actual[id];
  g.fillStyle=id===j?'#bfbdff':'#f2f5ff';
  g.font=(id===j?'bold ':'')+'18px sans-serif';
  g.fillText(state.joints[id].replaceAll('_',' '),x,y);
  g.fillText(fmt(a,1)+'°',x+277,y);
  g.fillStyle='#3e4b67';g.fillRect(x+192,y-10,76,4);
  g.fillStyle='#999aff';g.fillRect(x+230,y-11,Math.max(-38,Math.min(38,a*38/180)),6)
 })
}
function plot(){
 const c=$('chart'),ctx=c.getContext('2d'),w=c.clientWidth,h=184,d=window.devicePixelRatio||1;
 c.width=w*d;c.height=h*d;ctx.scale(d,d);
 if(!rows.length)return;
 const j=+$('joint').value, vals=rows.flatMap(r=>r.ref?[r.actual[j],r.ref[j]]:[r.actual[j]]);
 const hi=Math.ceil(Math.max(...vals))+1,lo=Math.floor(Math.min(...vals))-1;
 const x=t=>49+(w-67)*t/current.duration,y=v=>12+(h-42)*(hi-v)/(hi-lo);
 ctx.font='12px sans-serif';ctx.fillStyle='#68728c';ctx.lineWidth=1;
 for(let i=0;i<5;i++){
  const v=lo+i*(hi-lo)/4;ctx.fillText(fmt(v,1)+'°',0,y(v)+4);
  ctx.strokeStyle='#e3e7f0';ctx.beginPath();ctx.moveTo(x(0),y(v));ctx.lineTo(w-18,y(v));ctx.stroke();
  ctx.fillText(fmt(current.duration*i/4,1)+'s',x(current.duration*i/4)-12,h-6)
 }
 for(const key of rows[0].ref?['ref','actual']:['actual']){
  ctx.lineWidth=key==='ref'?3:2;ctx.strokeStyle=key==='ref'?'#e18136':'#5146d8';ctx.beginPath();
  rows.forEach(r=>ctx.lineTo(x(r.t),y(r[key][j])));ctx.stroke();
 }
 const t=+$('time').value;ctx.fillStyle='#7784a5';ctx.fillRect(x(t),9,1,h-35);
 const point=rows.find(r=>r.t>=t)||rows.at(-1);
 ctx.beginPath();ctx.arc(x(point.t),y(point.actual[j]),4,0,Math.PI*2);ctx.fillStyle='#5146d8';ctx.fill()
}
function live(){
 const s=state.sample,online=cam.camera==='ssh'&&cam.fresh;
 $('link').textContent=s?'G1 telemetry':'No body signal';$('link').className=s?'liveOn':'';
 $('tilt').textContent=s?'Tilt '+deg(s.tilt):'—';
 $('liveData').innerHTML=[['Left shoulder · roll',16],['Right shoulder · roll',23],['Left shoulder · pitch',15],['Right shoulder · pitch',22]].map(([label,i])=>'<div class="spread">'+label+'<b>'+deg(s?.actual[i])+'</b></div>').join('');
 $('camStatus').textContent=online?'Live · '+cam.seconds+' s':cam.camera;$('camStatus').className=online?'liveOn':'';
 $('rgb').hidden=!online;$('idle').hidden=online;$('idle').textContent=cam.message||'Camera '+cam.camera;
 $('cameraAction').textContent=cam.camera==='offline'?'Connect camera':'Disconnect camera';
 $('cameraAction').disabled=!!cam.busy||!['offline','ssh','replay'].includes(cam.camera);
 $('record').disabled=!s||!!state.busy||pending;$('simulate').disabled=!!state.busy||pending;
 const job=state.runs.find(r=>r.id===state.busy);
 $('record').textContent=job?.source==='passive'?'Recording '+names[job.case]+'…':'Record joints · 16 s';
 $('simulate').textContent=job?.source==='simulation'?'Simulating '+names[job.case]+'…':'Start live simulation';
}
let experimentId='',requesting='',expectedSeq=0;
function simFrame(id,index,seq){
 if(index==null)return;
 const src='track/'+id+'/'+index+'.jpg'+(index===450?'?pause='+seq:'');
 if($('simImage').getAttribute('src')!==src)$('simImage').src=src;
 $('simImage').hidden=false;
}
function experiment(){
 const s=state.simulation;
 if(!s&&!experimentId)return;
 if(s&&experimentId!==s.id){
  playing=false;experimentId=s.id;requesting='';expectedSeq=0;
  $('simImage').hidden=true;
  $('experiment').hidden=false;document.body.classList.add('rehearsal');
  window.scrollTo(0,0);
 }
 const job=state.runs.find(r=>r.id===experimentId);
 $('simMotion').textContent=names[job.case];
 $('pauseSim').hidden=$('stopSim').hidden=!s;
 $('back').hidden=!!s;
 if(!s){
  const stopped=job.status==='stopped';
  $('simStatus').textContent=stopped?(job.reason==='timeout'?'Simulation timed out':'Simulation stopped')+' · Damping finished. Start a new run to repeat.':
    job.status==='completed'?'Simulation complete · Replay saved':'Simulation interrupted · Result unconfirmed';
  $('simClock').textContent=stopped?'Final simulated pose':'Simulation ended';
  if(stopped)simFrame(job.id,job.final_frame);
  return;
 }
 const paused=s.phase==='paused',stopping=s.command.action==='sim-stop'||s.phase==='damping';
 const waiting=requesting||s.command.seq!==s.ack||s.ack<expectedSeq;
 $('pauseSim').disabled=!!waiting||stopping||!['running','paused'].includes(s.phase);
 $('pauseSim').firstElementChild.textContent=paused?'▶  RESUME':'Ⅱ  PAUSE';
 $('pauseSim').lastElementChild.textContent=paused?'Continue simulation':'Freeze simulation';
 $('stopSim').disabled=stopping||requesting==='sim-stop';
 $('simStatus').textContent=s.phase==='unknown'?'Simulator status unknown':
  s.phase==='damping'?'Tracking ended · Simulating damping…':
  stopping||requesting==='sim-stop'?'Stop requested · Waiting for simulator':
  s.phase==='loading'?'Loading simulator…':waiting?'Waiting for simulator…':
  paused?'Simulation paused · Physics frozen':'Simulation running';
 $('simClock').textContent=s.t==null?'Preparing model':s.t<0?'Warm-up · '+fmt(-s.t,1)+' s':fmt(s.t,1)+' / 16.0 s';
 simFrame(s.id,s.frame,s.ack);
}
async function simCommand(action){
 const s=state?.simulation;
 if(!s||s.id!==experimentId)return;
 const abort=new AbortController(),timeout=setTimeout(()=>abort.abort(),1800);
 requesting=action;experiment();
 try{
  const result=await api('track',{action,id:s.id,seq:s.ack},abort.signal);
  if(experimentId===s.id)expectedSeq=Math.max(expectedSeq,result.seq);
 }catch(e){notice('Simulation request unconfirmed. '+e.message)}
 finally{
  clearTimeout(timeout);
  if(experimentId===s.id&&requesting===action)requesting='';
  refresh();
 }
}
$('pauseSim').onclick=()=>simCommand(state.simulation.phase==='paused'?'sim-resume':'sim-pause');
$('stopSim').onclick=()=>simCommand('sim-stop');
$('back').onclick=()=>{
 experimentId='';$('experiment').hidden=true;document.body.classList.remove('rehearsal');plot();
};
let updating=false;
async function refresh(){
 if(updating)return;updating=true;
 const abort=new AbortController(),timeout=setTimeout(()=>abort.abort(),1800);
 try{
  const [next,cs]=await Promise.all([api('track/state',null,abort.signal),api('state',null,abort.signal)]);
  if(next.message&&next.message!==state?.message)notice(next.message);
  cam=cs;state=next;
  experiment();
  const key=JSON.stringify(state.runs);
  if(key!==runKey){
   if(!runKey){
    $('joint').innerHTML=next.joints.map((v,i)=>'<option value="'+i+'">'+v.replaceAll('_',' ')+'</option>').join('');
    await choose(choice)
   }else list();
   runKey=key
  }
  const done=state.runs.find(r=>r.id===wanted&&r.status!=='running');
  if(done){wanted='';if(done.status==='completed')await choose(done.case,done);else if(done.status!=='stopped')notice(done.error||'Run interrupted.')}
  live()
 }catch{
  if(experimentId){
   $('simStatus').textContent='Connection lost · Simulation state unknown';
   $('pauseSim').disabled=true;$('simClock').textContent='No live updates';
  }
  $('link').textContent='Disconnected';$('link').className='';$('record').disabled=true;$('rgb').hidden=true;$('liveData').textContent='Waiting for data';$('tilt').textContent='—';cam=null
 }finally{clearTimeout(timeout);updating=false}
}
async function run(action){
 if(pending||state?.busy)return;
 if(action==='passive'&&!confirm('Record 16 seconds of body data for “'+names[choice]+'”? This only records angles and tilt. The lab operator is responsible for all motion.'))return;
 pending=true;live();
 try{wanted=(await api('track',{action,case:choice,permission:true,interactive:action==='simulation'})).id}
 catch(e){notice(e.message)}
 finally{pending=false;refresh()}
}
$('simulate').onclick=()=>run('simulation');$('record').onclick=()=>run('passive');
$('cameraAction').onclick=async()=>{
 if(!cam)return;
 const start=cam.camera==='offline';
 if(!confirm(start?'Confirm the robot is secured and the lab permits temporarily pausing the camera service. The SSH session will connect automatically.':'Disconnect the camera for both dashboards?'))return;
 try{await api('action',{action:start?'ssh':'close',permission:true});refresh()}catch(e){notice(e.message)}
};
$('motions').onclick=e=>{const k=e.target.closest('[data-case]')?.dataset.case;if(k)choose(k).catch(e=>notice(e.message))};
$('history').onclick=e=>{const r=state.runs.find(r=>r.id===e.target.closest('[data-id]')?.dataset.id);if(r){choose(r.case,r).catch(e=>notice(e.message));window.scrollTo(0,0)}};
$('time').oninput=()=>{playing=false;show()};$('joint').onchange=show;
$('chart').onclick=e=>{if(!rows.length)return;$('time').value=(e.offsetX-49)/($('chart').clientWidth-67)*current.duration;playing=false;show()};
$('play').onclick=()=>{
 if(!rows.length)return;
 playing=!playing;if(+$('time').value>=current.duration||+$('time').value===current.duration/2)$('time').value=0;
 show()
};
let last=performance.now();
setInterval(()=>{
 const now=performance.now();
 if(playing&&rows.length){$('time').value=+$('time').value+(now-last)/1000;if(+$('time').value>=current.duration)playing=false;show()}
 last=now
},60);
setInterval(()=>{if(cam?.camera==='ssh'&&cam.fresh&&$('rgb').complete&&!document.hidden)$('rgb').src='frame?t='+Date.now()},125);
window.addEventListener('resize',plot);
const watch=()=>api('track',{action:'watch'}).catch(e=>notice(e.message));
watch();setInterval(watch,6000);
async function poll(){
 await refresh();
 setTimeout(poll,state?.simulation?90:400);
}
poll();
