'use strict';
// The ring of windows. The listener decides what happens and sends it here; this page only shows it,
// and answers when a movement that the listener waits for is done.

// Times on the opening's own clock, in ms: the opening screen, then the ring unfolds from UNFOLD to DONE.
const UNFOLD = 2100, SHORT = UNFOLD - 260, DONE = UNFOLD + 1300;
const ICE = '#A6DCEC', AMBER = '#FFC65A', WHITE = '#E5F1F4';
const SIZES = { phone: [135, 300], close: [220, 220], window: [496, 279] };
const COLORS = { phone: AMBER, close: WHITE, window: ICE };
const FULL = { phone: 324, close: 220, window: 1280 };
const PLACES = 8; // Cards stand an eighth of a turn apart, however many there are.

const clamp = (x) => Math.max(0, Math.min(1, x)), mix = (a, b, t) => a + (b - a) * t;
const soft = (t) => 1 - Math.pow(1 - clamp(t), 3), both = (t) => (t = clamp(t)) * t * (3 - 2 * t);
const $ = (id) => document.getElementById(id);
const make = (tag, name = '') => Object.assign(document.createElement(tag), { className: name });

// Writing a style costs time even when nothing changes, so remember what is there.
const written = new WeakMap();
function put(element, values) {
  let old = written.get(element);
  if (!old) written.set(element, (old = {}));
  for (const [key, value] of Object.entries(values)) {
    if (old[key] === value) continue;
    old[key] = value;
    if (key === 'text') element.textContent = value;
    else if (key.startsWith('@')) element.setAttribute(key.slice(1), value);
    else element.style.setProperty(key, value);
  }
}
// The browser prepares only what shows at least a little. FAINT is enough for it, and not for an eye.
const FAINT = 0.002;
const seen = (opacity) => ({ opacity: opacity.toFixed(3), visibility: opacity > 0.001 ? 'visible' : 'hidden' });

let cards = []; // { id, kind, name, about, picture, icon, shape, place, frame, face, glow, shade, shine, sweep, ghosts }
const wrap = (k) => ((k % cards.length) + cards.length) % cards.length;

// mode: off, ring = choosing, item = one thing fills the screen
let mode = 'off', at = 0, lead = 0, full = false, hurry = false, armed = false, waiting = false, warming = false;
let frame = 0, last = 0, busy = false, problemTimer = 0, problem = '';
let v = { beam: 1, wave: 1, ms: 0, pos: 0, speed: 0, flash: 0, zoom: 0 };
let promised = null; // [when, number]: tell the listener once "when" is true

// ---- movement ----

function wake() {
  if (!cards.length) return;
  busy = true;
  if (frame) return;
  last = performance.now();
  frame = requestAnimationFrame(tick);
}

function tick(now) {
  frame = 0; // so that a mistake below can't stop everything for good
  if (!cards.length) return;
  const dt = Math.min(0.034, Math.max(0, now - last) / 1000);
  last = now;
  if (busy) {
    move(dt);
    draw();
    keepPromise();
  } else if (now - painted > 28) paint(now); // the floor never stands still, but then it needs fewer pictures
  frame = busy || mode !== 'off' && floor.there > 0 ? requestAnimationFrame(tick) : 0;
}

function move(dt) {
  const off = mode === 'off', open = mode === 'item' ? 1 : 0;
  const go = (key, to, seconds) => { const by = dt / seconds; v[key] = to > v[key] ? Math.min(to, v[key] + by) : Math.max(to, v[key] - by); };
  if (off) v.ms = Math.max(SHORT, v.ms - dt * 2900);
  else {
    if (v.beam < 1) go('beam', 1, 0.36); else go('wave', 1, 0.8);
    v.ms = Math.min(DONE, v.ms + dt * 1000 * (!full ? 1.5 : hurry && v.ms < UNFOLD ? 6 : 1));
  }
  // The ring is a weight on a spring: quick flicks add up, and it settles with a little swing.
  // It waits while a picture is still going back to its card.
  const to = v.zoom > 0 ? Math.round(v.pos) : at;
  v.speed += ((to - v.pos) * 125 - v.speed * 16) * dt;
  v.pos += v.speed * dt;
  const away = Math.abs(at - v.pos), turning = Math.abs(to - v.pos) > 0.0015 || Math.abs(v.speed) > 0.012;
  if (!turning) { v.pos = to; v.speed = 0; if (at === to) show(cards[wrap(at)]); }
  if (armed && away < 0.05) { armed = false; v.flash = 1; }
  go('flash', 0, 0.6);
  // A forward flick during a turn or the opening waits until its card has arrived.
  const wide = open && away < 0.06 && v.ms > UNFOLD + 650 ? 1 : 0;
  go('zoom', wide, wide ? 0.45 : 0.3);
  busy = turning || to !== at || v.flash > 0 || v.zoom !== open || (off ? v.ms > SHORT : v.ms < DONE || v.wave < 1);
}

function promise(number, when) { promised = [when, number]; }
function keepPromise() {
  if (!promised || !promised[0]()) return;
  const number = promised[1];
  promised = null;
  // Only once this picture is on the screen, not just drawn.
  requestAnimationFrame(() => tell('did', { number }));
}

// ---- drawing ----

/** How far a card is from the front, in cards. Negative is to the left. */
function apart(k, pos = v.pos) {
  const n = cards.length, half = n < PLACES && n % 2 === 0 ? 0.5 : 0;
  let d = wrap(k - pos);
  if (d > n / 2 + half) d -= n;
  // Where a card changes sides it is out of sight, except in a full ring, where both sides meet.
  return [d, n === PLACES ? 1 : clamp((Math.min(n / 2, 4.5) - Math.abs(d - half)) * 2.5)];
}

function spot(d, kind, out, chosen, zoom, swing) {
  const flat = (d * 2 * Math.PI) / PLACES, a = flat + 0.2 * Math.sin(flat), back = (1 - Math.cos(a)) / 2;
  const x = Math.sin(a) * 446 * out * (1 + zoom * 0.7), y = mix(-86, -230 * back, out) + (chosen ? 0 : zoom * 40);
  const turn = (-Math.sin(a) * 30 - swing * 14) * out;
  return [back, `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) scale(${mix(0.1, 1 - 0.55 * back, out).toFixed(4)}) perspective(1000px) rotateY(${turn.toFixed(2)}deg)`];
}

const words = [], corners = [...document.querySelectorAll('#lock i')];

function draw() {
  if (!cards.length) return;
  const n = cards.length, ms = v.ms, part = (from, to) => soft((ms - from) / (to - from)), late = (from, to) => part(UNFOLD + from, UNFOLD + to);
  const zoom = both(v.zoom), calm = clamp(1 - v.zoom * 2.6), front = wrap(Math.round(v.pos)), first = wrap(lead);
  const card = cards[front], phone = card.kind === 'phone', tone = COLORS[card.kind];
  const nearness = clamp(1 - Math.abs(v.pos - Math.round(v.pos)) * 2.6);
  const rush = clamp(Math.abs(v.speed) / 4.2) * late(300, 700), way = Math.sign(v.speed), flash = v.flash * v.flash;
  const swing = Math.max(-1, Math.min(1, v.speed / 6));

  cards.forEach((c, k) => {
    let order = wrap(k - first);
    if (order > n / 2) order = n - order;
    order = Math.min(order, 4);
    const chosen = k === front, out = late(130 + order * 85, 700 + order * 85), [d, shown] = apart(k);
    const [back, place] = spot(d, c.kind, out, chosen, zoom, swing), lit = chosen ? nearness : 0;
    put(c.place, { transform: place, 'z-index': 50 - Math.round(back * 40), ...seen(clamp(out * 1.6) * shown * (chosen ? (v.zoom > 0 ? 0 : 1) : 1 - zoom)) });
    c.place.classList.toggle('floating', chosen && mode === 'ring' && v.zoom === 0 && v.speed === 0 && ms === DONE);
    put(c.shade, { opacity: Math.max(back * 0.74, Math.min(1, Math.abs(d)) * 0.46).toFixed(3) });
    put(c.shine, { display: chosen && v.flash > 0 ? 'block' : 'none' });
    if (chosen) put(c.sweep, { transform: `translateX(${(100 - v.flash * 200).toFixed(1)}%)` });
    put(c.glow, seen(chosen ? clamp(lit * 0.5 + flash * 0.5) : warming ? FAINT : 0));
    // While the ring turns, each window near the front leaves two empty frames behind.
    c.ghosts.forEach((ghost, i) => {
      const behind = i + 1, [far, there] = apart(k, v.pos - way * behind * 0.13 * Math.max(0.5, rush));
      const [b, where] = spot(far, c.kind, 1, false, zoom, swing), on = rush < 0.06 ? 0 : rush * there * (0.62 - behind * 0.2) * clamp(1.1 - b * 1.5);
      put(ghost, on > 0.001 || warming ? { transform: where, 'z-index': 49 - Math.round(b * 40), ...seen(Math.max(on, warming ? FAINT : 0)) } : seen(0));
    });
  });

  // The rings stand upright round the logo, then tip over and become the floor of the carousel.
  const born = full ? part(420, 1100) : part(SHORT - 200, UNFOLD), tip = late(0, 700), R = mix(mix(50, 168, born), 604, tip), tilt = mix(1, 0.298, tip);
  put($('camera'), { color: tone, transform: `scale(${(1 - rush * 0.055 + flash * 0.012).toFixed(4)}) rotate(${(swing * 1.7).toFixed(3)}deg)` });

  // The light under the chosen card, and the brackets that close around it.
  const low = Math.floor(v.pos), between = v.pos - low, s1 = SIZES[cards[wrap(low)].kind], s2 = SIZES[cards[wrap(low + 1)].kind];
  const lock = nearness * late(850, 1250), loose = (1 - lock) * 34 - flash * 8;
  const w = mix(s1[0], s2[0], between) / 2 + 26 + loose, h = mix(s1[1], s2[1], between) / 2 + 14 + loose;
  corners.forEach((corner, i) => {
    const right = i % 2, below = i > 1, x = right ? 640 + w - 32 : 640 - w, y = below ? 416 + h - 32 : 416 - h;
    put(corner, { transform: `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) scale(${right ? -1 : 1},${below ? -1 : 1})`, ...seen(lock * calm) });
  });
  Object.assign(floor, {
    R, tilt, there: born * (1 - zoom * (phone ? 0.6 : 1)), rush, flash, tone, spin: Math.min(ms, UNFOLD) * 0.16, turned: v.pos,
    first: full ? part(500, UNFOLD - 150) : 1, dust: tip, y: mix(330, 404, tip), scale: 1 + zoom * 0.35, shrink: v.flash,
    w, h, pool: lock * calm * (0.55 + flash * 0.45), cone: lock * calm * (0.34 + flash * 0.5), beam: v.beam, wave: v.wave,
  });
  paint(last);

  // The opening screen.
  const boot = full ? 1 - late(-60, 260) : 0;
  put($('boot'), seen(ms > 300 ? boot : 0));
  if (full && boot > 0) {
    put($('mark'), { transform: `scale(${mix(1, 1.5, late(-60, 260)).toFixed(3)})` });
    put($('markPhone'), { '@stroke-dasharray': `${part(500, 1050).toFixed(4)} 2` });
    put($('markNear'), { opacity: part(950, 1150).toFixed(3) });
    put($('markFar'), { opacity: part(1080, 1280).toFixed(3) });
    put($('name'), { opacity: part(800, 1250).toFixed(3), 'letter-spacing': `${mix(26, 1, part(800, 1450)).toFixed(2)}px` });
    put($('hello'), { opacity: part(1150, 1500).toFixed(3) });
  }

  // The words.
  const info = late(800, 1250) * calm, side = phone ? late(800, 1250) : info;
  words.forEach((word, i) => {
    const place = low - 1 + i, far = place - v.pos, about = cards[wrap(place)];
    put(word, { text: about.name, color: COLORS[about.kind], transform: `translateX(${(far * 300).toFixed(1)}px) scale(${(1 - Math.min(1, Math.abs(far)) * 0.4).toFixed(3)})`, ...seen(clamp(1 - Math.abs(far) * 1.25)) });
  });
  put($('kind'), { text: problem || (card.kind === 'close' ? 'Flick forward to put everything away.' : `${card.about}. Flick forward to open.`), ...seen(nearness) });
  $('kind').classList.toggle('problem', !!problem);
  put($('heading'), seen(late(850, 1250) * calm));
  put($('guide'), seen(info));
  put($('clock'), { transform: `translateX(${((1 - side) * -40).toFixed(1)}px)`, ...seen(side) });
  put($('power'), { transform: `translateX(${((1 - side) * 40).toFixed(1)}px)`, ...seen(side) });
  put($('playing'), seen(info)); // the phone's picture needs that place
  $('playing').classList.toggle('rest', info === 0);

  // One thing on its way to the full screen.
  // It is there as soon as the card is, or its large picture would make the first moment stutter.
  if (v.zoom > 0) show(card);
  put($('open'), { background: `rgba(0,0,0,${phone ? 0 : zoom.toFixed(3)})`, ...seen(v.zoom > 0 ? 1 : opened === card && v.speed === 0 ? FAINT : 0) });
  if (opened === card) {
    const wide = FULL[card.kind], grow = mix(SIZES[card.kind][0] / wide, 1, zoom);
    put($('opened'), {
      width: `${wide}px`, 'border-color': tone, 'border-width': `${(mix(2, 0, zoom) / grow).toFixed(2)}px`,
      'border-radius': `${(mix(phone ? 16 : 8, 0, zoom) / grow).toFixed(1)}px`, transform: `translateY(${mix(56, 0, zoom).toFixed(1)}px) scale(${grow.toFixed(4)})`,
    });
  }
  put($('wait'), seen(waiting && v.zoom === 1 ? 1 : 0));
}

// ---- the floor: rings, the light under the front card, and the beam from the phone ----

const canvas = $('floor').getContext('2d'), floor = { there: 0 };
let painted = 0, sharp = 1;

function paint(now) {
  painted = now;
  const f = floor, c = canvas;
  c.setTransform(1, 0, 0, 1, 0, 0);
  c.clearRect(0, 0, c.canvas.width, c.canvas.height);
  if (f.R === undefined) return;
  const stage = () => c.setTransform(sharp, 0, 0, sharp, 80 * sharp, 45 * sharp);
  stage();
  c.translate(640, f.y);
  c.scale(f.scale, f.scale);
  // The length of a dash is part of the way around, or of "length" if that is given.
  const ring = (k, width, dash, offset, opacity, { length = 0, color = ICE, cap = 'butt' } = {}) => {
    const on = clamp(opacity * f.there), a = f.R * k, b = a * f.tilt;
    if (on < 0.004) return;
    const unit = length ? Math.PI * (3 * (a + b) - Math.sqrt((3 * a + b) * (a + 3 * b))) / length : 1;
    c.globalAlpha = on;
    c.strokeStyle = color;
    c.lineWidth = width;
    c.lineCap = cap;
    c.setLineDash(dash.map((part) => part * unit));
    c.lineDashOffset = offset * unit;
    c.beginPath();
    c.ellipse(0, 0, a, b, 0, 0, 2 * Math.PI);
    c.stroke();
  };
  const { rush, flash, spin, turned } = f, by = turned * 331, tail = 60 + rush * 420;
  ring(1, 1.5, f.first < 1 ? [f.first, 2] : [], 0, 0.55, { length: 1 });
  ring(0.985, 14, [104, 40], by * 1.5 - spin * 2, 0.1 + rush * 0.1);
  ring(0.985, 4, [104, 40], by * 1.5 - spin * 2, 0.5 + rush * 0.4);
  ring(0.935, 13, [2, 12], -by - spin * 3, 0.38 + rush * 0.4);
  ring(0.885, 3, [240, 60, 34, 60], -by + spin * 4, 0.6 + rush * 0.4);
  ring(0.885, 5, [26, 974], -now / 7 % 1000, 0.9, { length: 1000, color: WHITE, cap: 'round' });
  ring(1.075, 5, [0.1, 58], -now / 69 % 58.1, 0.55 * f.dust, { cap: 'round' });
  ring(0.5, 8, [1.5, 9], by * 1.2, 0.3);
  ring(0.47, 1.5, [], 0, 0.4);
  ring(1.02, 8, [tail, 5000], -turned * 960, rush, { color: WHITE, cap: 'round' });
  ring(0.8, 6, [tail * 0.8, 5000], -turned * 820 - 500, rush * 0.9, { cap: 'round' });
  ring(0.62, 5, [tail * 0.5, 5000], -turned * 700 - 900, rush * 0.8, { color: AMBER, cap: 'round' });
  ring(mix(1.1, 0.3, f.shrink), 2 + flash * 10, [], 0, flash * 0.9, { color: f.tone });

  stage();
  c.setLineDash([]);
  const light = (gradient, strength) => {
    gradient.addColorStop(0, f.tone + strength);
    gradient.addColorStop(1, f.tone + '00');
    c.fillStyle = gradient;
  };
  if (f.cone > 0.004) {
    const top = 416 - f.h - 56;
    c.globalAlpha = clamp(f.cone);
    light(c.createLinearGradient(0, 572, 0, top), 'B3');
    c.beginPath();
    c.moveTo(640 - f.w * 0.34, 572);
    c.lineTo(640 - f.w - 34, top);
    c.lineTo(640 + f.w + 34, top);
    c.lineTo(640 + f.w * 0.34, 572);
    c.fill();
  }
  if (f.beam > 0 && f.beam < 1) {
    // It comes up from the bottom of the screen, where the phone is, and ends where the logo appears.
    const head = mix(-0.34, 1, soft(f.beam)), y = (part) => 720 - 390 * clamp(part);
    for (const [width, color, strength] of [[16, AMBER, 0.4], [6, '#FFF3D6', 1]]) {
      Object.assign(c, { globalAlpha: strength, strokeStyle: color, lineWidth: width, lineCap: 'round' });
      c.beginPath();
      c.moveTo(640, y(head));
      c.lineTo(640, y(head + 0.34));
      c.stroke();
    }
  }
  if (f.wave > 0 && f.wave < 1) {
    Object.assign(c, { globalAlpha: (1 - f.wave) * 0.9, strokeStyle: AMBER, lineWidth: mix(12, 2, f.wave) });
    c.beginPath();
    c.arc(640, 330, 20 + 760 * soft(f.wave), 0, 2 * Math.PI);
    c.stroke();
  }
  if (f.pool > 0.004) {
    c.globalAlpha = clamp(f.pool);
    c.translate(640, 566);
    c.scale(f.w * 1.25, 34);
    light(c.createRadialGradient(0, 0, 0, 0, 0, 1), 'D9');
    c.fillRect(-1, -1, 2, 2);
  }
}

// ---- the cards ----

const loading = new Set();

/** What is on a card: a picture of the window, or else its icon. */
function face(card, large = false) {
  const box = make('div', 'face');
  if (card.icon) box.append(Object.assign(make('img', 'icon'), { src: card.icon, alt: '' }));
  else if (card.kind !== 'window') box.append(...sign(card.kind));
  if (card.kind === 'window') box.append(Object.assign(make('p'), { textContent: card.app || card.name }));
  if (!card.picture) return box;
  const [w, h] = card.shape, fits = card.kind === 'phone' ? h > w : w / h > 1.2 && w / h < 2.4;
  let best = -1;
  // First the icon, then the small picture, then the large one: whichever is there.
  [card.picture, large && card.large].filter(Boolean).forEach((src, i) => {
    const view = Object.assign(make('img', fits ? 'view' : 'view whole'), { src, alt: '' });
    const ready = view.decode().then(() => { if (i > best) { best = i; box.replaceChildren(view); } }, () => {});
    loading.add(ready);
    ready.then(() => loading.delete(ready));
  });
  return box;
}

function sign(kind) {
  const svg = kind === 'close'
    ? '<svg width="216" height="216" viewBox="0 0 216 216" fill="none" stroke="#E5F1F4"><circle cx="108" cy="108" r="92" stroke="#6F909B" stroke-width="2" stroke-dasharray="3 9"/><path d="M78 78l60 60M138 78l-60 60" stroke-width="7" stroke-linecap="round"/></svg>'
    : '<svg width="76" height="76" viewBox="0 0 54 54" fill="none" stroke="#E5F1F4" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path transform="rotate(-18 18 30)" d="M12 13h12a3 3 0 0 1 3 3v25a3 3 0 0 1-3 3H12a3 3 0 0 1-3-3V16a3 3 0 0 1 3-3z"/><path stroke="#FFC65A" d="M30 19a11 11 0 0 1 7 10"/><path stroke="#FFC65A" d="M33 10a20 20 0 0 1 13 18"/></svg>';
  const box = make('div');
  box.innerHTML = svg;
  return [box.firstChild];
}

function build(card) {
  const [w, h] = SIZES[card.kind], place = make('div', `card ${card.kind}`), frame = make('div', 'frame');
  const box = { left: `${640 - w / 2}px`, top: `${416 - h / 2}px`, width: `${w}px`, height: `${h}px` };
  card.face = face(card);
  card.shade = make('div', 'shade');
  card.sweep = make('div', 'sweep');
  card.shine = make('div', 'shine');
  card.glow = make('div', 'glow');
  frame.append(card.face);
  card.shine.append(card.sweep);
  place.append(card.glow, frame, card.shade, card.shine);
  put(place, box);
  card.ghosts = [1, 2].map(() => { const ghost = make('div', `ghost ${card.kind}`); put(ghost, { ...box, ...seen(0) }); return ghost; });
  place.onclick = () => pick(card);
  $('cards').append(...card.ghosts, place);
  return Object.assign(card, { place, frame });
}

/** Takes the listener's list. Cards that stay keep their elements, so nothing flickers. */
function deal(list) {
  const before = new Map(cards.map((c) => [c.id, c]));
  cards = list.map((card) => {
    const old = before.get(card.id);
    if (!old) return build(card);
    before.delete(card.id);
    const changed = old.picture !== card.picture || old.icon !== card.icon;
    // What the list doesn't mention is gone: a minimised window has no picture any more.
    Object.assign(old, { picture: undefined, large: undefined, icon: undefined, shape: undefined }, card);
    if (changed) refresh(old);
    return old;
  });
  for (const gone of before.values()) { gone.place.remove(); gone.ghosts.forEach((g) => g.remove()); }
}

function refresh(card) {
  const next = face(card);
  card.face.replaceWith(next);
  card.face = next;
  if (opened === card) { opened = null; show(card); }
}

let opened = null;
function show(card) {
  if (opened === card) return;
  opened = card;
  $('opened').replaceChildren(face(card, true));
}

const nextFrame = () => new Promise((done) => requestAnimationFrame(done));

/** Waits until everything has been drawn once, which takes longer than any time after that. */
async function warm() {
  await Promise.race([Promise.all(loading), new Promise((done) => setTimeout(done, 500))]);
  for (let i = 0; i < 3; i++) await nextFrame();
}

// ---- the words around it ----

function greet() {
  const hour = new Date().getHours(), windows = cards.filter((c) => c.kind === 'window').length;
  const day = hour < 5 || hour >= 18 ? 'evening' : hour < 12 ? 'morning' : 'afternoon';
  const here = windows ? `${windows} window${windows > 1 ? 's' : ''} and your phone are here.` : 'Your phone is here.';
  put($('hello'), { text: `Good ${day}. ${here}` });
}

function clock() {
  const now = new Date(), twelve = new Intl.DateTimeFormat(navigator.language, { hour: 'numeric' }).resolvedOptions().hour12;
  const hour = twelve ? now.getHours() % 12 || 12 : now.getHours();
  put($('time'), { text: `${hour}:${String(now.getMinutes()).padStart(2, '0')}` });
  const name = (options) => now.toLocaleDateString('en', options);
  put($('date'), { text: `${name({ weekday: 'long' })}, ${now.getDate()} ${name({ month: 'long' })}` });
}

function tellAround({ laptop, phone, wifi, playing }) {
  const rows = [['Laptop battery', laptop && `${laptop}%`], ['Phone battery', phone && `${phone}%`, 'phone'], ['Wi-Fi', wifi]];
  $('power').replaceChildren(...rows.filter(([, value]) => value).flatMap(([what, value, look]) => [
    Object.assign(make('dt'), { textContent: what }), Object.assign(make('dd', look), { textContent: value })]));
  $('playing').hidden = !playing;
  $('track').textContent = playing || '';
}

function explain(text) {
  clearTimeout(problemTimer);
  problem = text || '';
  if (problem) problemTimer = setTimeout(() => { problem = ''; draw(); }, 9000);
}

// ---- talking with the listener ----

const tell = (what, about) => fetch(what, { method: 'POST', body: JSON.stringify(about) }).catch(() => {});

const orders = {
  // The ring as it will be, while the window is still see-through. "start" then begins the opening.
  async open(order) {
    Object.assign(v, { beam: 1, wave: 1, ms: DONE, pos: order.at, speed: 0, flash: 0, zoom: 0 });
    mode = 'ring'; full = hurry = armed = waiting = false; warming = true; at = lead = order.at; opened = null;
    explain('');
    deal(order.cards);
    show(cards[wrap(at)]);
    greet();
    clock();
    draw();
    await warm();
    tell('did', { number: order.number });
  },
  start(order) {
    full = order.full; warming = false;
    Object.assign(v, { beam: 0, wave: 0, ms: full ? 0 : SHORT - 150 });
    draw();
    wake();
  },
  hurry() { hurry = true; },
  turn(order) {
    explain('');
    // Before there is a ring to turn, it simply unfolds around another card.
    if (v.ms < UNFOLD) v.pos = lead = order.at; else armed = true;
    at = order.at;
    draw();
    wake();
  },
  enter(order) {
    mode = 'item'; waiting = !!order.waiting;
    promise(order.number, () => v.zoom === 1);
    wake();
  },
  // Mostly sent while the page is out of sight: its picture has to be the new one when it comes back.
  async prepare(order) {
    deal(order.cards);
    Object.assign(v, { ms: DONE, beam: 1, wave: 1, pos: order.at, speed: 0, flash: 0, zoom: order.zoomed ? 1 : v.zoom });
    at = lead = order.at; mode = 'item'; waiting = false;
    explain(order.problem);
    clock();
    draw();
    await warm();
    tell('did', { number: order.number });
  },
  back(order) {
    mode = 'ring'; waiting = false;
    explain(order.problem);
    promise(order.number, () => v.zoom === 0);
    wake();
  },
  close(order) {
    mode = 'off'; full = false; armed = false; waiting = false; lead = at;
    promise(order.number, () => v.ms < UNFOLD + 900);
    wake();
  },
  // The page stays open out of sight, but what it showed is private.
  forget() {
    cancelAnimationFrame(frame);
    frame = 0; busy = false; promised = null; opened = null;
    deal([]);
    $('opened').replaceChildren();
    for (const word of [...words, $('kind')]) put(word, { text: '' });
    explain('');
    tellAround({});
  },
  picture(order) {
    const card = cards.find((c) => c.id === order.id);
    if (card) { Object.assign(card, order); refresh(card); }
  },
  around: tellAround,
};

new EventSource('orders').onmessage = (event) => {
  const order = JSON.parse(event.data);
  orders[order.do](order);
};

function pick(card) {
  const by = Math.round(apart(cards.indexOf(card), at)[0]);
  tell('key', by ? { do: 'turn', by } : { do: 'forward' });
}
const KEYS = { ArrowRight: { do: 'turn', by: 1 }, ArrowLeft: { do: 'turn', by: -1 }, Enter: { do: 'forward' }, ' ': { do: 'forward' }, Escape: { do: 'close' } };
addEventListener('keydown', (event) => {
  event.preventDefault(); // F5 would load the page again, without its cards
  if (KEYS[event.key] && !(event.ctrlKey || event.altKey || event.metaKey) && (!event.repeat || event.key.startsWith('Arrow'))) tell('key', KEYS[event.key]);
});
let mouse = 0;
addEventListener('mousemove', (event) => {
  if (!event.movementX && !event.movementY) return; // a window that opens under the mouse also says this
  document.body.classList.add('mouse');
  clearTimeout(mouse);
  mouse = setTimeout(() => document.body.classList.remove('mouse'), 2000);
});
addEventListener('contextmenu', (event) => event.preventDefault());

function fit() {
  const scale = Math.min(innerWidth / 1280, innerHeight / 720);
  $('stage').style.transform = `scale(${scale})`;
  sharp = scale * devicePixelRatio; // so that the floor has as many dots as the screen
  Object.assign(canvas.canvas, { width: Math.round(1440 * sharp), height: Math.round(810 * sharp) });
  paint(performance.now());
}
addEventListener('resize', fit);
fit();
setInterval(clock, 5000);
for (let i = 0; i < 4; i++) words.push($('titles').appendChild(make('div')));
