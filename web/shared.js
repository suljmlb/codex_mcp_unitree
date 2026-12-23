export const $ = id => document.getElementById(id)
export const names = {
  stand: 'Quiet stance', elbow: 'Right elbow', finger: 'Dex3 index finger',
  line: 'Straight walk', arc: 'Quarter turn', ccw: 'Left circle', cw: 'Right circle'
}
export const modes = {demo: 'Demo', sim: 'ROS simulator', real:'Real G1'}
export const descriptions = {
  stand: ['Observe balance in a steady stance. No motion requests are sent.', 'Tilt & yaw drift'],
  elbow: ['Move the right elbow by −10°, hold for 2 seconds and return.', 'Elbow tracking'],
  finger: ['Move the left index base by −8°, hold for 2 seconds and return.', 'Finger tracking'],
  line: ['Walk 50 cm forward, then settle. Measure the distance and sideways drift.', 'Endpoint error'],
  arc: ['Turn 90° left on a 75 cm radius. Finish at the first tape mark.', 'Heading & position'],
  ccw: ['Walk a 75 cm radius loop counterclockwise. Cross A, B and C and return to S.', 'Return error'],
  cw: ['Walk a 75 cm radius loop clockwise. Cross A, B and C and return to S.', 'Return error']
}

const paths = {
  stand:'M12 3v18M5 7h14M4 18h16 M8 11v3m8-3v3',
  elbow:'M4 17h12l4-11M17 5l4 1 1 4M5 11l5-5m-5 0h5v5',
  finger:'M7 13V5a2 2 0 014 0v6-1a2 2 0 014 0v2a2 2 0 014 0v4q0 6-6 6h-1q-3 0-5-3l-4-6a2 2 0 013-2l1 2Z',
  line:'M12 21V3m-6 6 6-6 6 6M6 21h12',
  arc:'M20 20V14A9 9 0 0 0 11 5H4m4-4L4 5l4 4',
  ccw:'M4 11a8 8 0 1 1 1 6M4 5v6h6',
  cw:'M20 11a8 8 0 1 0-1 6m1-12v6h-6',
  terminal:'M4 6l6 6-6 6m8 0h8',copy:'M8 8h12v13H8zM4 16V3h12',
  check:'M4 12l5 5L20 6', external:'M6 18L18 6M7 6h11v11',
  paper:'M5 3h10l4 4v14H5zM14 3v6h5M9 13h6m-6 4h6',
  demo:'M6 4v16l13-8z',sim:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10',
  real:'M7 6h10l4 4v8H3v-8zM8 12v2m8-2v2M12 3v3M8 21h8',
  redo:'M7 7h9a5 5 0 0 1 0 10H5m5-14L6 7l4 4',
}
export function icon(key) {
  return '<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="'+paths[key]+'"/></svg>'
}

export function mast(live=false) {
  const root=live?'../':'./'
  $('mast').innerHTML=`<div class="bar">
    <a class="brand" href="${root}"><svg viewBox="0 0 36 36" aria-hidden="true"><rect width="36" height="36" rx="10" fill="#0f3534"/><g stroke="#83f1c8" fill="none" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M7 23l6-13 5 11 5-11 6 13M14 26h8"/></g></svg>Motion Lab</a>
    <nav><a class="tab" id="setupTab" href="${root}">Setup</a><a id="historyTab" class="tab" href="${root}#history">Run history</a>${live?'<span class="tab on">Monitor</span>':''}</nav>
    <a class="sheet" target="_blank" rel="noopener" href="${root}sheet.pdf">${icon("paper")}Field sheet ${icon("external")}</a>
    <span class="local" id="local">Local session</span></div>`
}

export async function api(path, options={}) {
  const controller = new AbortController()
  const timer = setTimeout(()=>controller.abort(),3500)
  try {
    const r=await fetch(path,{...options,signal:controller.signal})
    if (r.status===403) throw Error("Session expired. Open the current link in the server terminal.")
    const body=await r.json()
    if(!r.ok) throw Error(body.error || "Request failed.")
    return body
  } finally {clearTimeout(timer)}
}
export function statusLabel(s){
  return ({opening:"Opening",preflight:"Checking streams",confirm:"Awaiting confirmation",running:"Running",
    complete:"Complete",interrupted:"Interrupted",aborted:"Aborted",stale:"Data stale",offline:"Disconnected"})[s] || s
}
export function stateBadge(node,s) {
  node.className="badge "+s
  node.textContent=statusLabel(s)
}
export function modeBadge(node,s){
  node.className="badge "+s
  node.textContent=modes[s]
}
export const prettyTime = utc=>new Date(utc).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})
export function txt(tag,content,cls="") {
  const el=document.createElement(tag)
  el.className=cls
  el.textContent=content
  return el
}

// Reference schematics. No measured x/y is inferred from a velocity request.
function route(k,f){
  let path, marks="",start="142,140",point=[142,140],label="", arrow=""
  if(k==="line"){
    path="M142 140V36"
    point=[142,140-104*f]
    label='<path d="M120 36h44M120 140h44M175 36h8m-4 0v104m-4 0h8"/><text x="191" y="93">50 cm</text>'
    arrow="M134 69l8-8 8 8"
  } else {
    const right=k==="cw",arc=k==="arc",r=arc?100:59
    const x=arc?95:142,y=arc?139:90,d=right?-1:1, a=(arc?.5:2)*Math.PI*f
    const at=b=>[x+d*r*Math.cos(b), y-r*Math.sin(b)]
    start=at(0).join(",")
    point=at(a)
    path="M"+Array.from({length:101},(_,i)=>at(i*(arc?.5:2)*Math.PI/100).join(",")).join("L")
    const ax=x+d*r*.707,ay=y-r*.707
    arrow=`M${ax+d*10} ${ay}H${ax}v10`
    label=`<path d="M${x-4} ${y}h8m-4 -4v8M${x} ${y}h${r*d}" stroke-dasharray="2 3"/><text text-anchor="middle" x="${x+(arc?45:0)}" y="${y-10}">R 75 cm</text>`
    const labels=arc?[[x,y-r,'A',-20,3]]:[[x,y-r,'A',-4,-10],[x-d*r,y,'B',-d*18-3,4],[x,y+r,'C',-4,19]]
    marks=labels.map(([u,v,n,dx,dy])=>`<circle cx="${u}" cy="${v}" r="3" fill="white"/><text x="${u+dx}" y="${v+dy}">${n}</text>`).join("")+`<text x="${x+d*(r+15)-3}" y="${y+4}">S</text>`
  }
  return `<g fill="none" stroke="#829ea8" stroke-width="1">${label}</g>
    <g stroke="#77f5cb" fill="none" stroke-width="2.7"><path d="${path}"/><path d="${arrow}"/></g>${marks}
    <circle cx="${start.split(',')[0]}" cy="${start.split(',')[1]}" r="5" fill="#143132" stroke="white" stroke-width="2"/>
    <circle cx="${point[0]}" cy="${point[1]}" r="12" fill="#7ffed4" opacity=".19"/><circle cx="${point[0]}" cy="${point[1]}" r="4" fill="#89ffda"/>`
}
function robot(k){
  const arm = side => `<g transform="translate(144 0) scale(${side} 1)">
    <rect x="28" y="52" width="15" height="14" rx="6"/><path d="M30 69h12l5 24-12 2Z"/>
    <circle cx="42" cy="102" r="6" fill="${k==="elbow"&&side===-1?'#6fffd5':'#284b54'}"/>
    <path d="M38 110l11-2 4 24-9 2Z M45 138l9-2 3 12-5 6-5-4Z"/>
    <path d="M3 115h15l3 28-13 2Z M9 149l11-2 1 9H10Z M9 160h13l4 5H6Z"/></g>`
  return `<g stroke="#607f88" stroke-dasharray="3 5"><path d="M57 25h178M57 166h178M144 9v165M60 98h168"/></g>
    <g stroke="#bad1d6" stroke-width="1.35" fill="#254653" stroke-linejoin="round">
    <rect x="130" y="17" width="28" height="30" rx="11"/><rect x="131" y="25" width="26" height="11" rx="5" fill="#0d242f"/>
    <path d="M137 29h14" stroke="#80ffd8" stroke-width="2.5"/>
    <path d="M125 52h38l6 8-6 24-9 7h-20l-9-7-6-24Z"/>
    <path d="M129 94h30v6h-30zM126 104h36v8h-36Z" fill="#112c39"/>
    ${arm(1)}${arm(-1)}</g>
    <g stroke="#78efcd" fill="none" stroke-width="1.7">
    ${k==='elbow'?'<path d="M100 108L75 120" stroke-dasharray="3 3"/><path d="M94 136Q77 133 72 112m0 0l-4 8m4-8l7 4"/><text x="31" y="99">−10°</text>':'<ellipse cx="144" cy="166" rx="66" ry="9"/><path d="M62 52v91m-4-91h8m-8 91h8M226 52v91m-4-91h8m-8 91h8"/>'}
    </g>`
}
function finger(){
  return `<g stroke="#b9d6df" stroke-width="2" fill="#234554" stroke-linejoin="round">
  <path d="M123 158l-20-43 6-21 75 3 9 40-11 22Z M131 165h44"/><rect x="125" y="104" width="45" height="40" rx="8"/>
  <path d="M111 141L78 128 61 99l13-8 19 24 13-8 M60 94L49 72l12-8 12 23Z"/>
  <rect x="164" y="56" width="18" height="34" rx="5"/><rect x="164" y="19" width="18" height="30" rx="7"/>
  <g stroke="#85f6cf" transform="rotate(-8 131 93)"><rect x="122" y="54" width="18" height="33" rx="5"/>
  <rect x="122" y="20" width="18" height="29" rx="7"/></g><circle cx="131" cy="94" r="4" fill="#87ffd6"/></g>
  <path d="M131 20v65" stroke-dasharray="3 4" stroke="#74ffcf"/><path d="M108 30Q95 33 90 46l-3-9m3 9l9-3" stroke="#86ffdb" fill="none" stroke-width="2"/>
  <text x="61" y="26">−8°</text>`
}
export function schematic(k,f=0){
  return `<svg class="diagram" aria-hidden="true" viewBox="0 0 286 180">${k==='finger'?finger():['stand','elbow'].includes(k)?robot(k):route(k,f)}</svg>`
}
