import {$,api,descriptions,icon,mast,modeBadge,modes,names,prettyTime,schematic,stateBadge,txt} from './shared.js'

mast()
let catalog, key='stand', mode='demo', revision=0, lastHistory
const drafts={}
const hints={
  demo:'Synthetic live data. Works offline without ROS or a robot.',
  sim:'Requires an isolated ROS 2 simulator with active WBC and head RGB.',
  real:'Physical hardware. Verify the independent stop, clear area and trained spotter before use.'
}
function invalidate(){
  revision++
  $('command').hidden=true
  $('cmdText').textContent=''
  $('formError').hidden=true
  $('limit').textContent=$('description').value.length+' / 1200'
}
function environment(next){
  mode=next
  for(const btn of $('modes').children) btn.setAttribute('aria-pressed',btn.dataset.mode===mode)
  $('modeHint').textContent=hints[mode]
  $('modeHint').classList.toggle('warning',mode==='real')
  $('headField').hidden=$('head').disabled=mode==='demo'
  invalidate()
}
function select(next,setup){
  drafts[key]={name:$('name').value,description:$('description').value}
  key=next
  const c=catalog.cases[key], i=Object.keys(catalog.cases).indexOf(key)
  for(const btn of $('cases').querySelectorAll('button')) btn.setAttribute('aria-pressed',btn.dataset.key===key)
  $('name').value=setup?.title??drafts[key]?.name??''
  $('name').placeholder=names[key]
  $('description').value=setup?.description??drafts[key]?.description??''
  const [detail,measure]=descriptions[key]
  const specs=c.length?'0.15 m/s max':(key==='stand'?'Read only':'2 s hold')
  $('hero').innerHTML=`<div class="hero-copy"><span class="eyebrow">TEST 0${i+1} &nbsp; / &nbsp; ${c.length?'WALKING':'STATIONARY'}</span><h2>${names[key]}</h2>
    <p>${detail}</p><div class="specs"><span>${c.duration} s</span><span>${specs}</span><span>${measure}</span></div></div>
    <div class="drawing">${schematic(key)}</div>`
  invalidate()
}
function renderHistory(rows){
  if(lastHistory===JSON.stringify(rows))return
  lastHistory=JSON.stringify(rows)
  const list=$('records')
  list.replaceChildren()
  if(!rows.length){
    list.append(txt('h2','No experiments yet'),txt('p','Launch a generated command to see its monitor here.','muted'))
    return
  }
  for(const run of rows){
    const line=txt('article','','record'), info=txt('div','','record-info')
    const link=txt('a',run.setup.title,'run-link')
    link.href='live/'+run.id
    link.target='_blank'
    link.rel='noopener'
    info.append(link,txt('div',names[run.setup.case]+'  ·  '+prettyTime(run.start),'muted'))
    if(run.setup.description)info.append(txt('p',run.setup.description,'notes'))
    const status=txt('span',''), source=txt('span','')
    stateBadge(status,run.status); modeBadge(source,run.setup.mode)
    const reuse=txt('button','Reuse setup','secondary')
    reuse.addEventListener('click',()=>{
      $('head').value=run.setup.head
      select(run.setup.case,run.setup)
      environment(run.setup.mode)
      location.hash='setup'
    })
    const monitor=txt('a','Monitor ','secondary')
    monitor.href=link.href;monitor.target='_blank';monitor.rel='noopener'
    monitor.insertAdjacentHTML('beforeend',icon('external'))
    line.append(info,source,status,reuse,monitor)
    list.append(line)
  }
}
function page(){
  const history=location.hash==='#history'
  $('history').hidden=!history
  $('setup').hidden=history
  $('historyTab').classList.toggle('on',history)
  $('setupTab').classList.toggle('on',!history)
  if(history)refresh()
}
async function refresh(){
  try {
    if(!$('history').hidden)renderHistory(await api('api/history'))
    else await api('api/setup')
    $('local').textContent='Local session'
    $('local').classList.remove('lost')
    $('problem').hidden=true
  }catch(e){disconnected(e)}
}
function disconnected(e){
  $('problem').hidden=false
  $('problem').textContent='Console unavailable. Check the server terminal and reopen its link. '+e.message
  $('local').classList.add('lost')
  $('local').textContent='Disconnected'
}
async function init(){
  catalog=await api('api/setup')
  $('head').value=catalog.head
  for(const [id,c] of Object.entries(catalog.cases)){
    if(id==='stand'||id==='line')$('cases').append(txt('h3',c.length?'Walking':'Stationary','group'))
    const btn=txt('button','')
    btn.dataset.key=id
    btn.innerHTML=`<span class="tile">${icon(id)}</span><span>${names[id]}</span><small>${c.duration.toFixed(1)}s</small>`
    btn.addEventListener('click',()=>select(id))
    $('cases').append(btn)
  }
  for(const btn of $('modes').children){
    btn.insertAdjacentHTML('afterbegin',icon(btn.dataset.mode))
    btn.addEventListener('click',()=>environment(btn.dataset.mode))
  }
  $('generate').insertAdjacentHTML('afterbegin',icon('terminal'))
  $('form').addEventListener('input',invalidate)
  $('form').addEventListener('submit',generate)
  $('copy').addEventListener('click',copy)
  select(key)
  environment(mode)
  window.addEventListener('hashchange',page)
  page()
  setInterval(refresh,4000)
}
async function generate(e){
  e.preventDefault()
  invalidate()
  const rev=revision
  const setup={mode,case:key,head:mode==='demo'?catalog.head:$('head').value.trim(),
    title:$('name').value.trim()||names[key],description:$('description').value}
  $('generate').disabled=true
  try{
    const plan=await api('api/plans',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(setup)})
    if(rev!==revision)return
    $('cmdText').textContent=plan.command
    $('copy').innerHTML=icon('copy')+'Copy'
    modeBadge($('cmdMode'),mode)
    const term=mode==='demo'?'a second terminal':'a second terminal in the controller environment'
    $('cmdHint').textContent='Run in '+term+' on this workstation. A new monitor tab opens. '+
      (mode==='demo'?'This runs a synthetic demo.':key==='stand'?'Standing is observation only.':'Confirm motion in the terminal after preflight.')
    $('command').hidden=false
    $('command').scrollIntoView({block:'nearest'})
  }catch(e){
    if(rev===revision){$('formError').textContent=e.message;$('formError').hidden=false}
  }finally{$('generate').disabled=false}
}
async function copy(){
  try{
    await navigator.clipboard.writeText($('cmdText').textContent)
    $('copy').innerHTML=icon('check')+'Copied'
  }catch{
    const range=document.createRange()
    range.selectNodeContents($('cmdText'))
    const sel=window.getSelection()
    sel.removeAllRanges();sel.addRange(range)
    $('copy').textContent='Ctrl+C'
  }
}
init().catch(disconnected)
