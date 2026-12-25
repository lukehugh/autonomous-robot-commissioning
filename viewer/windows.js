import { $ } from './panels.js';
import { icon } from './icons.js';

// A window uses its original edge as a dock. Undocking frees that space for
// the camera. Compact layouts use the same content in the grid below the view.
class Panel {
  constructor(id, label, left) {
    this.node = $(id);
    this.label = label;
    this.left = left;
    this.fold = $(id + '-fold');
    this.edge = this.node.querySelector('.resize');
    this.width = '--' + id + '-width';
    const handle = this.node.querySelector('.handle');
    handle.title = 'Drag to float, double-click to restore';
    handle.ondblclick = (e) => {
      if (!e.target.closest('button')) this.reset();
    };
    this.fold.onclick = () => this.collapse(!this.node.classList.contains('folded'));
    $(id + '-dock').onclick = () => this.reset();
    this.node.onpointerdown = () => {
      document.querySelector('.window.front')?.classList.remove('front');
      this.node.classList.add('front');
    };
    this.drag(handle);
    this.drag(this.edge);
    this.edge.onkeydown = (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.stopPropagation();
      e.preventDefault();
      this.resize(this.node.offsetWidth + ((e.key === 'ArrowRight') === left ? 16 : -16));
    };
  }

  collapse(on) {
    this.node.classList.toggle('folded', on);
    this.fold.replaceChildren(icon(on ? 'plus' : 'minus'));
    this.fold.setAttribute('aria-expanded', String(!on));
    this.fold.title = (on ? 'Expand ' : 'Collapse ') + this.label;
    this.fold.setAttribute('aria-label', this.fold.title);
    this.fit();
  }

  reset() {
    this.node.classList.remove('floating', 'custom');
    $('stage').style.removeProperty(this.width);
    this.collapse(false);
  }

  resize(width) {
    const stage = $('stage');
    const min = this.left ? 264 : 245;
    // Keep both windows usable and reserve space for the workcell.
    const max = Math.floor(stage.clientWidth * (this.left ? 0.38 : 0.32));
    const px = Math.min(max, Math.max(min, width));
    stage.style.setProperty(this.width, px + 'px');
    this.node.classList.add('custom');
    this.fit();
  }

  fit(x = this.node.offsetLeft, y = this.node.offsetTop) {
    const panel = this.node,
      stage = $('stage');
    if (!stage.clientWidth || panel.hidden || panel.classList.contains('folded')) return;
    if (panel.classList.contains('floating')) {
      panel.style.setProperty(
        '--x',
        Math.min(stage.clientWidth - panel.offsetWidth - 6, Math.max(6, x)) + 'px',
      );
      panel.style.setProperty(
        '--y',
        Math.min(stage.clientHeight - panel.offsetHeight - 6, Math.max(6, y)) + 'px',
      );
    }
    this.edge.setAttribute('aria-valuenow', panel.offsetWidth);
    this.edge.setAttribute('aria-valuemin', this.left ? 264 : 245);
    this.edge.setAttribute(
      'aria-valuemax',
      Math.floor(stage.clientWidth * (this.left ? 0.38 : 0.32)),
    );
  }

  drag(grip) {
    grip.onpointerdown = (e) => {
      const panel = this.node,
        stage = $('stage');
      if (
        e.button !== 0 ||
        !e.isPrimary ||
        e.target.closest('button') ||
        !stage.clientWidth ||
        panel.classList.contains('folded')
      )
        return;
      const x = panel.offsetLeft,
        y = panel.offsetTop,
        width = panel.offsetWidth;
      const resizing = grip === this.edge;
      let moved = false;
      grip.setPointerCapture(e.pointerId);
      grip.onpointermove = (move) => {
        const dx = move.clientX - e.clientX,
          dy = move.clientY - e.clientY;
        if (!moved && Math.hypot(dx, dy) < 4) return;
        moved = true;
        if (resizing) {
          this.resize(width + (this.left ? dx : -dx));
          if (!this.left) this.fit(x + width - panel.offsetWidth, y);
        } else {
          panel.classList.add('floating');
          this.fit(x + dx, y + dy);
        }
      };
      grip.onlostpointercapture = () => {
        grip.onpointermove = null;
        if (
          !resizing &&
          moved &&
          (this.left
            ? panel.offsetLeft
            : stage.clientWidth - panel.offsetLeft - panel.offsetWidth) < 15
        ) {
          panel.classList.remove('floating');
        }
      };
    };
  }
}

export function setupWindows() {
  const panels = [new Panel('agent', 'Agent', true), new Panel('inspector', 'Activity', false)];
  const layout = new ResizeObserver(() => {
    for (const panel of panels) {
      if (!$('stage').clientWidth && panel.node.classList.contains('folded')) panel.collapse(false);
      panel.fit();
    }
  });
  layout.observe($('stage'));
  for (const panel of panels) layout.observe(panel.node);
}
