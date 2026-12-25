import { Stage, decode, unpack } from './scene.js';
import { icon } from './icons.js';
import { Conversation, appendAgent } from './agent.js';
import { setupWindows } from './windows.js';
import {
  $,
  el,
  fmt,
  label,
  button,
  info,
  details,
  moments,
  brief,
  Activity,
  devices,
  eventIndex,
} from './panels.js';

const sessions = [],
  cursor = {};
let view, session, clip, updateDevices;
let live = false,
  following = false,
  playing = true,
  loop = false,
  focus = false;
let at = 0,
  last = 0,
  speed = 1,
  selected = -1,
  tab = 'activity',
  scrubbing = false,
  shown = null;
const activity = new Activity((t) => {
  conversation.follow();
  seek(t, false);
});
const conversation = new Conversation((t) => {
  activity.resume();
  setTab('activity');
  seek(t, false);
}, activity);
const status = $('waiting');
const changeIcon = (id, name) => $(id).replaceChildren(icon(name));
const err = (error) => {
  console.error(error);
  document.body.classList.add('unavailable');
  document.body.append(status);
  status.hidden = false;
  const reason = /webgl/i.test(error.message)
    ? 'This view needs WebGL 2. Enable hardware acceleration in your browser and reload the page.'
    : !window.DecompressionStream
      ? 'Open the recording in a recent browser with gzip decompression support.'
      : 'Check that the HTML file finished downloading, then open it again.';
  const video = el('a', '', 'Watch the Spell It video on GitHub');
  video.href =
    'https://github.com/lukehugh/autonomous-robot-commissioning/raw/refs/heads/main/docs/spell-it.mp4';
  video.rel = 'noreferrer';
  status.replaceChildren(el('h2', '', 'Could not open the 3D viewer'), el('p', '', reason), video);
};
let timer;
function flash(message) {
  $('feedback').hidden = false;
  $('feedback').textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => ($('feedback').hidden = true), 2300);
}

class Frames {
  constructor(part) {
    this.model = part.model;
    this.id = part.id;
    this.stride = 1 + (this.model.bodies.length - 1) * 7 + this.model.joints.length;
    this.length = 0;
    this.data = new Float32Array(0);
  }
  append(part) {
    const more = unpack(part.frames, Float32Array);
    if (more.length % this.stride || part.start !== this.length) throw Error('Out-of-order stream');
    const size = this.length * this.stride;
    if (size + more.length > this.data.length) {
      const grown = new Float32Array(Math.max(size + more.length, this.data.length * 2));
      grown.set(this.data);
      this.data = grown;
    }
    this.data.set(more, size);
    this.length += more.length / this.stride;
    this.start = this.data[0];
    this.end = this.data[(this.length - 1) * this.stride];
    cursor[this.id] = this.length;
  }
}

function update(batch) {
  for (const [i, incoming] of batch.entries()) {
    const dest = (sessions[i] ??= { ...incoming, clips: [] });
    dest.result = incoming.result;
    for (const part of incoming.clips) {
      let current = dest.clips.find((x) => x.id === part.id);
      if (!current) {
        current = { id: part.id, scenes: [], events: [], count: 0, end: 0 };
        dest.clips.push(current);
      }
      current.score = part.score;
      current.ended = part.ended;
      current.telemetry = part.telemetry;
      if (part.agent) {
        appendAgent(current, part.agent);
        cursor.agent = current.received;
      }
      for (const frame of part.scenes) {
        let scene = current.scenes.find((y) => y.id === frame.id);
        if (!scene) {
          scene = new Frames(frame);
          current.scenes.push(scene);
        }
        scene.append(frame);
        current.end = scene.end;
      }
      current.count += part.actions.length;
      cursor[current.id] = current.count;
      if (!current.events.length) {
        current.events = [
          [
            0,
            'orbit',
            current.id === 'development' ? 'Engineering starts' : 'Station ready',
            current.id === 'development' ? 'Live workstation' : 'Fresh job',
          ],
        ];
      }
      // Several axes often receive new setpoints in the same display frame.
      // Group those updates visually, keeping the source cursor independent.
      for (const event of part.actions) {
        const prev = current.events.at(-1);
        if (
          event[1] === 'drive' &&
          prev[1] === 'drive' &&
          event[0] >= prev[0] &&
          event[0] - prev[0] < 1 / 30
        ) {
          prev[3] += ', ' + event[3];
          prev[0] = event[0];
        } else current.events.push(event);
      }
      if (part.actions.length) current.events.sort((a, b) => a[0] - b[0]);
      if (current.ended) {
        for (const event of current.events) event[0] = Math.min(event[0], current.end);
        for (const entry of current.agent || []) {
          entry.t = Math.min(entry.t, current.end);
          if (entry.until != null) entry.until = Math.min(entry.until, current.end);
          for (const sample of entry.samples || []) sample[0] = Math.min(sample[0], current.end);
        }
      }
      if (part.score && !current.scored) {
        current.scored = true;
        current.events.push([
          current.end,
          part.score.passed ? 'hit' : 'error',
          part.score.passed ? 'Order accepted' : 'Order failed',
          'Inspection complete',
        ]);
      }
    }
  }
}

let handoffTimer;
function clearHandoff() {
  clearTimeout(handoffTimer);
  if ($('agent').hidden) $('conversation').replaceChildren();
  $('handoff').hidden = true;
  document.body.classList.remove('handing-off');
}

function enterClip(next, automatic = false) {
  clearHandoff();
  // Transition only when a real production recording follows engineering.
  // A failed shift or a manual seek never announces a successful handoff.
  if (
    automatic &&
    clip?.id === 'development' &&
    next?.id === 'trial-001' &&
    session.mode === 'run'
  ) {
    $('handoff').hidden = false;
    document.body.classList.add('handing-off');
    handoffTimer = setTimeout(clearHandoff, 2700);
    setTab('activity');
  } else if (automatic && next?.id.startsWith('trial-')) {
    const verdict = clip?.score ? (clip.score.passed ? 'Order accepted. ' : 'Order failed. ') : '';
    flash(verdict + 'Starting trial ' + Number(next.id.split('-')[1]));
  }
  clip = next;
  activity.resume();
  at = 0;
}

function refresh() {
  if (!session) return;
  const clips = session.clips;
  const lastClip = clips.findLast((c) => c.scenes.length);
  $('moments').hidden = !(session.mode === 'run' && session.result && lastClip);
  if (!clip || (following && lastClip !== clip)) {
    enterClip(following ? lastClip : clips[0], !!clip);
  }
  $('clips').hidden = clips.length < 2;
  if ($('clips').options.length !== clips.length || $('clips').dataset.task !== session.task) {
    $('clips').dataset.task = session.task;
    $('clips').replaceChildren(
      ...clips.map(
        (c) =>
          new Option(
            c.id === 'development' ? 'Engineering' : 'Trial ' + Number(c.id.split('-')[1]),
            c.id,
          ),
      ),
    );
  }
  if (!clip) return;
  const hasAgent = !!clip.agent;
  $('agent').hidden = !hasAgent;
  document.body.classList.toggle('with-agent', hasAgent);
  if (conversation.clip !== clip) {
    conversation.reset(clip);
  }
  $('clips').value = clip.id;
  const isLive = live && !session.result && !lastClip?.ended;
  $('live').hidden = !isLive || following;
  $('badge').className = isLive && following ? 'live' : '';
  $('badge').textContent = isLive && following ? 'LIVE' : 'REPLAY';
  if (following) at = clip.end;
  if (session.result || (!isLive && session.mode === 'serve')) {
    if (following) play(false);
    following = false;
  }
  const version = [
    selected,
    clip.id,
    !!clip.score,
    clip.count,
    clip.events.length,
    clip.ended,
    !!session.result,
  ].join('/');
  if (version !== shown) {
    brief(session, clip);
    activity.set(clip.events);
    shown = version;
  }
  $('seek').max = clip.end;
  $('end').textContent = fmt(clip.end);
  const marks = [],
    gap = clip.end / 100;
  let previous = 0;
  const times = clip.events.map((e) => e[0]);
  for (const e of clip.agent || []) if (e.kind !== 'working') times.push(e.t);
  for (const t of times.sort((a, b) => a - b)) {
    if (t - previous < gap || t >= clip.end) continue;
    const m = el('i');
    m.style.left = (100 * t) / clip.end + '%';
    marks.push(m);
    previous = t;
  }
  $('marks').replaceChildren(...marks);
  status.hidden = clip.scenes.length > 0;
  render();
}

function select(index) {
  clearHandoff();
  selected = index;
  session = sessions[index];
  clip = null;
  document.title = session.title + ' | ARC Playground';
  for (const [i, node] of Array.from($('tasks').children).entries()) {
    node.classList.toggle('selected', i === index);
    node.setAttribute('aria-pressed', String(i === index));
  }
  view.setCamera();
  view.home();
  at = 0;
  setTab('activity');
  following = live && !session.result && !(session.mode === 'serve' && session.clips.at(-1)?.ended);
  play(true);
  activity.resume();
  $('activity').scrollTop = 0;
  refresh();
}

function look(name = '') {
  view.setCamera(name);
  $('axes').hidden = !!view.active;
  $('hint').hidden = !!view.active;
  for (const b of $('cameras').children) {
    b.classList.toggle('active', b.dataset.camera === view.active);
    b.setAttribute('aria-pressed', String(b.dataset.camera === view.active));
  }
  render();
}

function render(precise = false) {
  if (!clip?.scenes.length) return;
  const scene = clip.scenes.findLast((s) => s.start <= at) || clip.scenes[0];
  if (view.loaded !== scene) {
    view.load(scene);
    const cams = $('cameras');
    cams.replaceChildren();
    for (const name of ['', ...Object.keys(view.cameras)]) {
      const b = button(
        name ? label(name) : 'Orbit',
        !name ? 'orbit' : name === 'overhead' ? 'top' : 'camera',
        () => look(name),
      );
      b.dataset.camera = name;
      b.classList.toggle('active', view.active === name);
      b.title = name ? 'Reconstructed ' + name + ' camera' : 'Drag to orbit';
      cams.append(b);
    }
    $('axes').hidden = !!view.active;
    $('hint').hidden = !!view.active;
    $('trace').disabled = !view.tcp;
    updateDevices = devices(view, look);
  }
  if (view.pose(scene, at)) {
    if (!view.active) {
      $('axes').innerHTML =
        '<svg viewBox="0 0 72 72" width="100%" height="100%">' + view.tripod() + '</svg>';
    }
    updateDevices?.();
  }
  $('seek').value = at;
  $('now').textContent = fmt(at);
  $('progress').style.width = (clip.end > 0 ? (100 * at) / clip.end : 0) + '%';
  activity.update(at);
  if (clip.agent) conversation.update(at, precise || !playing);
}

function play(on) {
  playing = !!on;
  changeIcon('play', playing ? 'pause' : 'play');
  $('play').setAttribute('aria-label', playing ? 'Pause' : 'Play');
  if (on) last = performance.now();
  if (!on) following = false;
  if (clip)
    $('live').hidden = !live || !!session.result || following || session.clips.at(-1)?.ended;
}

function seek(t, run = playing) {
  if (!clip) return;
  clearHandoff();
  following = false;
  at = Math.min(clip.end, Math.max(0, t));
  play(run);
  render(true);
}

function showMoments() {
  play(false);
  moments(session, (target, t) => {
    enterClip(target);
    conversation.follow();
    setTab('activity');
    at = t;
    play(t < target.end);
    refresh();
  });
}

function tick(now) {
  const dt = Math.max(0, (now - last) / 1000);
  last = now;
  if (clip && playing && !following && !scrubbing && clip.end) {
    at += dt * speed;
    if (at >= clip.end) {
      at = loop ? 0 : clip.end;
      const next = session.clips[session.clips.indexOf(clip) + 1];
      if (!loop && next?.scenes.length) {
        enterClip(next, true);
        refresh();
      } else if (!loop) play(false);
      else activity.resume();
    }
  }
  if (view.dirty || playing || at !== view.time) render();
  requestAnimationFrame(tick);
}

function step(delta) {
  if (!clip) return;
  const i = eventIndex(clip.events, at + (delta < 0 ? -0.0002 : 0));
  const station = clip.events[delta < 0 ? i : i + 1]?.[0];
  const agent = clip.agent && conversation.target(delta)?.t;
  const options = [station, agent].filter(Number.isFinite);
  if (options.length) {
    activity.resume();
    conversation.follow();
    seek((delta < 0 ? Math.max : Math.min)(...options), false);
  }
}
function setTab(name) {
  tab = name;
  for (const b of $('tabs').children) {
    const selected = b.dataset.panel === tab;
    b.setAttribute('aria-selected', String(selected));
    $(b.dataset.panel).hidden = !selected;
  }
  if (name === 'devices') updateDevices?.();
  if (name === 'activity') {
    activity.last = -1;
    activity.update(at);
  }
}

let previousTab;
function presentation(on) {
  const button = $('present');
  if (on) {
    previousTab = tab;
    setTab('activity');
    if (focus) press('f');
  } else {
    setTab(previousTab || 'activity');
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  document.body.classList.toggle('presenting', on);
  button.setAttribute('aria-pressed', String(on));
  button.querySelector('span').textContent = on ? 'Exit' : 'Present';
  button.title = on ? 'Exit presentation (Esc)' : 'Presentation mode (V)';
  button.setAttribute('aria-label', button.title);
}

function press(key) {
  if (key === ' ') {
    if (!playing && clip && at >= clip.end) seek(0, true);
    else play(!playing);
    if (!playing) render(true);
  } else if (key === 'Home') seek(0, false);
  else if (key === 'End') seek(clip?.end || 0, false);
  else if (key === 'ArrowRight') seek(at + 1, false);
  else if (key === 'ArrowLeft') seek(at - 1, false);
  else if (key === 'n') step(1);
  else if (key === 'p') step(-1);
  else if (key === 'm' && !$('moments').hidden) showMoments();
  else if (key === 'r') {
    view.home();
    look();
  } else if (key === 't') {
    view.trace = !view.trace;
    view.dirty = true;
    $('trace').classList.toggle('active', view.trace);
    $('trace').setAttribute('aria-pressed', view.trace);
  } else if (key === 'f' || (key === 'Escape' && focus)) {
    focus = !focus;
    document.body.classList.toggle('focus', focus);
    changeIcon('expand', focus ? 'shrink' : 'expand');
  } else if (key === 'v' || (key === 'Escape' && document.body.classList.contains('presenting'))) {
    presentation(!document.body.classList.contains('presenting'));
  } else if (key === 'l') {
    loop = !loop;
    $('loop').classList.toggle('active', loop);
    $('loop').setAttribute('aria-pressed', loop);
  } else return false;
  return true;
}

function listen() {
  for (const e of document.querySelectorAll('[data-icon]')) e.prepend(icon(e.dataset.icon));
  setupWindows();
  for (const e of $('tabs').children) e.onclick = () => setTab(e.dataset.panel);
  $('about').onclick = info;
  $('moments').onclick = showMoments;
  $('present').onclick = () => press('v');
  $('fullscreen').hidden = !document.fullscreenEnabled;
  $('fullscreen').onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      flash('Fullscreen is unavailable');
    }
  };
  document.addEventListener('fullscreenchange', () => {
    const full = !!document.fullscreenElement;
    changeIcon('fullscreen', full ? 'shrink' : 'expand');
    $('fullscreen').title = full ? 'Exit fullscreen' : 'Enter fullscreen';
    $('fullscreen').setAttribute('aria-label', $('fullscreen').title);
  });
  $('close').onclick = () => $('modal').close();
  $('modal').onclick = (e) => {
    if (e.target === $('modal')) $('modal').close();
  };
  $('order').onclick = $('badge').onclick = () => details(session, clip);
  $('speed').onchange = () => {
    speed = Number($('speed').value);
    $('speed').blur();
    if (!following) play(true);
  };
  $('seek').oninput = () => seek(Number($('seek').value));
  $('seek').onpointerdown = () => {
    scrubbing = true;
  };
  window.addEventListener('pointerup', () => {
    scrubbing = false;
  });
  window.addEventListener('pointercancel', () => {
    scrubbing = false;
  });
  $('seek').addEventListener('pointermove', (e) => {
    const rect = $('seek').getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const hover = $('hover');
    hover.hidden = false;
    hover.style.left = x * 100 + '%';
    hover.textContent = fmt(x * (clip?.end || 0));
  });
  $('seek').onpointerleave = () => ($('hover').hidden = true);
  $('clips').onchange = () => {
    enterClip(session.clips.find((c) => c.id === $('clips').value));
    following = false;
    play(true);
    refresh();
    $('clips').blur();
  };
  $('live').onclick = () => {
    following = true;
    play(true);
    refresh();
  };
  for (const [name, key] of Object.entries({
    trace: 't',
    reset: 'r',
    expand: 'f',
    play: ' ',
    restart: 'Home',
    next: 'n',
    loop: 'l',
  })) {
    $(name).onclick = () => press(key);
  }
  document.addEventListener('keydown', (e) => {
    if ($('modal').open || e.metaKey || e.ctrlKey || e.altKey || e.target.tagName === 'SELECT')
      return;
    if (press(e.key)) e.preventDefault();
  });
  view.controls.addEventListener('start', () => {
    view.pristine = false;
    $('hint').style.opacity = 0;
  });
}

async function poll() {
  try {
    const response = await fetch('/changes?' + encodeURIComponent(JSON.stringify(cursor)), {
      headers: { 'X-ARC-View': location.hash.slice(1) },
    });
    if (!response.ok) throw Error('Recording unavailable');
    update(await response.json());
    if (selected === -1) select(0);
    else refresh();
    if (session.result || (session.mode === 'serve' && clip?.ended)) return;
  } catch (error) {
    console.warn(error);
    flash('Viewer disconnected. Retrying…');
  }
  setTimeout(poll, 300);
}

async function start() {
  const [panda, recording] = await Promise.all([decode('panda'), decode('recording')]);
  view = new Stage($('canvas'), panda, $('safe'));
  listen();
  if (recording) {
    update(recording);
    if (sessions.length > 1) {
      sessions.forEach((s, i) => $('tasks').append(button(s.title, s.task, () => select(i))));
    }
    select(0);
  } else {
    live = true;
    status.textContent = 'Waiting for the first frame…';
    await poll();
  }
  requestAnimationFrame(tick);
}
start().catch(err);
