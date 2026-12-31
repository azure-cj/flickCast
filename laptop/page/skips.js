// What a flick to a side shows over a film or a window: a shape of the page's colour with a plane of light
// for an edge. This page only draws it, also while its own window is hidden. The listener gets it as plain
// dots, puts it on the screen and moves it (glass.py), because the page's window can't be see-through.
// It is a module, so that its names stay apart from those in ring.js, some of which it uses.

// Edge puts a page to sleep that has been out of sight for 15 minutes, which is shorter than most films,
// but not one that holds a lock.
navigator.locks.request('awake', () => new Promise(() => {}));

// In px on a stage of 1280 x 720. TALL: how high the shape is. LEANS: how far its edges lean to a side.
const TALL = 168, LEANS = Math.round(TALL * SLANT), WIDEST = 940, BACKING = 1;
const ROOF = 60; // from the middle of the large words to the upper edge, with a little air

/** Something to draw on that has as many dots as the screen, for a drawing in px of the stage. */
function sheet(width, height, scale) {
  const paper = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  Object.assign(paper.canvas, { width: Math.ceil(width * scale - 1e-6), height: Math.ceil(height * scale - 1e-6) });
  paper.scale(scale, scale);
  return paper;
}

const trace = (paper, points) => { paper.beginPath(); points.forEach(([x, y]) => paper.lineTo(x, y)); paper.fill(); };

/** Keeps only what is inside a shape. This makes its edge smooth, whatever was drawn there. */
function trim(paper, points) {
  paper.globalCompositeOperation = 'destination-in';
  trace(paper, points);
  paper.globalCompositeOperation = 'source-over';
}

/** Draws words like a line of text in CSS: "top" is where the line begins, not where the letters stand. */
function line(paper, text, x, top, height) {
  const { fontBoundingBoxAscent: up, fontBoundingBoxDescent: down } = paper.measureText(text);
  paper.fillText(text, x, top + (height - up - down) / 2 + up);
  return paper.measureText(text).width;
}

function shorten(paper, text, room) {
  if (paper.measureText(text).width <= room) return text;
  const signs = [...text].slice(0, 200); // whole ones: an emoji is two characters
  while (signs.length && paper.measureText(`${signs.join('')}…`).width > room) signs.pop();
  return `${signs.join('').trimEnd()}…`;
}

const SMALL = "24px Saira, 'Segoe UI', sans-serif", bold = `600 ${SMALL}`, plain = `400 ${SMALL}`;

/**
 * way: 1 comes from the right edge of the screen, -1 from the left. words: the large ones. first, second: the
 * small ones. part: how far a film has come, from 0 to 1. The shape is cut in two like the cards of the ring:
 * the picture has its left half on top and its right half below.
 */
function drawSkip({ way, words, first, second, part, quiet, light, scale }) {
  const look = light ? LIGHT : DARK, right = way > 0, film = part !== null, under = first || second;
  const before = right ? 88 : 56, after = right ? 56 : 96, room = WIDEST - before - after, probe = sheet(1, 1, 1);
  const black = (size) => `900 ultra-condensed ${size}px Saira, 'Arial Narrow', sans-serif`;
  let size = quiet ? 64 : 112;
  if (!quiet && !film) { // the name of a song: as large as it fits, also with marks above its letters
    const { width, actualBoundingBoxAscent: high, fontBoundingBoxAscent: up, fontBoundingBoxDescent: down } = Object.assign(probe, { font: black(size) }).measureText(words);
    size = Math.max(64, Math.floor(size * Math.min(1, room / width, ROOF / (high - (up - down) / 2))));
  }
  const tall = Math.round(size * 1.02), large = black(size);
  const type = (paper, font) => Object.assign(paper, { font, letterSpacing: film && font === large ? '2px' : '0px' });
  type(probe, large);
  words = shorten(probe, words, room);
  let wide = probe.measureText(words).width;
  const gap = first && second ? 10 : 0, firstWide = type(probe, bold).measureText(first).width;
  second = shorten(type(probe, plain), second, room - firstWide - gap);
  wide = Math.max(wide, firstWide + gap + probe.measureText(second).width, film ? 440 - before - after : 0);
  // Whole dots, so that the two halves fit together and the edge of the screen has no gap.
  const width = Math.ceil((wide + before + after) * scale) / scale, height = Math.ceil(TALL * scale) / scale;

  const whole = sheet(width, height, scale), top = Math.round((TALL - 7 - tall - (under ? 34 : 0)) / 2);
  whole.fillStyle = look.page;
  whole.fillRect(0, 0, width, height);
  whole.fillStyle = look.off;
  whole.fillRect(0, 0, width, 2);
  whole.fillRect(0, height - (film ? 7 : 2), width, 7);
  if (film) { // its lower edge is the film's own line
    whole.fillStyle = look.window;
    whole.fillRect(0, height - 7, (right ? width : width - LEANS) * part, 7);
  }
  whole.fillStyle = quiet ? look.off : look.window;
  const edge = right ? 0 : width - LEANS - 6;
  trace(whole, [[edge + LEANS, 0], [edge + LEANS + 6, 0], [edge + 6, height], [edge, height]]);
  whole.fillStyle = film ? look.window : look.ink;
  line(type(whole, large), words, before, top, tall);
  whole.fillStyle = look.ink;
  line(type(whole, bold), first, before, top + tall + 2, 32);
  whole.fillStyle = look.soft;
  line(type(whole, plain), second, before + firstWide + gap, top + tall + 2, 32);

  const cut = Math.round(width * (film ? 0.76 : 0.62)), halves = sheet(width, 2 * height, scale);
  const start = right ? [[LEANS, 0], [0, height]] : [[0, 0], [0, height]], end = right ? [[width, height], [width, 0]] : [[width - LEANS, height], [width, 0]];
  [[...start, [cut, height], [cut + LEANS, 0]], [[cut + LEANS - BACKING, 0], [cut - BACKING, height], ...end]].forEach((points, i) => {
    const half = sheet(width, height, scale);
    half.drawImage(whole.canvas, 0, 0, width, height);
    trim(half, points);
    halves.drawImage(half.canvas, 0, i * height, width, height);
  });
  return halves;
}

/** What flicks to a side do here, for the first time that they do something. */
function drawHint({ left, right, light, scale }) {
  const look = light ? LIGHT : DARK, font = "600 22px Saira, 'Segoe UI', sans-serif", height = 52, lean = height * SLANT;
  const probe = Object.assign(sheet(1, 1, 1), { font }), widths = [left, right].map((text) => probe.measureText(text).width);
  const width = 30 + 16 + 10 + widths[0] + 38 + widths[1] + 10 + 16 + 30, paper = Object.assign(sheet(width, height, scale), { font });
  paper.fillStyle = look.page;
  paper.fillRect(0, 0, width, height);
  paper.fillStyle = look.off;
  paper.fillRect(0, 0, width, 2);
  paper.fillRect(0, height - 2, width, 2);
  paper.fillStyle = look.ink;
  line(paper, left, 56, 11, 30);
  line(paper, right, 56 + widths[0] + 38, 11, 30);
  Object.assign(paper, { strokeStyle: look.ink, lineWidth: 2.5 });
  for (const [x, turn] of [[41, 1], [width - 41, -1]]) {
    paper.beginPath();
    paper.moveTo(x - 0.5 * turn, 20); paper.lineTo(x - 6.5 * turn, 26); paper.lineTo(x - 0.5 * turn, 32);
    paper.stroke();
  }
  trim(paper, [[lean, 0], [width, 0], [width - lean, height], [0, height]]);
  return paper;
}

/** Sends a drawing to the listener: its number, its size, and then its dots as Windows wants them. */
async function hand(number, draw, order) {
  await letters;
  const { canvas } = draw(order), { width, height } = canvas, { data } = canvas.getContext('2d').getImageData(0, 0, width, height);
  const message = new Uint8Array(12 + data.length);
  new Uint32Array(message.buffer, 0, 3).set([number, width, height]);
  for (let i = 0; i < data.length; i += 4) { // blue first, and what is half see-through at half its light
    const alpha = data[i + 3];
    if (!alpha) continue;
    message[i + 12] = data[i + 2] * alpha / 255 + 0.5;
    message[i + 13] = data[i + 1] * alpha / 255 + 0.5;
    message[i + 14] = data[i] * alpha / 255 + 0.5;
    message[i + 15] = alpha;
  }
  fetch('drawn', { method: 'POST', body: message }).catch(() => {});
}

Object.assign(orders, {
  skip: (order) => hand(order.number, drawSkip, order),
  hint: (order) => hand(order.number, drawHint, order),
});
