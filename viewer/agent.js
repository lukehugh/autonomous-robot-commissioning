import { $, el, fmt, button, modal, label, eventIndex, usd } from './panels.js';
import { icon } from './icons.js';

const participant = (role) => (role === 'proxy' ? 'Human Proxy' : 'Engineer');
const titles = {
  assignment: 'Assignment',
  request: 'Help request',
  reply: 'Human Proxy',
  report: 'Handoff report',
  thinking: 'Thinking',
};
const symbols = {
  assignment: 'doc',
  tool: 'agent',
  thinking: 'thinking',
  report: 'finish',
  reply: 'assist',
};
const key = (entry) => JSON.stringify([entry.session, entry.id]);
const eps = 0.00001;

// Network cursors count input records. Many timed pieces of text can belong
// to one card, so the number of cards is deliberately independent of that count.
export function appendAgent(clip, rows) {
  clip.agent ??= [];
  clip.streams ??= new Map();
  clip.received = (clip.received || 0) + rows.length;
  for (const row of rows) {
    if (row.kind !== 'thinking' || !row.id) {
      clip.agent.push(row);
      continue;
    }
    const id = key(row);
    let entry = clip.streams.get(id);
    if (!entry) {
      entry = { ...row, t: row.start ?? row.t, text: '', samples: [] };
      clip.streams.set(id, entry);
      clip.agent.push(entry);
    }
    entry.text += row.text;
    entry.done = row.done;
    entry.samples.push([row.t, entry.text.length]);
  }
  if (rows.length) clip.agent.sort((a, b) => a.t - b.t);
}

// Only show text available at the playhead, including in the detail dialog.
// Older Pi recordings supply just the two endpoints of the assistant turn.
export function thoughtAt(entry, at) {
  if (entry.samples) {
    const i = eventIndex(entry.samples, at);
    return {
      text: entry.text.slice(0, entry.samples[i]?.[1] ?? 0),
      done: entry.done && i === entry.samples.length - 1,
    };
  }
  if (at < entry.until && entry.until > entry.t) {
    const n = Math.floor((entry.text.length * (at - entry.t)) / (entry.until - entry.t));
    return { text: entry.text.slice(0, Math.max(n, 0)), done: false };
  }
  return { text: entry.text, done: true };
}

function reasoningText({ text, done }, full) {
  if (!full && !done && text.length > 350) return '…' + text.slice(-350);
  return text || 'Waiting for text…';
}

// A shell command with an explicit timeout can arrive as a JSON object.
// Render its line breaks in the same way as a plain command.
function command(entry) {
  if (entry.name !== 'bash' || !entry.text.startsWith('{')) return;
  try {
    const args = JSON.parse(entry.text);
    if (
      typeof args.command === 'string' &&
      Number.isFinite(args.timeout) &&
      Object.keys(args).length === 2
    )
      return args;
  } catch {
    // A command may be plain shell syntax or truncated in the recorded event.
  }
}

function content(parent, entry, result, thought, full) {
  if (thought) {
    parent.append(el('p', 'entry-text', reasoningText(thought, full)));
    if (entry.until != null && full)
      parent.append(el('small', '', 'Text timing is estimated from the recorded turn duration.'));
    return;
  }
  if (entry.text) {
    const args = entry.kind === 'tool' && command(entry);
    if (full && args) parent.append(el('div', 'label', 'Timeout ' + args.timeout + ' s'));
    parent.append(
      el(entry.kind === 'tool' ? 'pre' : 'p', 'entry-text', args?.command ?? entry.text),
    );
  }
  if (entry.kind === 'reply') {
    for (const k of ['incurred', 'quote']) {
      const bill = entry[k];
      if (!bill) continue;
      const summary = el('div', 'estimate');
      summary.append(
        el('strong', '', k === 'quote' ? 'Quote' : 'Simulated cost'),
        el('span', '', usd(bill.cost_usd)),
      );
      if (full) {
        summary.append(el('strong', '', 'Lead time'), el('span', '', bill.lead_min + ' min'));
        summary.append(el('strong', '', 'Downtime'), el('span', '', bill.down_min + ' min'));
      }
      parent.append(summary);
    }
  }
  if (!result) return;
  if (full) parent.append(el('div', 'label', result.error ? 'Error' : 'Output'));
  if (result.text || !result.images?.length) {
    const output = result.text || 'No output';
    // Exceptions often follow a long diagnostic dump.
    const excerpt =
      result.error && !full
        ? output
            .split('\n')
            .filter((line) => line.trim())
            .slice(-2)
            .join('\n')
        : output;
    parent.append(el('pre', 'entry-output', excerpt));
  }
  for (const data of result.images || []) {
    const image = el('img');
    image.alt = 'Image returned by ' + entry.name;
    image.src = data;
    image.loading = 'lazy';
    parent.append(image);
  }
}

function card(entry, result, thought, ended, jump) {
  const tool = entry.kind === 'tool';
  const node = el('article', 'entry ' + entry.kind + (result?.error ? ' failed' : ''));
  const head = el('div', 'entry-head');
  const title = tool ? entry.name : titles[entry.kind] || participant(entry.role);
  head.append(icon(symbols[entry.kind] || 'assist'), el('strong', '', title));
  if (entry.role === 'proxy' && (tool || thought)) head.append(el('small', 'role', 'Proxy'));
  if (entry.decision) head.append(el('small', 'decision', label(entry.decision)));
  if (tool) {
    const ms = result && Math.max(0, Math.round((result.t - entry.t) * 1000));
    const state = el('span', result?.error ? 'failed' : result ? 'done' : 'pending');
    if (result) {
      state.append(icon(result.error ? 'error' : 'hit'));
      state.append(result.error ? 'Error' : ms < 1000 ? ms + ' ms' : (ms / 1000).toFixed(1) + ' s');
    } else state.textContent = ended ? 'No result' : 'Running';
    head.append(state);
  }
  if (thought) {
    node.classList.toggle('streaming', !thought.done);
    if (entry.until != null) head.append(el('small', 'approx', 'Est. timing'));
  }
  const stamp = button(fmt(entry.t), null, () => jump(entry.t));
  stamp.title = 'Seek to this event';
  stamp.className = 'entry-time';
  head.append(stamp);
  const open = button('', null, () => {
    const body = modal(title);
    const detail = el('div', 'entry-detail');
    detail.append(el('div', 'label', participant(entry.role) + ' at ' + fmt(entry.t)));
    content(detail, entry, result, thought, true);
    body.append(detail);
  });
  open.className = 'entry-open';
  open.setAttribute('aria-label', 'Inspect ' + title + ' at ' + fmt(entry.t));
  content(open, entry, result, thought, false);
  node.append(head, open);
  return node;
}

export class Conversation {
  constructor(jump, activity) {
    this.jump = (t) => {
      this.tracking = true;
      $('agent-follow').hidden = true;
      jump(t);
    };
    this.activity = activity;
    this.list = $('conversation');
    this.state = $('agent-state');
    this.showThinking = true;
    const hold = () => {
      if (this.list.scrollHeight <= this.list.clientHeight) return;
      this.tracking = false;
      $('agent-follow').hidden = false;
    };
    this.list.addEventListener('wheel', hold, { passive: true });
    this.list.addEventListener('touchmove', hold, { passive: true });
    new ResizeObserver(() => {
      if (this.tracking) this.list.scrollTop = this.list.scrollHeight;
    }).observe(this.list);
    $('agent-follow').onclick = () => this.follow();
    $('agent-back').onclick = () => this.step(-1);
    $('agent-next').onclick = () => this.step(1);
    $('reasoning').onclick = () => {
      this.showThinking = !this.showThinking;
      const toggle = $('reasoning');
      toggle.replaceChildren(icon(this.showThinking ? 'eye' : 'hidden'));
      toggle.title = (this.showThinking ? 'Hide' : 'Show') + ' reasoning previews';
      toggle.setAttribute('aria-label', toggle.title);
      toggle.setAttribute('aria-pressed', String(this.showThinking));
      this.last = '';
      this.update(this.at);
    };
  }

  reset(clip) {
    this.clip = clip;
    this.tracking = true;
    this.at = 0;
    this.last = '';
    this.cards = new WeakMap();
    // Keep the last rendered conversation intact while the window fades out.
    if (clip.agent || !document.body.classList.contains('handing-off')) this.list.replaceChildren();
    $('agent-follow').hidden = true;
  }

  follow() {
    this.tracking = true;
    $('agent-follow').hidden = true;
    this.last = '';
    this.update(this.at);
  }

  visible(row) {
    return row.kind !== 'working' && (this.showThinking || row.kind !== 'thinking');
  }

  target(direction) {
    const rows = this.clip.agent;
    return direction < 0
      ? rows.findLast((r) => this.visible(r) && r.t < this.at - eps)
      : rows.find((r) => this.visible(r) && r.t > this.at + eps);
  }

  step(direction) {
    const target = this.target(direction);
    if (!target) return;
    this.jump(target.t);
  }

  // Link station events by time interval. A concurrent command may also have
  // operated the station, so the UI explicitly describes temporal overlap.
  link(node, events, first, last) {
    const count = last - first + 1;
    if (count < 1) return;
    const title = count === 1 ? events[first][2] : count + ' station events';
    const link = button(title, 'link', () => this.jump(events[first][0]));
    link.title = 'Jump to the first station event during this call';
    link.className = 'entry-link';
    link.append(el('time', '', fmt(events[first][0])));
    node.append(link);
  }

  update(at, precise = false) {
    const clip = this.clip;
    if (!clip?.agent) return;
    this.at = at;
    const rows = clip.agent;
    const end = rows.findLastIndex((r) => r.t <= at + eps);
    const latest = rows[end];
    const done = clip.ended && end === rows.length - 1 && at >= clip.end - eps;
    const station = eventIndex(clip.events, at);
    const version = [
      end,
      clip.received,
      done,
      station,
      clip.events.length,
      latest && at > latest.t + eps,
      // Throttle automatic playback, but always honour the exact seek position.
      precise ? 'seek-' + at : Math.floor(at * 6),
    ].join('/');
    if (this.last === version) return;
    this.last = version;
    $('agent-back').disabled = !this.target(-1);
    $('agent-next').disabled = !this.target(1);
    $('reasoning').hidden = !rows.some((r) => r.kind === 'thinking');
    const items = [],
      outputs = new Map();
    let calls = 0;
    for (let i = 0; i <= end; i++) {
      const row = rows[i];
      if (!this.visible(row)) continue;
      if (row.kind === 'result') outputs.set(key(row), row);
      else items.push(row);
      if (row.kind === 'tool') calls++;
    }
    const last = items.at(-1);
    const thought = last?.kind === 'thinking' ? thoughtAt(last, at) : null;
    const running = items.findLast((r) => r.kind === 'tool' && !outputs.has(key(r)));
    const thinking = thought && !thought.done;
    const busy = latest?.kind === 'working' || thinking;
    const elapsed = busy ? latest : running;
    const seconds = elapsed ? Math.max(0, Math.floor(at - elapsed.t)) : 0;
    const count = calls + ' tool call' + (calls === 1 ? '' : 's');
    const name = participant(latest?.role);
    const handed = items.some((r) => r.kind === 'report');
    $('speaker').textContent = handed ? 'Engineer' : name;
    $('speaker').classList.toggle('proxy', !handed && latest?.role === 'proxy');
    this.state.classList.toggle('working', !!(busy || running) && !done && !handed);
    let status;
    if (handed) status = calls ? 'Handed off after ' + count : 'Handoff complete';
    else if (!done && (busy || running)) {
      if (thinking) status = 'Thinking';
      else if (busy) status = latest.name ? 'Preparing ' + latest.name : 'Working';
      else status = 'Running ' + running.name;
      if (seconds) status += ' for ' + seconds + ' s';
    } else if (last?.kind === 'request') status = 'Awaiting Human Proxy';
    else if (last?.kind === 'reply') status = 'Reply received';
    else if (calls) status = count;
    else if (items.length) status = 'Conversation';
    else status = done ? 'No recorded messages' : 'Waiting for the agent';
    this.state.textContent = status;
    const previous = this.list.scrollTop;
    let activeFirst = -1,
      activeLast = -1;
    const cards = items.slice(-100).map((entry) => {
      const tool = entry.kind === 'tool';
      const result = tool ? outputs.get(key(entry)) : null;
      const preview = entry.kind === 'thinking' ? thoughtAt(entry, at) : null;
      const first = tool ? eventIndex(clip.events, entry.t - 0.0002) + 1 : -1;
      const last = tool ? eventIndex(clip.events, result?.t ?? at) : -1;
      if (tool && !result && !done) {
        activeFirst = first;
        activeLast = last;
      }
      const cached = this.cards.get(entry);
      const token = [!!result, tool && !result && done, first, last, preview?.done].join('/');
      if (cached?.token === token) {
        // Keep the button and its click target stable as text streams in.
        if (preview && preview.text !== cached.preview.text) {
          cached.preview.text = preview.text;
          cached.node.querySelector('.entry-text').textContent = reasoningText(preview, false);
        }
        return cached.node;
      }
      const node = card(entry, result, preview, done, this.jump);
      if (tool) this.link(node, clip.events, first, last);
      this.cards.set(entry, { node, token, preview });
      return node;
    });
    this.activity.highlight(activeFirst, activeLast);
    if (!cards.length) {
      if (!this.list.querySelector('.empty-agent'))
        this.list.replaceChildren(el('p', 'empty-agent', 'Messages and tools will appear here.'));
      return;
    }
    // Retain loaded images and scroll positions while new text arrives.
    for (const [i, node] of cards.entries()) {
      const current = this.list.children[i];
      if (!current) this.list.append(node);
      else if (current !== node) current.replaceWith(node);
    }
    while (this.list.children.length > cards.length) this.list.lastChild.remove();
    this.list.scrollTop = this.tracking ? this.list.scrollHeight : previous;
  }
}
