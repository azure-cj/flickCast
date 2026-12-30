'use strict';
/* Shows what app.py knows, and passes on what is pressed. */

const at = id => document.getElementById(id);
const WORDS = { on: 'On', off: 'Off', unset: 'Off', looking: '' };
let version = -1;

const set = (element, text) => { if (element.textContent !== text) element.textContent = text; };

function show(state) {
  const turning = state.busy === 'on' || state.busy === 'off';
  const lit = state.busy === 'on' || state.power === 'on' && state.busy !== 'off';
  const button = at('switch');
  button.classList.toggle('lit', lit);
  button.classList.toggle('busy', turning);
  button.setAttribute('aria-checked', String(lit));
  button.disabled = !['on', 'off'].includes(state.power) || Boolean(state.busy);
  set(at('word'), turning ? (lit ? 'Starting' : 'Stopping') : WORDS[state.power]);
  set(at('line'), turning ? 'This takes a few seconds.' : state.line);

  at('check').disabled = !['on', 'off'].includes(state.power) || Boolean(state.busy);
  set(at('check'), state.busy === 'check' ? 'Checking' : 'Check');

  const looking = [{ kind: 'phone', name: 'Your phone', text: 'Looking for it', state: 'off', battery: null }];
  const devices = [...(state.phones || looking), ...state.screens];
  const list = at('devices');
  while (list.children.length > devices.length) list.lastChild.remove();
  while (list.children.length < devices.length) list.append(at('device').content.cloneNode(true).firstElementChild);
  devices.forEach((device, i) => {
    const row = list.children[i];
    row.className = `${device.kind} ${device.state}`;
    set(row.querySelector('h2'), device.name);
    set(row.querySelector('p'), device.text);
    const level = row.querySelector('b');
    set(level, device.battery === null ? '' : `${device.battery}%`);
    level.title = 'Battery';
    level.style.setProperty('--level', `${device.battery || 0}%`);
  });

  at('says').classList.toggle('wrong', !state.fine);
  set(at('says'), state.says);

  document.documentElement.dataset.look = state.look;
  document.querySelector(`#look [value=${state.look}]`).checked = true;
  colourFrame();
}

/* The frame of the window gets the colour of the page. */
function colourFrame() {
  document.querySelector('[name=theme-color]').content = getComputedStyle(document.documentElement).backgroundColor;
}
matchMedia('(prefers-color-scheme: light)').onchange = colourFrame;
colourFrame();

const order = what => fetch('order', { method: 'POST', body: what });
at('look').onchange = event => fetch('look', { method: 'POST', body: event.target.value });
at('switch').onclick = event => order(event.currentTarget.classList.contains('lit') ? 'off' : 'on');
at('check').onclick = () => order('check');
document.oncontextmenu = event => { if (!String(getSelection())) event.preventDefault(); };

(async () => {
  for (;;) {
    try {
      const state = await (await fetch(`state?after=${version}`)).json(); // answers when something is new
      version = state.version;
      show(state);
    } catch {
      await new Promise(done => setTimeout(done, 500));
    }
  }
})();
