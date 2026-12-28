const $=s=>document.querySelector(s);
const app=$('#app'),modal=$('#modal');
const icons={
 play:'<path d="m7 4 13 8-13 8Z" fill="currentColor" stroke="none"/>',
 arrow:'<path d="M5 12h14m-6-6 6 6-6 6"/>',
 back:'<path d="M19 12H5m6-6-6 6 6 6"/>',
 camera:'<rect x="3" y="6" width="18" height="14" rx="3"/><path d="m8 6 2-3h4l2 3"/><circle cx="12" cy="13" r="4"/>',
 video:'<rect x="2" y="5" width="14" height="14" rx="3"/><path d="m16 10 6-4v12l-6-4"/>',
 user:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/>',
 archive:'<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v11h14V9M10 13h4"/>',
 close:'<path d="m6 6 12 12M18 6 6 18"/>',
};
const icon=k=>'<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+icons[k]+'</svg>';
const groups=[
 ['Object recognition','Compare OpenCV and Codex on the can’s position relative to the green sheet.',0,5,'OpenCV + Codex'],
 ['Placement verification','Check whether the can’s entire base appears inside the green sheet.',5,9,'Codex'],
 ['Live Codex via MCP','Ask Codex to inspect one fresh head-camera image through read-only tools.',9,10,'MCP inspection']
];
const trials=['Can on the right','Can on the left','Can absent','Can on the left','Can on the right','Fully on paper','Across the edge','Off the paper','Can absent','Live scene inspection'];
const directions=[
 'Place the red can entirely to the right of the green A4 sheet in the camera view.',
 'Place the red can entirely to the left of the green A4 sheet in the camera view.',
 'Keep the full green sheet in view and remove the can from the scene.',
 'Repeat with the can on the left. Vary its position while keeping both objects fully visible.',
 'Repeat with the can on the right. Leave a visible gap between the can and paper.',
 'Place the can upright with its entire base inside the green sheet.',
 'Set the upright can across an edge of the sheet. Part of its base should be outside.',
 'Place the can entirely off the green sheet. Keep both objects fully visible.',
 'Leave the green sheet visible and remove the can from view.',
 'Show the red can and green sheet. Keep the scene unchanged while Codex requests a fresh view and reports what it sees.'
];
const expectations=['RIGHT','LEFT','ABSENT','LEFT','RIGHT','ON','OFF','OFF','ABSENT',''];
const group=n=>n<5?0:n<9?1:2;
const nums=Array.from(trials.keys());
const pad=i=>String(i).padStart(2,'0');
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const dt=t=>new Date(t*1000).toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'});
let state,filter='all',renderKey='',confirmAction,posting=false,lastFrame=0,noticeTimer;
const historyFor=n=>state.records.filter(r=>r.trial===n);
const best=n=>historyFor(n).find(r=>r.status==='complete')||historyFor(n).find(r=>r.image)||historyFor(n)[0];
const recorded=n=>!!best(n)?.image;
const completed=n=>best(n)?.status==='complete';
const next=ns=>ns.find(n=>!recorded(n))??ns.find(n=>!completed(n))??ns[0];
const label=s=>({complete:'Assessed',running:'Analyzing',failed:'Failed',recorded:'Recorded',pending:'Remaining'}[s]);
const tag=s=>`<span class="tag ${s}">${label(s)}</span>`;
const dest=n=>best(n)?'#record/'+best(n).id:'#trial/'+n;
const link=(url,text,ic='arrow')=>`<a class="link" href="${url}">${text}${icon(ic)}</a>`;
const btn=(a,text,primary=true,disabled=false)=>`<button class="btn ${primary?'main':''}" data-act="${a}" ${disabled?'disabled':''}>${text}</button>`;
const go=(n,text,primary=true)=>`<a class="btn ${primary?'main':''}" href="#trial/${n}">${icon('video')}${text}</a>`;
const cameraName=()=>({ssh:'Camera live',replay:'Practice feed',connecting:'Connecting',restoring:'Restoring',offline:'Camera offline'})[state.camera];
function card([name,copy,start,end,method],i){
 const set=nums.slice(start,end), count=set.filter(recorded).length;
 return `<article class="card">
 <div class="art c${i}"><svg aria-hidden="true"><rect width="100%" height="100%" fill="url(#dots)"/><use href="#art${i}" width="100%" height="100%"/></svg><span class="num">0${i+1}</span></div>
 <section class="inside"><h2>${name}</h2><p>${copy}</p>
 <div class="spread progress"><span><b>${count} / ${set.length}</b> recorded</span><span>${method}</span></div>
 <div class="meter">${set.map(n=>`<i class="${completed(n)?'done':recorded(n)?'saved':''}"></i>`).join('')}</div>
 ${go(next(set),count===set.length?'New attempt':'Launch live view',false)}</section></article>`;
}

function current(){
 const [page,id]=location.hash.slice(1).split('/');
 const r=page==='record'&&state.records.find(v=>v.id===id);
 return {page,r,n:r?r.trial:Number(id)};
}
function render(){
 const {page,r,n}=current();
 document.querySelectorAll('nav a').forEach((el,i)=>el.classList.toggle('active',i===+(page==='records'||!!r)));
 $('#camera').innerHTML=`<i class="dot ${state.camera==='ssh'&&state.fresh?'on':''}"></i>${cameraName()}`;
 $('#account').innerHTML=icon('user')+(state.login?'Signed in':state.busy==='login'?'Signing in…':'<span>Sign in<span class="extra"> to Codex</span></span>');
 app.innerHTML=page==='records'?recordings():(page==='trial'||r)&&nums.includes(n)?work(n,r):dashboard();
}
function notice(message){
 clearTimeout(noticeTimer);
 $('#notice').textContent=message;$('#notice').hidden=false;
 noticeTimer=setTimeout(()=>$('#notice').hidden=true,6500);
}
let fetching=false;
async function refresh(){
 if(fetching)return;
 fetching=true;
 try{
  const data=await fetch('state',{cache:'no-store'});
  if(!data.ok)throw Error();
  const next=await data.json();
  if(next.problem&&next.problem!==state?.problem)notice(next.problem);
  if(next.message&&next.message!==state?.message)notice(next.message);
  state=next;
  const key=JSON.stringify({...state,seconds:null,offset:null,frame:null});
  if(key!==renderKey){renderKey=key;render()}
  if($('#seconds'))$('#seconds').textContent=Math.floor(state.seconds/60)+':'+pad(state.seconds%60)+' left';
 }catch{
  renderKey='';app.innerHTML='<div class="empty panel"><h2>Dashboard disconnected</h2><p>Check that the local server is running. Reconnecting…</p></div>';
 }finally{fetching=false}
}
function ask(title,message,accept,action){
 confirmAction=action;
 modal.innerHTML=`<h2>${title}</h2><p>${message}</p><div class="line">${btn('cancel','Cancel',false)}${btn('confirm',accept)}</div>`;
 modal.showModal();
}
async function send(action,n,id){
 if(posting)return;
 posting=true;
 try{
  const res=await fetch('action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,trial:n,id,permission:true})});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'Request refused.');
  if(action==='ssh')notice('Enter SSH and sudo passwords in the G1 terminal only.');
  if(action==='login')notice('Complete sign-in in the separate Codex window.');
  if(data.id)location.hash='record/'+data.id;
  await refresh();
 }catch(e){notice(e.message)}
 finally{posting=false}
}
document.addEventListener('click',ev=>{
 const a=ev.target.closest('[data-act]')?.dataset.act;
 if(!a||!state)return;
 const {r,n}=current();
 if(a==='cancel')return modal.close();
 if(a==='confirm'){modal.close();return confirmAction()}
 if(a.startsWith('filter:')){filter=a.split(':')[1];return render()}
 if(a==='login'){
  if(state.login)return notice('The separate Codex participant is signed in for this dashboard session.');
  return ask('Sign in to Codex','This opens a separate participant login in Ubuntu. No photo will be sent by signing in.','Open sign-in',()=>send('login'));
 }
 if(a==='camera'){
  if(state.camera!=='offline')return ask('Disconnect the camera?','This ends the preview for all dashboard tabs. For live SSH, the camera service will be restored.','Disconnect',()=>send('close'));
  return ask('Connect the G1 camera?','Confirm the robot is secured and the lab permits pausing the SONIC camera service. Enter SSH and sudo passwords in the Ubuntu terminal only. Keep it open. The service will be restarted on disconnect or after 10 minutes. No frames are saved automatically.','Connect camera',()=>{
   if(!nums.includes(n)||r)location.hash='trial/'+next(nums);
   send('ssh');
  });
 }
 if(a==='replay'||a==='close')return send(a);
 if(a==='save')return ask('Record the next frame?','Confirm local recording is permitted and the scene matches this trial. The next available fresh frame will be saved on this computer. Earlier attempts stay in history.','Save locally',()=>send('save',n));
 if(a==='score'||a==='inspect')return ask('Share one image with Codex?',a==='score'?'Send this saved frame to the separate Codex participant. The expected answer stays local. Scores and the image are kept for review.':'Allow one new head RGB frame to be saved and sent through read-only MCP. Keep this scene in place. No motion tools are exposed.', 'Approve and send',()=>send(a,n,r?.id));
});
window.addEventListener('hashchange',()=>{filter='all';if(state)render();window.scrollTo(0,0)});
setInterval(()=>{
 const im=$('#frame');
 if(im&&im.complete&&state?.fresh){
  im.src='frame?seq='+(++lastFrame);
 }
},100);
refresh();
setInterval(refresh,450);
function queue(set=nums){
 const rows=set.filter(n=>filter==='all'||recorded(n)===(filter==='recorded'));
 return `<section class="panel list"><div class="row heading"><span>Trial</span><span>Experiment</span><span>Scene</span><span>Status</span><span>Action</span></div>
 ${rows.map(n=>`<a class="row" href="${dest(n)}"><span>${pad(n+1)}</span><span><b>${groups[group(n)][0]}</b></span><span>${trials[n]}</span><span>${tag(best(n)?.status||'pending')}</span><span><span class="link">${best(n)?'Review':'Launch'}${icon('arrow')}</span></span></a>`).join('')||'<div class="empty">No trials in this filter.</div>'}</section>`;
}
function dashboard(){
 const count=nums.filter(recorded).length;
 return `<div class="spread intro"><div><h1>Camera experiments</h1><p>3 experiments &nbsp;·&nbsp; ${count} of 10 trials recorded &nbsp;·&nbsp; ${10-count} remaining</p></div>
 ${count===10?'<a class="btn main" href="#records">Review recordings</a>':go(next(nums),count?'Resume trials':'Start first trial')}</div>
 <div class="cards">${groups.map(card).join('')}</div>
 <div class="spread filters"><h2>Trial queue</h2><div class="tabs">${['all','remaining','recorded'].map((f,i)=>`<button data-act="filter:${f}" class="${filter===f?'selected':''}">${['All','Remaining','Recorded'][i]} &nbsp;${[10,10-count,count][i]}</button>`).join('')}</div></div>${queue()}`;
}
function rows(records){
 return `<div class="list panel">${records.map(r=>`<a class="row" href="#record/${r.id}"><span>${r.image?`<img class="thumb" alt="" src="photo/${r.id}">`:icon('archive')}</span><span><b>${pad(r.trial+1)} · ${trials[r.trial]}</b><br><small>${dt(r.created)}</small></span><span>${esc(r.answer?.label||r.report?.slice(0,42)||r.baseline?.label&&'OpenCV · '+r.baseline.label||groups[group(r.trial)][0])}</span><span>${tag(r.status)}</span><span><span class="link">Review ${icon('arrow')}</span></span></a>`).join('')}</div>`;
}
function recordings(){
 const images=state.records.filter(r=>r.image);
 return `<div class="spread intro"><div><h1>Recordings</h1><p>${images.length} saved frame${images.length===1?'':'s'} · ${state.records.length} attempt${state.records.length===1?'':'s'} · Local to this computer</p></div>${go(next(nums),'New trial')}</div>
 <div class="cards">${groups.map(([name,,,],i)=>{
 const first=nums.filter(n=>group(n)===i).map(n=>historyFor(n).at(-1)).filter(Boolean);
 const scores=first.filter(r=>['complete','failed'].includes(r.status));
 const correct=scores.filter(r=>r.correct).length;
 return `<section class="panel side"><h3>${name}</h3><p>${i===2?first.filter(r=>r.status==='complete').length+' / 1 audited inspections':'Codex · '+correct+' / '+scores.length+' first attempts correct'}</p>
 ${i===0?`<p>OpenCV · ${first.filter(r=>r.baseline?.correct).length} / ${first.length} correct</p>`:''}</section>`}).join('')}</div>
 <h2>Attempt history</h2>${state.records.length?rows(state.records):'<div class="empty panel list">No trial frames yet. Launch a trial to capture your first image.</div>'}
 <details class="panel checks" open><summary>Equipment check · 28 Dec 2026</summary><p>G1 head camera confirmed by the operator. Wired SSH captured 257 distinct RGB frames in two tests at 640 × 480 and 9.68–9.99 fps. No images were retained.</p><p>The G1 clock was 124.45 s ahead. The SONIC camera service resumed its restart loop. This historical check is excluded from trial scores.</p></details>`;
}
function stage(r){
 const on=state.camera==='ssh',demo=state.camera==='replay',off=state.camera==='offline';
 const active=on||demo,show=r?.image||!r&&active&&state.fresh;
 return `<section class="panel view"><div class="spread"><span class="line"><i class="dot ${!r&&on&&state.fresh?'on':''}"></i>${r?'Attempt · '+dt(r.created):demo?'Practice · simulated images':'G1 · Head RGB'}</span>
 <small>${r?'Local record':demo?'Unscored':cameraName()}</small></div>
 <div class="stage">${show?`<img alt="${r?'Recorded frame':'Current preview'}" ${r?'src="photo/'+r.id+'"':'id="frame" src="frame"'}>`:
 `<div class="empty">${icon('video')}<h3>${r?'No image received':off?'Camera disconnected':active?'Waiting for fresh frames':cameraName()}</h3>
 <p>${r?'See the attempt details.':off?'Connect the G1 or preview the workflow with simulated images.':active?'Checking the incoming stream…':'Check the G1 terminal on this computer.'}</p>
 ${!r&&off?`<div class="space">${btn('camera','Connect G1 camera')}</div><button class="space" data-act="replay">Preview practice feed</button>`:''}</div>`}</div>
 <div class="spread"><small>${r?'Evidence · '+esc(r.revision):demo?'Practice only · No recording':on?'Wired SSH · <span id="seconds"></span>':'Observation only · Motion disabled'}</small>
 ${r?'<small>Head RGB</small>':!off?'<button data-act="close">Disconnect</button>':''}</div></section>`;
}
function work(n,r){
 const [title,,start,end]=groups[group(n)],mcp=n===9;
 const live=state.camera==='ssh'&&state.fresh;
 let control='';
 if(!r){
  control=`<p>${directions[n]}</p><div class="note">Keep the G1 secured and stationary. Clear hands and people from the frame. Use the camera’s left and right.</div>
  ${mcp&&live&&!state.sync?'<div class="warn">Clock check failed. Ask the lab to synchronize PC2 and Ubuntu before live MCP inspection. No image will be sent.</div>':''}
  ${state.camera==='replay'?'<div class="warn">Simulated preview only. Disconnect to use the real camera.</div>':''}
  ${mcp&&!state.login?btn('login','Sign in to Codex',false,!!state.busy):''}
  ${btn(mcp?'inspect':'save',icon('camera')+(mcp?'Start MCP inspection':'Save frame locally'),true,!live||!!state.busy||mcp&&(!state.login||!state.sync))}
  <p><small>${mcp?'One live observation with separate approval. No motion tools.':'Saves one JPEG on this computer. Codex analysis is optional and requires approval.'}</small></p>`;
 }else{
  const assessment=(name,result)=>result?`<hr><div class="spread"><b>${name}</b><span>${result.label} · ${result.correct??r.correct?'Correct':'Miss'}</span></div><p class="report">${esc(result.cue)}</p><small>${result.elapsed_s??r.elapsed} s</small>`:'';
  control=`<p>${tag(r.status)} ${mcp?'':' &nbsp; Expected · '+expectations[n]}</p>
  ${assessment('OpenCV',r.baseline)}${assessment('Codex',r.answer)}
  ${r.report?`<hr><b>MCP observation verified · ${r.elapsed} s</b><p class="report">${esc(r.report)}</p>`:''}
  ${r.status==='running'?'<p>Waiting for the participant. Keep this scene in place.</p>':''}
  ${r.status==='failed'?`<div class="warn">${esc(r.error)} No automatic retry.</div>`:''}
  ${r.status==='recorded'?btn(state.login?'score':'login',state.login?'Analyze with Codex':'Sign in to analyze with Codex',true,!!state.busy):''}
  <hr>${n<9?go(n+1,'Next trial',false):link('#records','All recordings')}
  <div>${link('#trial/'+n,'New attempt')}</div>`;
 }
 return `<a class="back" href="${r?'#records':'#home'}">${icon('back')}${r?'Recordings':'Experiments'}</a>
 <div class="spread intro"><div><h1>${title}</h1><p>Trial ${n-start+1} of ${end-start} · ${r?'Review':'Live view'}</p></div>
 ${!r&&state.camera==='offline'?btn('replay','Practice preview',false):''}</div>
 ${state.message&&!r?`<div class="warn">${esc(state.message)}</div>`:''}
 <section class="work">${stage(r)}<aside class="panel side"><span class="eyebrow">Trial ${pad(n+1)} / 10</span><h2>${trials[n]}</h2>${control}</aside></section>
 <h2>${r?'Attempts for this trial':'Experiment queue'}</h2>${r?rows(historyFor(n)):queue(nums.slice(start,end))}`;
}
