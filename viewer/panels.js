import { icon } from './icons.js';

export const $ = (id) => document.getElementById(id);
export const el = (name, cls, text) => {
  const element = document.createElement(name);
  if (cls) element.className = cls;
  if (text != null) element.textContent = text;
  return element;
};
export const fmt = (t) => {
  const n = Math.round(t * 10);
  return (
    String(Math.floor(n / 600)).padStart(2, '0') +
    ':' +
    String(Math.floor(n / 10) % 60).padStart(2, '0') +
    '.' +
    (n % 10)
  );
};
export const label = (s) => s[0]?.toUpperCase() + s.slice(1).replaceAll('_', ' ');
export const usd = (value, digits = 2) =>
  'USD ' +
  value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: digits });
export function button(title, symbol, fn) {
  const b = el('button', '', '');
  if (symbol) b.append(icon(symbol));
  b.append(document.createTextNode(title));
  b.onclick = fn;
  return b;
}
function row(parent, key, value, detail) {
  const out = el('div', 'row');
  const title = el('div');
  title.append(el('strong', '', key));
  if (detail) title.append(el('small', '', detail));
  out.append(title, value instanceof Node ? value : el('span', 'value', value));
  parent.append(out);
  return out.lastChild;
}
export function modal(title) {
  $('dialog-title').textContent = title;
  const body = $('dialog-content');
  body.replaceChildren();
  if (!$('modal').open) $('modal').showModal();
  $('modal').scrollTop = 0;
  return body;
}
export function info() {
  const body = modal('ARC Playground');
  body.append(
    el('p', '', 'The agent clocks out. The line keeps running.'),
    el(
      'p',
      '',
      'ARC is an open research platform for autonomous robot commissioning. A commissioning run follows the engineer through handoff and independent production. Reference runs use bundled programs.',
    ),
    el(
      'p',
      '',
      'The browser redraws measured poses. On-board views use the virtual camera mounts and field of view. Lighting, studio details, and display meshes differ from the RGB-D observations.',
    ),
  );
  for (const [k, v] of [
    ['Play / pause', 'Space'],
    ['Seek one second', '←  →'],
    ['Previous / next event', 'P  N'],
    ['Key moments in a completed commissioning run', 'M'],
    ['First / last frame', 'Home  End'],
    ['Focus mode', 'F'],
    ['Presentation mode', 'V'],
    ['Tool path', 'T'],
    ['Reset orbit', 'R'],
    ['Repeat', 'L'],
  ])
    row(body, k, v);
  body.append(
    button('Open source notices', null, () => {
      modal('Notices').append($('licenses').content.cloneNode(true));
    }),
  );
}
export function moments(session, jump) {
  const body = modal('Key moments');
  const clips = session.clips.filter((c) => c.scenes.length);
  const development = clips.find((c) => c.id === 'development');
  const production = clips.filter((c) => c.id.startsWith('trial-'));
  function add(clip, title, t) {
    const b = button(title, 'play', () => {
      $('modal').close();
      jump(clip, t);
    });
    b.className = 'moment';
    b.append(el('time', '', fmt(t)));
    body.append(b);
  }
  if (development) {
    body.append(el('div', 'label', 'Engineering'));
    const points = [[0, 'Engineering starts']];
    const failure = development.agent?.find((e) => e.kind === 'result' && e.error);
    if (failure) points.push([failure.t, 'First tool error']);
    const photo = development.agent?.find((e) => e.images?.length);
    if (photo) points.push([photo.t, 'First image in Agent']);
    else {
      const camera = development.events.find((e) => e[1] === 'camera');
      if (camera) points.push([camera[0], 'First camera read']);
    }
    for (const [kind, title] of [
      ['grip', 'First gripper command'],
      ['assist', 'First assistance request'],
    ]) {
      const event = development.events.find((e) => e[1] === kind);
      if (event) points.push([event[0], title]);
    }
    for (const [t, kind, label] of development.events) {
      if (kind === 'change' && label === 'Station revised') points.push([t, label]);
      if (kind === 'finish' && label === 'Handoff') points.push([t, label]);
    }
    for (const [t, title] of points.sort((a, b) => a[0] - b[0])) add(development, title, t);
  }
  if (production.length) {
    const last = production.at(-1);
    body.append(el('div', 'label', 'Offline production'));
    add(production[0], 'First job starts', 0);
    if (last.score) add(last, 'Final inspection', last.end);
  }
}

export function details(session, clip) {
  const body = modal(session.title);
  for (const paragraph of session.order.split(/\n\s*\n/)) {
    if (!paragraph.startsWith('# ')) body.append(el('p', '', paragraph.replace(/\*\*|`/g, '')));
  }
  for (const [k, v] of [
    [
      'Source',
      session.mode === 'demo'
        ? 'Reference program'
        : session.mode === 'run'
          ? 'Commissioning run'
          : label(session.mode),
    ],
    ['Task version', session.version],
    ['Production limit', session.timeout_s + ' s'],
    ['Inspection', session.observe_s + ' s'],
    ['ARC version', session.arc],
    ['Recording', clip?.id ?? 'Starting'],
    ['Scenes', clip?.scenes.length ?? 0],
  ])
    row(body, k, v);
  if (session.result?.requests != null) {
    row(body, 'Human requests', session.result.requests);
    row(body, 'Simulated service', usd(session.result.service_usd));
    if (session.result.model_calls != null) row(body, 'Model calls', session.result.model_calls);
    if (session.result.model_ceiling_usd != null)
      row(body, 'Model cost ceiling', usd(session.result.model_ceiling_usd, 9));
    row(body, 'Commissioning', session.result.development_s + ' s');
    if (session.result.trials)
      row(body, 'Jobs accepted', session.result.accepted + ' / ' + session.result.trials);
  }
  if (clip?.telemetry) {
    const t = clip.telemetry;
    body.append(el('div', 'label', 'Recorded observations'));
    row(body, 'Device calls', t.calls);
    row(body, 'Rejected calls', t.rejected_calls);
    row(body, 'Contact episodes', t.contact_episodes);
    row(body, 'Peak normal force', t.peak_normal_n.toFixed(1) + ' N', t.peak_pair.join(' / '));
    row(body, 'Skipped exposures', t.skipped_exposures);
    row(body, 'Maintenance pause', t.paused_s.toFixed(2) + ' s');
    row(body, 'Largest clock lag', t.worst_step_lag_ms.toFixed(2) + ' ms');
  }
}

const copy = {
  'pick-and-place': 'Move the red cube into the blue tray and leave it resting at the centre.',
  'light-chase':
    'Press and release the glowing button five times in a row. A miss resets the streak.',
  'domino-relay': 'Restore the chain so a push to the green domino topples the red one.',
};
export function brief(session, clip) {
  const t = session.task;
  $('title').textContent = session.title;
  $('scene-title').textContent =
    session.title + (t === 'spell-it' ? ' “' + session.options.word + '”' : '');
  $('mode').textContent =
    clip?.id === 'development'
      ? 'Commissioning'
      : session.mode === 'demo'
        ? 'Reference run'
        : 'Production';
  $('mission').textContent =
    t === 'spell-it'
      ? 'Arrange the tiles to spell “' +
        session.options.word +
        '” from left to right on the marked row.'
      : Object.hasOwn(copy, t)
        ? copy[t]
        : session.order
            .split(/\n\s*\n/)
            .find((s) => !s.startsWith('#'))
            ?.slice(0, 170);
  const facts = $('facts');
  facts.replaceChildren();
  if (clip?.score) {
    const pill = el(
      'span',
      clip.score.passed ? 'pass' : 'fail',
      clip.score.passed ? 'Passed' : 'Failed',
    );
    pill.prepend(icon(clip.score.passed ? 'hit' : 'close'));
    facts.append(pill);
  }
  const duration = el(
    'span',
    '',
    clip?.score
      ? clip.score.elapsed_s.toFixed(1) + ' s'
      : clip?.id === 'development'
        ? 'Development'
        : session.timeout_s + ' s limit',
  );
  duration.prepend(icon('clock'));
  facts.append(duration);
  const panel = $('checks');
  panel.replaceChildren();
  if (!clip?.score) {
    panel.append(
      el(
        'p',
        '',
        clip?.id === 'development'
          ? 'Acceptance checks run on fresh production jobs after handoff.'
          : 'Waiting for the independent inspection.',
      ),
    );
  } else {
    panel.append(el('div', 'label', 'Acceptance'));
    for (const [key, ok] of Object.entries(clip.score.checks)) {
      const indicator = el('div', ok ? 'pass' : 'fail');
      indicator.append(icon(ok ? 'hit' : 'close'));
      indicator.setAttribute('aria-label', ok ? 'Passed' : 'Failed');
      row(panel, label(key), indicator);
    }
    panel.append(el('div', 'label', 'Measurements'));
    for (const [k, v] of Object.entries(clip.score.metrics)) row(panel, label(k), v ?? '—');
    row(panel, 'Elapsed', clip.score.elapsed_s + ' s');
    row(panel, 'Time budget', session.timeout_s + ' s');
    if (clip.score.error) panel.append(el('p', '', 'The physical record could not be scored.'));
  }
  $('score-dot').style.background = !clip?.score
    ? 'transparent'
    : clip.score.passed
      ? 'var(--good)'
      : 'var(--accent)';
}

export function eventIndex(events, time) {
  let lo = 0,
    hi = events.length;
  while (lo < hi) {
    const i = (lo + hi) >> 1;
    if (events[i][0] <= time + 0.0001) lo = i + 1;
    else hi = i;
  }
  return lo - 1;
}

export class Activity {
  constructor(jump) {
    this.jump = jump;
    this.follow = true;
    this.root = $('activity');
    const stop = () => {
      this.follow = false;
      $('follow').hidden = false;
    };
    this.root.addEventListener('wheel', stop, { passive: true });
    this.root.addEventListener('touchmove', stop, { passive: true });
    $('follow').onclick = () => {
      this.resume();
      this.update(this.time);
    };
    new ResizeObserver(() => {
      this.last = -1;
      this.update(this.time);
    }).observe(this.root);
  }
  resume() {
    this.follow = true;
    $('follow').hidden = true;
    this.last = -1;
  }
  set(events) {
    this.events = events;
    this.last = -1;
    this.first = -1;
    this.end = -1;
    this.range = null;
  }
  update(time) {
    this.time = time;
    if (this.root.hidden || !this.events?.length) return;
    const index = eventIndex(this.events, time);
    if (index === this.last) return;
    this.last = index;
    const events = this.events;
    if (index < this.first || index >= this.end || this.first === -1) {
      // Bound the DOM even for long servo runs.
      this.first = Math.max(0, index - 80);
      this.end = Math.min(events.length, index + 90);
      $('actions').replaceChildren();
      events.slice(this.first, this.end).forEach(([t, kind, title, detail], n) => {
        const symbol = el('span', 'symbol');
        symbol.append(icon(kind));
        const b = button('', null, () => {
          this.resume();
          this.jump(t);
        });
        const text = el('span', 'text');
        text.append(el('strong', '', title), el('small', '', detail));
        b.title = title + '  /  ' + detail;
        b.dataset.index = n + this.first;
        b.append(symbol, text, el('time', '', fmt(t)));
        $('actions').append(b);
      });
    }
    const entries = $('actions').children;
    for (const b of entries) {
      const n = Number(b.dataset.index);
      b.className =
        'event' +
        (n === index ? ' selected' : n > index ? ' future' : '') +
        (this.range && n >= this.range[0] && n <= this.range[1] ? ' in-call' : '');
      b.dataset.kind = events[n][1];
    }
    const active = entries[index - this.first];
    if (this.follow && active) {
      const target = active.offsetTop - $('actions').offsetTop - this.root.clientHeight * 0.36;
      this.root.scrollTop = Math.max(0, target);
    }
  }

  highlight(first, last) {
    if (this.range && this.range[0] === first && this.range[1] === last) return;
    this.range = [first, last];
    for (const b of $('actions').children) {
      const n = Number(b.dataset.index);
      b.classList.toggle('in-call', n >= first && n <= last);
    }
  }
}

export function devices(view, look) {
  const panel = $('devices');
  const model = view.loaded.model;
  const joints = model.joints.filter((n) => /^joint[1-7]$/.test(n));
  panel.replaceChildren();
  panel.append(el('div', 'label', 'Connected devices'));
  let tcp, jaw;
  const bars = [];
  if (joints.length === 7 && view.tcp) {
    tcp = row(panel, 'arm_01', '—', 'TCP (mm)');
    const plot = el('div', 'joints');
    for (const name of joints) {
      const col = el('span', '', 'J' + name.slice(-1)),
        rail = el('i'),
        tick = el('b'),
        angle = el('span');
      rail.append(tick);
      col.append(rail, angle);
      plot.append(col);
      bars.push({ tick, angle, name });
    }
    panel.append(plot);
  }
  if (model.joints.includes('finger_joint1')) jaw = row(panel, 'gripper_01', '—', 'Jaw width');
  for (const cam of model.cameras) {
    row(
      panel,
      cam.name,
      button('View', 'camera', () => look(cam.name)),
      cam.fov.toFixed(0) + '° vertical FOV',
    );
  }
  for (const [name, kind] of Object.entries(model.devices)) {
    if (!['camera', 'arm', 'gripper'].includes(kind)) row(panel, name, kind);
  }
  panel.append(el('div', 'label', 'Scene'));
  row(panel, 'Revision', view.loaded.id.split('-').pop());
  row(panel, 'Bodies', model.bodies.length - 1);
  row(panel, 'Recorded at', '30 Hz');
  return () => {
    if (panel.hidden) return;
    if (tcp)
      tcp.textContent = view
        .marker()
        .map((v) => Math.round(v * 1000))
        .join('  ');
    if (jaw)
      jaw.textContent =
        ((view.joints.finger_joint1 + view.joints.finger_joint2) * 1000).toFixed(1) + ' mm';
    for (const { name, tick, angle } of bars) {
      const deg = (view.joints[name] * 180) / Math.PI;
      angle.textContent = Math.round(deg) + '°';
      tick.style.left = Math.min(94, Math.max(0, 50 + deg / 4)) + '%';
    }
  };
}
