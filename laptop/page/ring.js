'use strict';
// The ring of windows. The listener decides what happens and sends it here; this page only shows it,
// and answers when a movement that the listener waits for is done.
//
// What it looks like: the screen is black, and one plane of light, always at the same angle, cuts
// everything. The card in front is whole. All others are cut in two, and their halves have slipped
// along the cut. With every step of the ring the plane runs over the screen the way the flick went.

// Times on the opening's own clock, in ms: the opening screen, then the ring unfolds from UNFOLD to DONE.
const UNFOLD = 2100, SHORT = UNFOLD - 260, DONE = UNFOLD + 1300;
// As in ring.css. page: what everything stands on. ink: words, and light at its brightest. panel: a card without
// a picture. back: what a picture fades to when it stands aside. rim: the edge of the card in front.
const DARK = { page: '#000000', ink: '#FFFFFF', panel: '#14181A', back: '#000000', soft: '#A3AEB3', off: '#343B3E', rim: null, phone: '#FF3A0D', window: '#9BE4FF', close: '#FFFFFF' };
const LIGHT = { page: '#FFFFFF', ink: '#000000', panel: '#E1E8EB', back: '#D9E1E5', soft: '#566166', off: '#C3CCD0', rim: '#C3CCD0', phone: '#EB2E00', window: '#007AAB', close: '#000000' };
let colors = DARK;
// size: of the card in front. full: how wide it is when it fills the screen. reach: how far the ring
// goes to the sides, because a narrow card in front lets its neighbours come closer.
// cuts: how much of the edge is cut off [upper left, lower right], in front and aside.
const KINDS = {
  phone: { size: [162, 360], full: 324, reach: 500, cuts: [[22, 22], [26, 26]] },
  close: { size: [275, 275], full: 275, reach: 530, cuts: [[42, 42], [42, 42]] },
  window: { size: [630, 354], full: 1280, reach: 612, cuts: [[7, 34], [16, 58]] }, // its name is up there
};
const PLACES = 8; // Cards stand an eighth of a turn apart, however many there are.
const SLANT = 0.22, LEAN = `skewX(${(-Math.atan(SLANT) * 180 / Math.PI).toFixed(3)}deg)`; // px to the right for every px up
const MIDDLE = 299, FLOOR = 362, DEEP = 120; // the middle of the front card, and of the ring on the floor with half its height
const TITLE = 132; // px, the letters of a name that fits

const clamp = (x) => Math.max(0, Math.min(1, x)), mix = (a, b, t) => a + (b - a) * t;
const soft = (t) => 1 - Math.pow(1 - clamp(t), 3), both = (t) => (t = clamp(t)) * t * (3 - 2 * t);
const step = (x, by = 0.02) => (Math.round(x / by) * by).toFixed(3); // a change too small to see is not drawn
const blend = (a, b, t) => `rgb(${[1, 3, 5].map((i) => Math.round(mix(parseInt(a.slice(i, i + 2), 16), parseInt(b.slice(i, i + 2), 16), t)))})`;
const leaning = (x, y) => x + SLANT * (360 - y); // where the plane that stands at x half way up the screen is at height y
const path = (points) => 'M' + points.map((p) => p.map((x) => x.toFixed(1)).join(' ')).join('L') + 'z';
const polygon = (points) => `polygon(${points.map((p) => p.map((x) => x.toFixed(1) + 'px').join(' ')).join()})`;
/** Stretches a .solid to a slanted strip from y1 to y2. x is its left edge at the height "middle". */
const strip = (x, y1, y2, width, middle = 360) =>
  `translate(${(x + SLANT * (middle - y1)).toFixed(1)}px,${y1.toFixed(1)}px) ${LEAN} scale(${(Math.max(0, width) / 100).toFixed(4)},${((y2 - y1) / 100).toFixed(4)})`;
/** Hides a part on both sides, in %, along the plane of light. */
const wipe = (hidden, height) => {
  if (hidden < 0.05) return 'none';
  const far = SLANT * (height / 2 + 30), corner = (at, by, y) => `calc(${at.toFixed(2)}% + ${by.toFixed(1)}px) ${y}px`;
  return `polygon(${[corner(hidden, far, -30), corner(100 - hidden, far, -30), corner(100 - hidden, -far, height + 30), corner(hidden, -far, height + 30)]})`;
};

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

let cards = []; // { id, kind, name, about, picture, icon, shape, place, gap, halves, view, sign, loud, aside, wide }
const wrap = (k) => ((k % cards.length) + cards.length) % cards.length;

// mode: off, ring = choosing, item = one thing fills the screen
let mode = 'off', at = 0, lead = 0, full = false, hurry = false, armed = false, waiting = false, warming = false;
let frame = 0, last = 0, busy = false, problemTimer = 0, problem = '';
let landed = 0, way = 0; // the card that the flash belongs to, and where the last flick went: -1 left, 1 right
let v = { beam: 1, wave: 1, ms: 0, pos: 0, speed: 0, flash: 0, zoom: 0, kick: 1 };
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
  frame = busy || mode !== 'off' && floor.seen > 0 ? requestAnimationFrame(tick) : 0;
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
  go('kick', 1, 0.19);
  // A forward flick during a turn or the opening waits until its card has arrived.
  const wide = open && away < 0.06 && v.ms > UNFOLD + 650 ? 1 : 0;
  go('zoom', wide, wide ? 0.45 : 0.3);
  busy = turning || to !== at || v.flash > 0 || v.kick < 1 || v.zoom !== open || (off ? v.ms > SHORT : v.ms < DONE || v.wave < 1);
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

/** Where a card is. All of them stand on the ring on the floor; the one in front hangs in the middle. */
function spot(d, [w, h], out, spread, zoom = 0, swing = 0) {
  const flat = (d * 2 * Math.PI) / PLACES, a = flat + 0.2 * Math.sin(flat), back = (1 - Math.cos(a)) / 2, side = Math.sin(a);
  const near = Math.min(1, Math.abs(d)), aside = both(near), grown = mix(1, out, clamp(near * 8));
  const scale = mix(0.1, (1 - 0.36 * aside) * (1 - 0.5 * back), grown);
  // From the second neighbour on, a card stops at the edge of the screen.
  const free = side * spread, held = mix(free, Math.sign(free) * Math.min(Math.abs(free), 632 - 0.365 * scale * w), clamp(Math.abs(d) - 1));
  const foot = FLOOR + DEEP * Math.cos(a) - 12 - 52 * back * clamp(1 - Math.abs(side) * 1.7);
  const x = held * out * (1 + zoom * 0.7), y = (foot - (scale * h) / 2 - MIDDLE) * aside * out + (d === 0 ? 0 : zoom * 40);
  const turn = mix(Math.sign(d) * 86 * clamp((PLACES / 2 - Math.abs(d)) * 4), side * 36 - swing * 14, grown);
  return { back, side, near, scale, x: 640 + x, place: `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) scale(${scale.toFixed(4)}) perspective(1150px) rotateY(${turn.toFixed(2)}deg)` };
}

/** The cut edges of the front card, as planes: how far each is from its middle, half its height, and the cuts. */
function edges({ size: [w, h], full: wide, cuts }, zoom = 0) {
  const tall = mix(h, 720, zoom) / 2, bites = cuts[0].map((c) => mix(c, 0, zoom) + 4 * zoom * (1 - zoom) * Math.max(0, 2 * tall * SLANT - c));
  return [bites.map((c) => mix(w, wide, zoom) / 2 - c + SLANT * tall), tall, bites];
}

const copy = (id) => document.importNode($(id).content, true).firstElementChild;
$('veil').append(copy('cross'));
const planes = [...$('planes').children], veils = [...$('veil').children], jaws = [0, 1].map(() => make('div', 'solid'));
const words = [0, 1].map(() => {
  const word = make('div', 'word'), parts = { word, ink: make('div', 'ink'), line: make('div', 'line'), about: make('span', 'about'), act: make('span', 'act') };
  parts.line.append(parts.about, parts.act);
  word.append(parts.ink, parts.line);
  $('heading').append(word);
  return parts;
});
let beyond = 6; // how far the screen goes on above and below the stage

function draw() {
  if (!cards.length) return;
  const n = cards.length, ms = v.ms, part = (from, to) => soft((ms - from) / (to - from)), late = (from, to) => part(UNFOLD + from, UNFOLD + to);
  const zoom = both(v.zoom), calm = clamp(1 - v.zoom * 2.6), low = Math.floor(v.pos), between = v.pos - low, off = Math.abs(v.pos - Math.round(v.pos));
  const front = wrap(Math.round(v.pos)), goal = wrap(at), first = wrap(lead), card = cards[front], kind = KINDS[card.kind], phone = card.kind === 'phone';
  const nearness = clamp(1 - off * 2.6), flash = v.flash * v.flash, swing = Math.max(-1, Math.min(1, v.speed / 6)), start = late(300, 700);
  const spread = mix(KINDS[cards[wrap(low)].kind].reach, KINDS[cards[wrap(low + 1)].kind].reach, between);

  // The plane of light on its way over the screen. It fades where it leaves, and many flicks at once must not flicker.
  const sweeping = between > 0.04 && between < 0.96 && (armed || v.flash === 0 || Math.abs(at - v.pos) > 0.15), sweep = 1400 - (1520 * (between - 0.06)) / 0.88;
  const damp = sweeping ? clamp(1.7 - Math.abs(v.speed) / 9) : 0, leave = clamp(((v.speed < 0 ? between : 1 - between) - 0.05) * 9) * clamp(Math.abs(v.speed) / 1.2);
  put($('sweep'), { transform: `translateX(${sweep.toFixed(1)}px) ${LEAN} scaleX(${Math.sign(v.speed) || 1})`, ...seen(sweeping ? start * calm * leave * mix(0.4, 1, damp) : warming ? FAINT : 0) });

  // Arriving: the halves slam together, the seam flashes, and from there two planes run out,
  // light the picture up, and stay behind as its cut edges.
  if (!armed) landed = goal;
  const slam = (k) => (armed && k === goal ? 0 : k === landed ? clamp((1 - v.flash) / 0.2) : 1);
  const landing = (k) => (v.zoom > 0 ? 1 : armed && k === goal ? 0 : k === landed ? both((0.82 - v.flash) / 0.3) : 1);
  const knock = v.flash > 0 && v.flash < 0.8 ? Math.pow(v.flash / 0.8, 5) * Math.cos((1 - v.flash / 0.8) * 22) : 0;
  const [sides, tall, bites] = edges(kind, zoom), rest = edges(kind)[0];
  // The first card comes out of the block of light, if there is one.
  const block = full && v.wave > 0 && ms < UNFOLD + 900 ? clamp(1 - Math.abs(v.pos - lead) * 6) : 0;
  let veil = 0, veiled = false;

  cards.forEach((c, k) => {
    let order = wrap(k - first);
    if (order > n / 2) order = n - order;
    order = Math.min(order, 4);
    const { size } = KINDS[c.kind], close = c.kind === 'close', chosen = k === front, out = late(130 + order * 85, 700 + order * 85), [d, there] = apart(k), far = Math.abs(d);
    const is = spot(d, size, out, spread, zoom, swing), rising = chosen && start < 1, loose = k === goal && (armed || v.flash > 0) ? 1 : clamp(far * 8);
    const comes = clamp(out * 1.6), fade = there * (!chosen ? comes * clamp(1 - v.zoom * 1.5) : v.zoom > 0 ? 0 : start === 0 ? comes * loose : mix(1, comes, loose));
    put(c.place, { transform: is.place, 'z-index': 50 - Math.round(is.back * 40), visibility: fade > 0.004 ? 'visible' : 'hidden' });
    if (fade <= 0.004) return;
    const aside = is.near >= 0.5;
    if (c.aside !== aside) { c.aside = aside; dress(c); }
    const open = chosen ? start * clamp(1 - (far - 0.04) * 8) * landing(k) : 0;
    const hit = damp * Math.exp(-Math.pow((is.x - sweep) / 150, 2)), glare = Math.max(hit, chosen ? flash : 0);
    // The halves slip along the cut, and a little apart.
    const slip = Math.max(both(is.near / 0.5) * 30, far < 0.9 ? (1 - slam(k) * slam(k)) * 32 : 0) + hit * 34, long = slip / Math.hypot(1, SLANT);
    const gap = 0.56 * long * (1 + SLANT * SLANT), through = rising && loose < 0.3; // then the block of light shows behind it
    put(c.gap, { transform: strip((size[0] - gap) / 2, 0, size[1], gap, size[1] / 2), visibility: gap > 0.4 && !through ? 'inherit' : 'hidden' });
    c.halves.forEach((half, i) => {
      const to = i ? 1 : -1, facing = to * is.side < 0; // the half that looks at the front card is lit
      const behind = (Math.sign(v.speed) || 1) * (is.x + (to * is.scale * size[0]) / 4 - sweep), swept = damp * leave * clamp((behind + 50) / 60) * clamp(1.4 - (Math.max(0, behind) / 440) * 1.4);
      const inner = mix(0.76, 0.18, is.back) * c.loud, outer = mix(0.32, 0.08, is.back) * c.loud;
      const base = mix(0.72, mix((inner + outer) / 2, facing ? inner : outer, clamp(Math.abs(is.side) * 2.2)), Math.min(1, is.near * 2.2)) * (close ? 0.2 : 1);
      const lit = Math.max(base, swept) * (1 - open * 0.4) * (rising ? loose : 1);
      if (open > 0) veil = 1 - lit;
      const x = to * long * (SLANT + 0.28), y = to * long * (0.28 * SLANT - 1);
      put(half.box, { transform: `translate(${step(x, 0.5)}px,${step(y, 0.5)}px)` });
      put(half.back, { visibility: through ? 'hidden' : 'inherit', opacity: colors === LIGHT ? step(fade) : 1 }); // black on black needs no fading
      put(half.view, { opacity: step(open > 0 ? fade : lit * fade) });
      if (half.cross) put(half.cross, { opacity: open > 0 ? '0' : step(0.9 * mix(1, 0.5, is.back) * fade, 0.04) });
      const shine = Math.max(glare, (facing ? 1 : 0.5) * (1 - is.back * 0.55)) * clamp((1 - open) * 1.6) * (rising ? loose : 1) * fade;
      put(half.edge, { opacity: step(shine, 0.04), 'background-color': blend(colors[c.kind], colors.ink, Math.round(glare * 12) / 12) });
    });
    if (chosen) {
      // What the planes have not reached yet is still dark, or still a part of the block.
      const hidden = open > 0 && open < 1;
      veiled = hidden;
      if (hidden) {
        const look = { opacity: step(veil), background: through && block > 0 ? colors.phone : colors.page };
        // A little larger than the card, or its edges would show.
        const [w, h] = size, over = (from, to) => strip(w / 2 + 1 + from, 0, h + 2, to - from, h / 2 + 1);
        put($('veil'), { transform: is.place, left: `${640 - w / 2 - 1}px`, top: `${MIDDLE - h / 2 - 1}px`, width: `${w + 2}px`, height: `${h + 2}px` });
        put(veils[0], { ...look, transform: over(-rest[0] - 2, -rest[0] * open) });
        put(veils[1], { ...look, transform: over(rest[1] * open, rest[1] + 2) });
        put(veils[2], { opacity: close ? step(0.9 * (1 - open), 0.04) : '0' });
      }
    }
  });
  put($('veil'), { visibility: veiled ? 'visible' : 'hidden' });
  put($('camera'), { transform: `translateX(${(way * knock * 14).toFixed(1)}px) scale(${(1 + flash * 0.014 - Math.sin(v.kick * Math.PI) * 0.045).toFixed(4)})` });

  // The two planes that hold the front card. They come as one line, cross the whole screen while they
  // open, and draw back to its cuts. Just outside of them it is black, so that the card stands free.
  const middle = mix(MIDDLE, 360, zoom), x = spot(apart(front)[0], kind.size, 1, spread).x + SLANT * (middle - 360), opened = start * clamp(1 - (off - 0.04) * 8) * landing(front);
  const left = x - sides[0] * opened, right = x + sides[1] * opened, wide = 3 + flash * 3, top = -beyond, bottom = 720 + beyond;
  const whole = Math.max(clamp((v.flash - 0.3) / 0.3), ms < DONE ? 1 - late(620, 950) : 0, clamp(v.zoom * 8));
  const strong = (start > 0 ? 1 : 0) * (v.flash > 0.5 && front === landed ? 1 : clamp(opened * 6)) * clamp((1 - v.zoom) * 6) * (card.kind === 'close' && ms === DONE ? clamp(v.flash * 5) : 1);
  const glow = { ...seen(strong), background: blend(colors[card.kind], colors.ink, Math.round(flash * 12) / 12) };
  put(planes[0], { ...glow, transform: strip(left - wide / 2, mix(middle - tall, top, whole), mix(middle - tall + bites[0] / SLANT, bottom, whole), wide) });
  put(planes[1], { ...glow, transform: strip(right - wide / 2, mix(middle + tall - bites[1] / SLANT, top, whole), mix(middle + tall, bottom, whole), wide) });
  put($('planes'), { 'z-index': v.zoom > 0 ? 70 : 60 }); // under the words while the ring shows
  $('planes').classList.toggle('burn', !busy && mode === 'ring');
  const free = opened > 0 && zoom < 1;
  put($('moat'), { visibility: free ? 'visible' : 'hidden', ...(free && { transform: strip(left - 16, middle - tall - 14, Math.min(middle + tall + 4, FLOOR + DEEP - 5), right - left + 32) }) });

  Object.assign(floor, { seen: late(200, 900) * (1 - zoom), rx: spread * 0.98, y: FLOOR - 9 * clamp((spread - 530) / 82), opened, sweep: sweeping ? sweep : null, tone: glow.background });
  paint(last);
  begin(ms, part, late, start, block);

  // The words.
  const info = late(800, 1250) * calm, side = phone ? late(800, 1250) : info, name = late(750, 1200);
  put($('heading'), { opacity: calm.toFixed(3), visibility: name > 0 && calm > 0 ? 'visible' : 'hidden', 'clip-path': wipe(50 - 50 * name, 180) });
  // The plane rewrites the name: on one side of it stands the old one, on the other the new one,
  // and both slip along the cut like the halves of a window.
  const cut = [leaning(sweep, 486), leaning(sweep, 666)];
  for (const place of sweeping ? [low, low + 1] : [Math.round(v.pos), Math.round(v.pos) + 1]) {
    const word = words[((place % 2) + 2) % 2], c = cards[wrap(place)], shows = sweeping || place === Math.round(v.pos), old = place === low, wrong = shows && !sweeping && problem;
    if (!shows && !warming) { put(word.word, seen(0)); continue; }
    const by = sweeping ? 22 * (old ? -both(between * 1.6) : both((1 - between) * 1.6)) : 0, tone = colors[c.kind];
    put(word.word, { ...seen(shows ? 1 : FAINT), '@aria-hidden': !shows, 'clip-path': !sweeping ? 'none' : old ? polygon([[-200, 0], [cut[0], 0], [cut[1], 180], [-200, 180]]) : polygon([[cut[0], 0], [1480, 0], [1480, 180], [cut[1], 180]]) });
    put(word.ink, { text: c.name, 'font-size': `${c.wide > 1200 ? Math.max(72, Math.floor((TITLE * 1200) / c.wide)) : TITLE}px`, transform: `translate(${(by * SLANT).toFixed(1)}px,${(-by).toFixed(1)}px)`, color: wrap(place) === front ? glow.background : tone });
    put(word.line, { opacity: sweeping ? nearness.toFixed(3) : 1 });
    put(word.about, { text: wrong || (c.about ? `${c.about}.` : '') });
    put(word.act, { text: c.kind === 'close' ? 'Flick forward to put everything away.' : 'Flick forward to open.', 'background-color': tone });
    word.word.classList.toggle('problem', !!wrong);
  }
  put($('guide'), seen(info));
  const down = `translateY(${((1 - side) * -40).toFixed(1)}px)`;
  put($('clock'), { transform: down, ...seen(side) });
  put($('playing'), { opacity: calm.toFixed(3) }); // a long name would run onto the phone
  put($('power'), { transform: down, ...seen(side) });
  $('playing').classList.toggle('rest', side === 0);

  // One thing on its way to the full screen. Two black strips next to the planes cut its corners off.
  // It is there as soon as the card is, or its large picture would make the first moment stutter.
  if (v.zoom > 0) show(card);
  put($('open'), { background: `rgb(from var(--page) r g b / ${phone ? 0 : zoom.toFixed(3)})`, ...seen(v.zoom > 0 ? 1 : shown === card && v.speed === 0 ? FAINT : 0) });
  if (shown === card) {
    put($('opened'), { left: `${640 - kind.full / 2}px`, width: `${kind.full}px`, transform: `translateY(${mix(MIDDLE - 360, 0, zoom).toFixed(1)}px) scale(${mix(kind.size[0] / kind.full, 1, zoom).toFixed(4)})` });
    const grown = mix(kind.size[0] / kind.full, 1, zoom);
    jaws.forEach((jaw, i) => {
      const width = bites[i] + 16, from = (i ? right : left - width) + SLANT * (360 - middle) - 640; // where it is on the stage
      put(jaw, { visibility: zoom < 1 ? 'inherit' : 'hidden', transform: strip(kind.full / 2 + from / grown, -1, 721, width / grown) });
    });
  }
  put($('wait'), seen(waiting && v.zoom === 1 ? 1 : 0));
}

/** The opening: a line cuts the black from below, the cut opens to a block of light, and the block becomes the first card. */
function begin(ms, part, late, start, block) {
  const strike = v.beam > 0 && (v.beam < 1 || start === 0 && v.wave < 0.2) && !(full && v.wave > 0), bottom = 720 + beyond;
  put($('beam'), { visibility: strike ? 'visible' : 'hidden' });
  if (strike) {
    const tip = mix(bottom, -beyond - 8, Math.pow(v.beam, 1.4)), ray = (y, wide) => path([[leaning(640, tip), tip], [leaning(640, y) + wide, y], [leaning(640, y) - wide, y]]);
    put($('beam').children[0], { '@d': ray(bottom, 5) });
    put($('beam').children[1], { '@d': ray(tip + 230, 2.4) });
  }
  const boot = full ? 1 - late(-60, 200) : 0, words = seen(boot > 0.03 && ms > 300 ? 1 : warming || boot > 0.03 ? FAINT : 0);
  put($('block'), seen(block || (warming ? FAINT : 0)));
  put($('outside'), words);
  put($('inside'), words);
  if (block) openBlock(ms);
  else if (!warming) put($('inside'), { 'clip-path': 'inset(50%)' }); // or its words would show before the light is there
  if (boot === 0) return;
  put($('mark'), { opacity: boot.toFixed(3) });
  put($('markPhone'), { '@stroke-dasharray': `${part(500, 1050).toFixed(4)} 2` });
  put($('markNear'), { opacity: part(950, 1150).toFixed(3) });
  put($('markFar'), { opacity: part(1080, 1280).toFixed(3) });
  const uncover = (from, to, height) => ({ 'clip-path': wipe(50 * (1 - part(from, to) * boot), height) });
  document.querySelectorAll('.name').forEach((name) => put(name, uncover(780, 1250, 340)));
  document.querySelectorAll('.hello').forEach((hello) => put(hello, uncover(1150, 1550, 32)));
}

/** The block of light: first a cut that opens over the whole screen, then the shape of the first card. */
function openBlock(ms) {
  const bottom = 720 + beyond, { size: [w, h], cuts } = KINDS[cards[wrap(lead)].kind], corner = outline(w, h, cuts[0]), wide = 4 + 206 * soft(v.wave * 1.7), shut = both((ms - UNFOLD) / 330);
  const points = [[-1, -beyond], [1, -beyond], [1, 540], [1, bottom], [-1, bottom], [-1, 180]].map(([to, y], i) =>
    [mix(leaning(640 + to * wide, y), 640 + corner[i][0] - w / 2, shut), mix(y, MIDDLE + corner[i][1] - h / 2, shut)]);
  put($('block').children[0], { '@d': path(points) });
  put($('inside'), { 'clip-path': polygon(points) });
}

// ---- the ring on the floor: one thin line, that exists where light falls on it ----

const canvas = $('floor').getContext('2d'), floor = { seen: 0 };
let painted = 0, sharp = 0;

function paint(now) {
  painted = now;
  const { seen: on, rx, y, opened, sweep, tone } = floor, c = canvas;
  c.setTransform(1, 0, 0, 1, 0, 0);
  c.clearRect(0, 0, c.canvas.width, c.canvas.height);
  if (!on) return;
  c.setTransform(sharp, 0, 0, sharp, 620 * sharp, (y - 226) * sharp);
  const point = (degrees) => { const a = (degrees * Math.PI) / 180; return [rx * Math.sin(a), DEEP * Math.cos(a)]; };
  const hit = sweep === null ? 0 : (Math.asin(Math.max(-1, Math.min(1, (sweep - 640) / rx))) * 180) / Math.PI, lines = Array.from({ length: 7 }, () => new Path2D());
  for (let d = -88; d < 88; d += 4) { // from the left end of the ring along its front to the right one
    const lit = Math.max(Math.exp(-(d * d) / 1500) * Math.max(0.25, opened), sweep === null ? 0 : Math.exp(-((d - hit) * (d - hit)) / 420));
    const line = lines[Math.round(lit * clamp((86 - Math.abs(d + 2)) / 24) * 6)];
    line.moveTo(...point(d));
    line.lineTo(...point(d + 4));
  }
  Object.assign(c, { strokeStyle: tone, lineWidth: 2.5 });
  c.setLineDash([]);
  lines.forEach((line, i) => { if (i) { c.globalAlpha = (i / 6) * on; c.stroke(line); } });
  // A glint runs around it all the time.
  const unit = Math.PI * (3 * (rx + DEEP) - Math.sqrt((3 * rx + DEEP) * (rx + 3 * DEEP))) / 1000;
  Object.assign(c, { globalAlpha: on * 0.7, strokeStyle: colors.ink, lineWidth: 2, lineDashOffset: -(235 + (now / 6) % 1000) * unit });
  c.setLineDash([30 * unit, 970 * unit]);
  c.beginPath();
  c.ellipse(0, 0, rx, DEEP, 0, 0, 2 * Math.PI);
  c.stroke();
}

// ---- the cards ----

const loading = new Set(), later = (work) => { loading.add(work); work.finally(() => loading.delete(work)); };
const lines = (id) => [...$(id).content.querySelectorAll('path')].map((line) => new Path2D(line.getAttribute('d')));
const [CROSS] = lines('cross'), SIGN = lines('sign');

const outline = (w, h, [a, b]) => [[a, 0], [w, 0], [w, h - b / SLANT], [w - b, h], [0, h], [0, a / SLANT]];
/** The two halves of a card. The left one goes on under the right one, or the closed card would show a seam. */
function halves(w, h, [a, b]) {
  const top = w / 2 + SLANT * h / 2, low = w / 2 - SLANT * h / 2;
  return [[[a, 0], [top + 1.5, 0], [low + 1.5, h], [0, h], [0, a / SLANT]], [[top, 0], [w, 0], [w, h - b / SLANT], [w - b, h], [low, h]]];
}

/** How a picture is fitted: cut off at the bottom and the sides if it has nearly the right shape, or else shown whole. */
const fills = (kind, [w, h]) => (kind === 'phone' ? h > w : w / h > 1.2 && w / h < 2.4);

/** Draws what is on a card: a picture of the window, or else its icon. */
function fill(c, card, w, h) {
  const { view, sign, kind } = card;
  c.fillStyle = kind === 'close' ? colors.close : kind === 'phone' && !view ? colors.phone : colors.panel;
  c.fillRect(0, 0, w, h);
  if (kind === 'close') {
    c.fillStyle = colors.page;
    c.scale(1.25, 1.25);
    c.fill(CROSS);
  } else if (view) {
    const wide = view.naturalWidth, high = view.naturalHeight, crop = fills(kind, card.shape || [wide, high]), k = (crop ? Math.max : Math.min)(w / wide, h / high);
    // The listener made it as large as the card, so its dots have to meet those of the screen.
    const dots = Math.min(2, sharp), snap = (x) => Math.round(x * dots) / dots, size = Math.abs(k * dots - 1) < 0.005 ? 1 / dots : k;
    c.imageSmoothingQuality = 'high';
    c.drawImage(view, snap((w - wide * size) / 2), crop ? 0 : snap((h - high * size) / 2), wide * size, high * size);
  } else if (kind === 'phone') {
    c.translate(w / 2 - 54, h / 2 - 54);
    c.scale(2, 2);
    c.lineWidth = 3.6;
    SIGN.forEach((line, i) => {
      c.save();
      if (!i) { c.translate(18, 30); c.rotate(-Math.PI / 10); c.translate(-18, -30); }
      c.strokeStyle = i ? '#FFF' : '#000';
      c.stroke(line);
      c.restore();
    });
  } else {
    if (sign) c.drawImage(sign, w / 2 - 48, h / 2 - 72, 96, 96);
    Object.assign(c, { font: "400 26px Saira, 'Segoe UI', sans-serif", fillStyle: colors.ink, textAlign: 'center', textBaseline: 'middle' });
    const text = [...(card.app || card.name)], cut = () => text.slice(0, end).join('') + (end < text.length ? '\u2026' : '');
    let end = text.length;
    while (end && c.measureText(cut()).width > w * 0.86) end--;
    c.fillText(cut(), w / 2, h / 2 + (sign ? 55 : 0));
  }
}

/** Cuts everything around a shape away. Drawing inside of it instead would leave a dark line along its edges. */
function trim(c, shape) {
  c.globalCompositeOperation = 'destination-in';
  c.fill(shape);
  c.globalCompositeOperation = 'source-over';
}

/** Draws the halves of a card. From then on they are only moved, and made brighter or darker, until the
 * card comes to the front or leaves it: its cuts are others there. */
function dress(card) {
  const { size: [w, h], cuts } = KINDS[card.kind], dots = Math.min(2, sharp);
  halves(w, h, cuts[card.aside ? 1 : 0]).forEach((points, i) => {
    const half = card.halves[i], xs = points.map(([x]) => x), x1 = Math.floor((Math.min(...xs) - 2) * dots), x2 = Math.ceil((Math.max(...xs) + 2) * dots), y1 = Math.floor(-2 * dots), y2 = Math.ceil((h + 2) * dots);
    const shape = new Path2D(path(points)), shadow = new Path2D(path(points.map(([x, y], n) => [i && (n === 0 || n === 4) ? x + 1.5 : x, y]))), on = (element, work) => {
      Object.assign(element, { width: x2 - x1, height: y2 - y1 });
      // Places and sizes in parts of a px would be rounded, and the cut would show on the closed card.
      put(element, { transform: `scale(${1 / dots}) translate(${x1}px,${y1}px)` });
      const c = element.getContext('2d');
      c.setTransform(dots, 0, 0, dots, -x1, -y1);
      work(c);
    };
    on(half.back, (c) => { c.fillStyle = colors.back; c.fill(shadow); }); // what shines through the closed cut would show as a line
    on(half.view, (c) => {
      c.save();
      fill(c, card, w, h);
      c.restore();
      if (colors.rim && !card.aside) { Object.assign(c, { strokeStyle: colors.rim, lineWidth: 2 }); c.stroke(new Path2D(path(outline(w, h, cuts[0])))); }
      trim(c, shape);
      if (card.aside) { Object.assign(c, { strokeStyle: colors[card.kind], lineWidth: 1.6, globalAlpha: Math.min(1, 0.8 / card.loud) }); c.stroke(shape); }
    });
    if (half.cross) on(half.cross, (c) => { c.save(); c.fillStyle = colors.ink; c.scale(1.25, 1.25); c.fill(CROSS); c.restore(); trim(c, shape); });
  });
}

const tiny = Object.assign(make('canvas'), { width: 16, height: 9 }).getContext('2d', { willReadFrequently: true });
/** Bright pictures, or dark ones on a white page, are held back while they stand aside, so that nothing outshines the card in front. */
function loudness(view) {
  tiny.drawImage(view, 0, 0, 16, 9);
  const dots = tiny.getImageData(0, 0, 16, 9).data;
  tiny.clearRect(0, 0, 16, 9); // nothing of a window may stay
  let light = 0;
  for (let i = 0; i < dots.length; i += 4) light += dots[i] * 0.3 + dots[i + 1] * 0.59 + dots[i + 2] * 0.11;
  light /= 144 * 255;
  return 1 - 0.4 * clamp(((colors === LIGHT ? 1 - light : light) - 0.35) / 0.4);
}

/** Gets the pictures of a card. Until they are here it looks as before. */
function look(card) {
  const { picture, icon } = card, load = async (src) => {
    if (!src) return null;
    const image = Object.assign(new Image(), { src, alt: '' });
    return image.decode().then(() => image, () => null);
  };
  later(Promise.all([load(picture), load(icon)]).then(([view, sign]) => {
    if (card.picture !== picture || card.icon !== icon || !cards.includes(card)) return;
    Object.assign(card, { view, sign, loud: view && card.kind === 'window' ? loudness(view) : 1 });
    dress(card);
    if (shown === card) { shown = null; return show(card); }
  }));
}

/** Puts a card where the dots of its pictures meet the dots of the screen. */
function seat(card) {
  const [w, h] = KINDS[card.kind].size, snap = (x) => Math.round(x * sharp) / sharp, box = { left: `${snap(640 - w / 2)}px`, top: `${snap(MIDDLE - h / 2)}px`, width: `${w}px`, height: `${h}px` };
  put(card.place, box);
}

function build(card) {
  const [w, h] = KINDS[card.kind].size, place = make('div', 'card'), gap = make('div', 'solid');
  const pair = [0, 1].map(() => {
    const half = { box: make('div', 'half'), back: make('canvas'), view: make('canvas'), edge: make('div', 'solid edge') };
    if (card.kind === 'close') half.cross = make('canvas');
    half.box.append(half.back, half.view, ...(half.cross ? [half.cross] : []), half.edge);
    put(half.edge, { transform: strip(w / 2 - 3, 0, h, 6, h / 2) });
    return half;
  });
  place.append(gap, ...pair.map((half) => half.box));
  place.onclick = () => pick(card);
  $('cards').append(place);
  Object.assign(card, { place, gap, halves: pair, view: null, sign: null, loud: 1, aside: false });
  seat(card);
  dress(card);
  return card;
}

/** Takes the listener's list. Cards that stay keep their elements, so nothing flickers. */
function deal(list) {
  const before = new Map(cards.map((c) => [c.id, c])), fresh = [];
  cards = list.map((card) => {
    const old = before.get(card.id);
    if (!old) { fresh.push(build(card)); return card; }
    before.delete(card.id);
    if (old.picture !== card.picture || old.icon !== card.icon) fresh.push(old);
    // What the list doesn't mention is gone: a minimised window has no picture any more.
    return Object.assign(old, { picture: undefined, large: undefined, icon: undefined, shape: undefined }, card);
  });
  for (const card of cards) put(card.place, { '@role': 'button', '@aria-label': card.name });
  fresh.forEach(look);
  for (const gone of before.values()) gone.place.remove();
  measure();
}

/** Finds out how much room each name needs. */
function measure() {
  const rulers = cards.map((card) => Object.assign(make('span', 'ink ruler'), { textContent: card.name }));
  $('heading').append(...rulers);
  rulers.forEach((ruler, i) => { cards[i].wide = ruler.offsetWidth; });
  rulers.forEach((ruler) => ruler.remove());
}

/** What fills the screen: first the picture from the card, then the large one. Returns when that is there. */
let shown = null;
function show(card) {
  if (shown === card) return;
  shown = card;
  let ready;
  const box = make('div', `face ${card.kind}`), crop = (image) => fills(card.kind, card.shape || [image.naturalWidth, image.naturalHeight]);
  const view = (image) => { image.className = crop(image) ? 'view' : 'view whole'; box.replaceChildren(image); box.className = 'face'; };
  if (card.view) view(card.view.cloneNode());
  else if (card.kind !== 'window') box.append(copy(card.kind === 'phone' ? 'sign' : 'cross'));
  else {
    if (card.icon) box.append(Object.assign(make('img', 'icon'), { src: card.icon, alt: '' }));
    box.append(Object.assign(make('p'), { textContent: card.app || card.name }));
  }
  if (card.large) {
    const large = Object.assign(new Image(), { src: card.large, alt: '' });
    ready = large.decode().then(() => view(large), () => {});
    later(ready);
  }
  $('opened').replaceChildren(box, ...jaws);
  return ready;
}

/** Puts on the light or the dark look. What is drawn already gets its new colours too. */
function wear(light) {
  if (colors === (light ? LIGHT : DARK)) return;
  colors = light ? LIGHT : DARK;
  document.documentElement.classList.toggle('light', light);
  write();
  for (const card of cards) { card.loud = card.view && card.kind === 'window' ? loudness(card.view) : 1; dress(card); }
}

/** The big name of the opening screen, as a picture like everything that moves. */
function write() {
  for (const name of document.querySelectorAll('.name')) {
    Object.assign(name, { width: Math.round(1280 * sharp), height: Math.round(340 * sharp) });
    const c = name.getContext('2d');
    c.setTransform(sharp, 0, 0, sharp, 640 * sharp, 314 * sharp);
    Object.assign(c, { font: '900 ultra-condensed 400px Saira', textAlign: 'center', fillStyle: name.parentElement.id === 'inside' ? colors.page : colors.ink });
    c.scale(888 / c.measureText('flickCast').width, 1);
    c.fillText('flickCast', 0, 0);
  }
}

const nextFrame = () => new Promise((done) => requestAnimationFrame(done));
const letters = document.fonts.load(`900 ${TITLE}px Saira`).then(() => { write(); measure(); cards.forEach((c) => c.view || dress(c)); })
  .catch(() => {}); // the ring opens without it too, in another font

/** Waits until everything has been drawn once, which takes longer than any time after that. */
async function warm() {
  await Promise.race([Promise.all([letters, ...loading]), new Promise((done) => setTimeout(done, 500))]);
  draw();
  for (let i = 0; i < 3; i++) await nextFrame();
}

// ---- the words around it ----

function greet() {
  const hour = new Date().getHours(), windows = cards.filter((c) => c.kind === 'window').length;
  const day = hour < 5 || hour >= 18 ? 'evening' : hour < 12 ? 'morning' : 'afternoon';
  const here = windows ? `${windows} window${windows > 1 ? 's' : ''} and your phone are here.` : 'Your phone is here.';
  document.querySelectorAll('.hello').forEach((hello) => put(hello, { text: `Good ${day}. ${here}` }));
}

function clock() {
  const now = new Date(), twelve = new Intl.DateTimeFormat(navigator.language, { hour: 'numeric' }).resolvedOptions().hour12;
  const hour = twelve ? now.getHours() % 12 || 12 : now.getHours();
  put($('time'), { text: `${hour}:${String(now.getMinutes()).padStart(2, '0')}` });
  const name = (options) => now.toLocaleDateString('en', options);
  put($('date'), { text: `${name({ weekday: 'long' })}, ${now.getDate()} ${name({ month: 'long' })}` });
}

function tellAround({ laptop, phone, wifi, playing, clock = true }) {
  $('clock').hidden = !clock;
  const facts = [['Laptop battery', laptop, ''], ['Phone battery', phone, 'phone'], ['Wi-Fi', wifi, 'words']];
  $('power').replaceChildren(...facts.filter(([, value]) => value).map(([what, value, look]) => {
    const fact = make('div'), number = look !== 'words', shows = Object.assign(make('dd', look), { textContent: number ? `${value}%` : value });
    if (number) shows.style.setProperty('--level', `${value}%`);
    fact.append(Object.assign(make('dt'), { textContent: what }), shows);
    return fact;
  }));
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
    Object.assign(v, { beam: 1, wave: 1, ms: DONE, pos: order.at, speed: 0, flash: 0, zoom: 0, kick: 1 });
    mode = 'ring'; full = hurry = armed = waiting = false; warming = true; at = lead = order.at; shown = null;
    wear(!!order.light);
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
    if (v.ms < UNFOLD) v.pos = lead = order.at; else if (order.at !== at) { armed = true; way = Math.sign(at - order.at); }
    at = order.at;
    draw();
    wake();
  },
  enter(order) {
    mode = 'item'; waiting = !!order.waiting; v.kick = 0;
    promise(order.number, () => v.zoom === 1);
    wake();
  },
  // Mostly sent while the page is out of sight: its picture has to be the new one when it comes back.
  async prepare(order) {
    wear(!!order.light);
    deal(order.cards);
    Object.assign(v, { ms: DONE, beam: 1, wave: 1, pos: order.at, speed: 0, flash: 0, zoom: order.zoomed ? 1 : v.zoom, kick: 1 });
    at = lead = order.at; mode = 'item'; armed = waiting = false;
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
    frame = 0; busy = false; promised = null; shown = null;
    deal([]);
    $('opened').replaceChildren();
    for (const { ink, about } of words) { put(ink, { text: '' }); put(about, { text: '' }); }
    explain('');
    tellAround({});
  },
  picture(order) {
    const card = cards.find((c) => c.id === order.id);
    if (card) { Object.assign(card, order); look(card); }
  },
  around: tellAround,
  skip: (order) => hand(order.number, drawSkip, order),
  hint: (order) => hand(order.number, drawHint, order),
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
  const scale = Math.min(innerWidth / 1280, innerHeight / 720), dot = (x) => Math.round(x * devicePixelRatio) / devicePixelRatio;
  $('stage').style.transform = `translate(${dot((innerWidth - 1280 * scale) / 2)}px,${dot((innerHeight - 720 * scale) / 2)}px) scale(${scale})`;
  beyond = 6 + (innerHeight / scale - 720) / 2;
  put($('sweep'), { top: `${-beyond}px`, height: `${720 + 2 * beyond}px` });
  if (sharp !== scale * devicePixelRatio) {
    sharp = scale * devicePixelRatio; // so that everything drawn here has as many dots as the screen
    Object.assign(canvas.canvas, { width: Math.round(1240 * sharp), height: Math.round(268 * sharp) });
    write();
    for (const card of cards) { seat(card); dress(card); }
  }
  draw();
}
addEventListener('resize', fit);
fit();
setInterval(clock, 5000);
