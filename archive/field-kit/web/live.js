import {$,api,mast,modeBadge,names,prettyTime,schematic,stateBadge,txt} from './shared.js'

mast(true)
const id=location.pathname.split('/').pop()
let initialized=false,joint=false,demo=false,previousFrame='',previousN=0,finalKey=''
const f=(x,d=1,unit='°')=>Number.isFinite(x)?x.toFixed(d)+unit:'—'
const phaseLabel={hold:'Hold',return:'Return',walk:'Walking',extend:'Excursion',baseline:'Baseline',settle:'Settling'}
function chart(el,pts,duration,h,col,expected){
  const data=pts.map(p=>p[col])
  if(expected)data.push(...pts.map(p=>p[expected]))
  const top=Math.max(1,...data),bot=Math.min(0,...data)
  const margin=(top-bot)*.10
  const min=col===3?0:bot-margin,max=top+margin
  const width=560,height=h-39, x=t=>51+t/duration*width,y=v=>12+(max-v)/(max-min)*height
  let svg=''
  const n=col===3?2:4
  for(let i=0;i<=n;i++){
    const value=min+(max-min)*i/n
    svg+='<path d="M51 '+y(value)+'h560" stroke="#e1e8e7"/><text x="41" text-anchor="end" y="'+(y(value)+4)+'">'+f(value,(max-min)>24?0:1)+'</text>'
  }
  for(let i=0;i<6;i++){
    const t=duration*i/5
    svg+='<text text-anchor="middle" y="'+(h-5)+'" x="'+x(t)+'">'+f(t,t%1?1:0,'s')+'</text>'
  }
  const path=k=>pts.map(p=>x(p[0]).toFixed(1)+' '+y(p[k]).toFixed(1)).join('L')
  if(pts.length){
    if(expected)svg+='<path d="M'+path(expected)+'" stroke="#d28332" stroke-dasharray="6 5" fill="none" stroke-width="2.5"/>'
    const last=pts[pts.length-1]
    svg+='<path d="M'+path(col)+'" fill="none" stroke="#008471" stroke-linejoin="round" stroke-width="2.2"/><circle r="4" fill="#008471" cx="'+x(last[0])+'" cy="'+y(last[col])+'"/>'
  }
  el.innerHTML=svg
}
function init(r){
  initialized=true
  const {setup:s}=r
  joint=['finger','elbow'].includes(s.case)
  demo=s.mode==='demo'
  document.title=s.title+' · Monitor'
  $('name').textContent=s.title
  $('which').textContent=names[s.case]+'   /   '+prettyTime(r.start)
  $('description').textContent=s.description||'No description recorded.'
  $('folder').textContent='runs/'+id
  modeBadge($('source'),s.mode)
  $('plotTitle').textContent=joint?'Joint excursion':'Unwrapped yaw'
  $('observation').textContent=demo?'Synthetic':'Measured'
  $('cameraLabel').textContent=demo?'Reference motion':'Head RGB'
  const labels=joint?['Joint excursion','Target','Tracking error','Body tilt']:['Yaw change','Target yaw','Yaw error','Body tilt']
  for(const label of labels){
    const metric=txt('div','','paper metric')
    metric.append(txt('span',label),txt('strong','—'))
    $('metrics').append(metric)
  }
  $('progress').max=r.duration
  const stages=joint?['Baseline','Excursion','Hold','Return','Settle']:['Baseline',s.case==='stand'?'Hold':'Walk','Settle']
  for(const stage of stages)$('steps').append(txt('span',stage))
}
function message(r,s){
  stateBadge($('state'),s)
  $('message').className='notice '+s
  let details={
    opening:'Opening the trial in the terminal.',
    preflight:'Checking controller feedback and the head stream. No requests sent yet.',
    confirm:'Inspect the head preview and review conditions. Confirm only at the running terminal.',
    aborted:'Trial aborted. '+(r.reason||'Check the terminal.'),
    interrupted:'The runner exited without a final record. Check the terminal and robot state.',
    stale:'Telemetry stopped updating. Last recorded values are shown. Check the runner now.',
    running:'Monitor only. Enter in the trial terminal interrupts the client.',
    complete:'Trial complete. Review the recorded measurements below.'
  }[s]||s
  if(demo)details='Synthetic demo · No robot connection. '+(s==='running'?'Press Ctrl-C in the trial terminal to interrupt.':details)
  else if(r.setup.mode==='real' && s!=='complete')details+=' Use the independent physical stop if needed.'
  else if(r.setup.mode==='sim')details='ROS simulator · '+details
  $('message').textContent=details
}
function update(r){
  if(!initialized)init(r)
  const pts=r.points||[], last=pts[pts.length-1]||[]
  const t=last[0]||0, state=r.status==='running'&&r.age>1.5?'stale':r.status
  message(r,state)
  if(r.frame&&!demo&&r.frame!==previousFrame){
    const frame=$('frame')
    frame.onload=()=>{frame.hidden=false;$('preview').hidden=true}
    frame.onerror=()=>{frame.hidden=true;$('preview').hidden=false;$('preview').textContent='Image unavailable';previousFrame=''}
    frame.src='../api/images/'+id+'/'+r.frame
    previousFrame=r.frame
    $('frameTime').textContent=r.frame==='preview.jpg'?'Preview':(state==='running'?'Latest':'Recorded')
  }
  if(state!=='running'&&previousFrame&&previousFrame!=='preview.jpg')$('frameTime').textContent='Recorded'
  if(previousN!==r.n || !previousN){
    previousN=r.n
    const actual=last[joint?2:1], target=last[joint?5:4]
    $('progress').value=Math.min(t,r.duration)
    $('clock').textContent=f(Math.min(t,r.duration),1,' s')+' / '+f(r.duration,1,' s')
    const phase=phaseLabel[r.phase]||'Waiting for samples'
    $('phase').textContent=phase
    for(const el of $('steps').children)el.classList.toggle('active',phase.startsWith(el.textContent))
    const values=[actual,target,actual-target,last[3]]
    $('metrics').querySelectorAll('strong').forEach((el,i)=>{el.textContent=f(values[i],2)})
    $('peak').textContent='Peak '+f(r.peak,2)
    chart($('trace'),pts,r.duration,212,joint?2:1,joint?5:4)
    chart($('tilt'),pts,r.duration,118,3)
    if(demo){
      const u=r.setup.case==='line'?Math.min(1,Math.max(0,(t-3)/(r.duration-6))):Math.max(0,Math.min(1,Math.abs(last[4]||0)/(r.setup.case==='arc'?90:360)))
      $('preview').innerHTML=schematic(r.setup.case,u)
      $('frameTime').textContent='No camera'
    }
    $('quality').replaceChildren()
    for(const [label,val] of [
      ['Samples',r.n||'—'],['Max sample gap',f(r.gap,1,' ms')],
      ['Requested speed',f(r.v,2,' m/s')],['Requested yaw rate',f(r.w,2,' rad/s')]]){
      $('quality').append(txt('dt',label),txt('dd',val))
    }
  }
  if(state==='complete')$('phase').textContent='Complete'
  if(r.stats&&finalKey!==JSON.stringify(r.tape||r.stats)){
    finalKey=JSON.stringify(r.tape||r.stats)
    $('final').hidden=false
    const a=r.stats
    const cells=[['Net yaw',a.net_yaw_deg],['Turn error',a.turn_error_deg],['Yaw RMSE',a.yaw_rmse_deg],['Peak tilt',a.peak_tilt_deg]]
    if(joint)cells.push(['Joint RMSE',a.rmse_deg],['Return error',a.return_error_deg],['Gain',a.gain,'×'])
    $('summary').replaceChildren()
    for(const [label,value,unit] of cells){
      const cell=txt('div','')
      cell.append(txt('span',label),txt('strong',f(value,2,unit)))
      $('summary').append(cell)
    }
    if(r.tape)showTape(r.tape)
    else setupTape(r.setup.case)
  }
}
async function refresh(){
  let wait=220
  try{
    const r=await api('../api/trials/'+id)
    $('local').textContent='Local session'
    $('local').classList.remove('lost')
    update(r)
    if(['complete','aborted','interrupted'].includes(r.status))return
  }catch(e){
    stateBadge($('state'),'offline')
    $('message').className='notice offline'
    $('message').textContent='No live updates. Check the trial terminal. The browser cannot stop the robot. '+e.message
    $('local').textContent='Disconnected'
    $('local').classList.add('lost')
    wait=1400
  }
  setTimeout(refresh,wait)
}
refresh()


function showTape(t){
  $('tapeForm').hidden=true
  $('tape').textContent=(demo?'Demo only · ':'')+'Endpoint error '+f(t.endpoint_error_cm,1,' cm')+
    '  ·  Heading error '+f(t.heading_error_deg,1)+'  ·  '+t.screen+' screen'+(t.intervention?'  ·  Intervention recorded':'')
}
function setupTape(key){
  const form=$('tapeForm'), circle=['ccw','cw'].includes(key)
  $('tapeHint').textContent=(demo?'Practice only. Use example values. ':'Measure only after the site operator has made it safe. ')+
    'Enter signed centimetres from S. Positive X is forward and positive Y is left.'+(circle?' Count consecutive gates from A through C.':'')
  $('gatesLabel').hidden=!circle
  form.elements.gates.required=circle
  form.hidden=false
  const feet=()=>['xl','yl','xr','yr'].map(k=>form.elements[k].valueAsNumber)
  form.oninput=()=>{
    const [xl,yl,xr,yr]=feet(), x=(xl+xr)/2, y=(yl+yr)/2
    $('tapePreview').textContent=Number.isFinite(x+y)?'Midpoint ('+f(x,1,'')+', '+f(y,1,'')+') cm · Each run accepts one score.':'Review values before saving. Each run accepts one score.'
  }
  form.onsubmit=async event=>{
    event.preventDefault()
    $('saveTape').disabled=true
    $('tapeError').hidden=true
    try{
      const data={feet:feet(),gates:circle?form.elements.gates.valueAsNumber:null,intervention:form.elements.intervention.checked}
      showTape(await api('../api/tape/'+id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}))
    }catch(e){
      $('tapeError').textContent=e.message
      $('tapeError').hidden=false
    }finally{$('saveTape').disabled=false}
  }
}
