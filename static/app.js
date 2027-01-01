const $ = id => document.getElementById(id);
const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const clock = b => `${(b >> 1) % 12 || 12}:${b % 2 ? '30' : '00'} ${b < 24 ? 'am' : 'pm'}`;
let session = null, waiting = false;

const bottom = () => { $('log').scrollTop = $('log').scrollHeight; };
const add = node => { $('log').insertBefore(node, $('chips')); bottom(); return node; };
const bubble = m => {
  if (m.kind !== 'fact') return make('p', 'm', m.text);
  const p = make('p', 'm fact'); p.append(make('b', '', m.title), ' ' + m.text); return p;
};
const chips = list => { $('chips').replaceChildren(...list.map(label => { const b = make('button', 'btn', label); b.type = 'button'; b.onclick = () => send({ text: label }, label); return b; })); bottom(); };

function calendar(v) {
  $('doc').textContent = v.doctor;
  $('hint').textContent = v.step === 'time' ? `Pick any dashed time (${v.minutes} min)` : v.field;
  const grid = $('grid'), hours = make('div', 'hrs');
  for (let h = 9; h < 17; h++) hours.append(make('span', 't' + h, h % 12 || 12));
  grid.replaceChildren(make('p'), ...v.calendar.map(d => make('p', '', d.label)), hours, ...v.calendar.map(d => {
    const col = make('div', 'day');
    col.append(make('div', 'ev lunch b24 n2', 'Lunch'), ...d.busy.map(b => make('div', `ev busy b${b} n1`, 'Booked')));
    if (d.mine) col.append(make('div', `ev mine b${d.mine.start} n${d.mine.length}`, d.mine.name));
    else if (v.step === 'time') col.append(...d.free.map(b => {
      const e = make('button', `ev open b${b} n1`, clock(b));
      e.type = 'button'; e.setAttribute('aria-label', `${d.label} at ${clock(b)}`);
      e.onclick = () => send({ slot: { day: d.day, time: `${b >> 1}:${b % 2 ? '30' : '00'}` } }, `${d.label}, ${clock(b)}`);
      return e;
    }));
    return col;
  }));
}

function show(v) {
  session = v.session;
  v.messages.forEach(m => add(bubble(m)));
  chips(v.chips); calendar(v);
  $('ai').textContent = v.ai ? 'AI on' : 'Basic mode, AI off';
  $('none').hidden = v.outbox.length > 0;
  $('out').replaceChildren(...v.outbox.map((row, i) => { const li = make('li', 'd' + i); li.append(...row.map(t => make('span', '', t))); return li; }));
}

async function post(path, body) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error || 'Something went wrong. Please try again.'), { status: r.status });
  return data;
}

async function run(path, body, retry) {
  waiting = true; $('go').disabled = true; chips([]);
  const dots = make('p', 'm', 'One moment…'); dots.id = 'wait';
  const timer = setTimeout(() => add(dots), 350);
  let view, error;
  try { view = await post(path, body); } catch (e) { error = e; }
  clearTimeout(timer); dots.remove(); waiting = false; $('go').disabled = false;
  if (view) return show(view);
  if (error.status === 404) { add(bubble({ text: 'This chat has ended, so here is a new one.' })); return start(); }
  add(bubble({ text: error.status ? error.message : "I can't reach the clinic right now." }));
  const b = make('button', 'btn', 'Try again'); b.type = 'button'; b.onclick = retry; $('chips').replaceChildren(b); bottom();
}
const start = () => run('/api/start', {}, start);
function send(body, label) {
  if (waiting) return;
  add(make('p', 'm me', label));
  const go = () => session ? run('/api/message', { session, ...body }, go) : start();
  go();
}
$('f').onsubmit = e => { e.preventDefault(); const text = $('t').value.trim(); if (!text || waiting) return; $('t').value = ''; send({ text }, text); };
start();
