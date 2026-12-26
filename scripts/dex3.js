const byId = id => document.getElementById(id);
const joints = ['thumb_0', 'thumb_1', 'thumb_2', 'index_0', 'index_1', 'middle_0', 'middle_1'];
for (const name of joints) {
  const row = byId('joints').insertRow();
  const label = document.createElement('th');
  label.scope = 'row';
  label.textContent = name[0].toUpperCase() + name.slice(1).replace('_', ' ');
  row.append(label);
  for (const side of ['left', 'right']) row.insertCell().id = side + '_hand_' + name;
}

let pose;
import('./pose.js').then(module => module.mountPose()).then(model => {
  pose = model;
}).catch(() => { byId('modelMsg').textContent = '3D view unavailable'; });

function status(message, error = false) {
  byId('result').textContent = message;
  byId('result').classList.toggle('error', error);
}

async function stop() {
  try {
    const response = await fetch('/api/action', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{"type":"stop"}'
    });
    if (!response.ok) throw new Error();
  } catch { status('Stop unconfirmed. Use Control-C in the terminal.', true); }
}
byId('stop').onclick = stop;
document.addEventListener('keydown', event => { if (event.key === 'Escape') stop(); });

async function read(path) {
  const response = await fetch('/api/' + path);
  if (!response.ok) throw new Error();
  return response.json();
}

let capture;
async function update() {
  try {
    const [s, rgb] = await Promise.all([read('state'), read('cameras')]);
    byId('clock').textContent = s.time.toFixed(2) + ' s  ·  ' + s.mode;
    byId('record').textContent = 'Video · ' + s.recording.status + ' · ' + s.recording.frames + ' frames';
    for (const [side, hand] of Object.entries(s.hands)) {
      for (const [name, angle] of Object.entries(hand.angles_deg)) {
        const cell = byId(side + '_hand_' + name);
        cell.textContent = angle.toFixed(1) + '°';
        cell.classList.toggle('active', s.checking === cell.id);
      }
    }
    if (rgb.images && capture !== rgb.time) {
      capture = rgb.time;
      for (const [camera, jpeg] of Object.entries(rgb.images)) byId(camera).src = 'data:image/jpeg;base64,' + jpeg;
      byId('capture').textContent = (Object.keys(rgb.images).length === 1 ? 'Head RGB · ' : 'All views · ') + capture.toFixed(2) + ' s';
    }
    if (s.fault || s.fallen) status('Simulation stopped. Check the terminal.', true);
    else if (s.cameraError || s.recording.status === 'error') status('Camera or recording unavailable', true);
    else if (s.checking) status('Checking ' + s.checking.replaceAll('_', ' '));
    else status(s.result.message, s.result.status === 'error');
    pose?.apply(s);
    pose?.highlight(s.checking);
  } catch {
    status('Simulator disconnected · last readings shown', true);
  } finally { setTimeout(update, 100); }
}
update();
