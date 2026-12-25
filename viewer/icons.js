// Small, single-stroke interface symbols on a 24-unit grid.
const symbols = {
  moments: 'M3 5h3v3H3zM10 6.5h11M3 12h3v3H3zM10 13.5h11M3 19h3M10 19h11',
  present: 'M3 4h18v13H3zM12 17v4m-4 0h8M10 8l5 2.5-5 2.5z',
  activity: 'M2 12h5l3-8 4 16 3-8h5',
  thinking: 'M12 2c1 7 3 9 10 10-7 1-9 3-10 10-1-7-3-9-10-10 7-1 9-3 10-10Z',
  eye: 'M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  hidden: 'M3 3l18 18M8 6q7-3 14 6l-3 4M4 8l-2 4q6 9 14 6M10 10l4 4',
  minus: 'M5 12h14',
  plus: 'M5 12h14M12 5v14',
  dock: 'M3 4h18v16H3ZM9 4v16',
  link: 'M9 15l6-6M8 10l-4 4a4 4 0 0 0 6 6l4-4M10 8l4-4a4 4 0 0 1 6 6l-4 4',
  help: 'M9 9a3 3 0 1 1 4.5 2.6Q12 12.4 12 14m0 3v.2M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
  github:
    'M9 21v-4a7 7 0 0 1-5-7c0-1.5.3-2.6 1.2-3.7Q4.7 4.5 5.4 3q2 0 4 1.3a11 11 0 0 1 5.2 0Q17 3 18.6 3q.7 1.5.2 3.3C19.7 7.4 20 8.5 20 10a7 7 0 0 1-5 7v4M9 19c-4 1-4-3-7-3',
  doc: 'M5 2h10l4 4v16H5ZM14 2v5h5M9 12h6m-6 4h5',
  orbit: 'M12 2l9 5v10l-9 5-9-5V7Zm0 20V12m-9-5 9 5 9-5M7.5 4.5l9 5',
  top: 'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M8 8h8v8H8Z',
  camera:
    'M3 6h4l2-3h6l2 3h4a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1M16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  reset: 'M4 5v5h5M4.5 9a8 8 0 1 1 1 8',
  path: 'M7 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0m14-12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M7 18h8a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h8',
  expand: 'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  shrink: 'M9 3v6H3m12-6v6h6m0 6h-6v6m-6 0v-6H3',
  restart: 'M5 5v14M19 5 8 12l11 7Z',
  next: 'M19 5v14M5 5l11 7-11 7Z',
  play: 'M6 4v16l14-8Z',
  pause: 'M6 4h4v16H6Zm8 0h4v16h-4Z',
  loop: 'M3 11V9a3 3 0 0 1 3-3h14m-4-4 4 4-4 4m5 3v2a3 3 0 0 1-3 3H4m4-4-4 4 4 4',
  down: 'M6 9l6 6 6-6',
  close: 'M6 6l12 12M6 18 18 6',
  drag: 'M12 3v18M3 12h18M9 6l3-3 3 3m0 12-3 3-3-3m-3-3-3-3 3-3m12 0 3 3-3 3',
  move: 'M3 12h17m-6-6 6 6-6 6',
  joint: 'M4 3v6l5 5m0-4v4H5m15 7v-6l-5-5m0 4v-4h4',
  drive: 'M4 6h7m5 0h4M4 12h3m5 0h8M4 18h9m5 0h2M14 4v4M10 10v4M16 16v4',
  grip: 'M12 2v5m-7 12-2-3V7h18v9l-2 3M8 7v8m8-8v8',
  signal: 'M9 18h6m-5 3h4m-5-6q-4-3-4-6a7 7 0 1 1 14 0q0 3-4 6',
  hit: 'M4 12l5 5L20 6',
  finish: 'M5 22V3m0 1c6-5 9 4 15-1v11c-6 5-9-4-15 1',
  error: 'M12 7v6m0 3v1M2 12a10 10 0 1 1 20 0 10 10 0 1 1-20 0',
  change: 'M11 5V2L7 6l4 4V7m1-1a7 7 0 1 1-7 7',
  assist: 'M3 4h18v13H9l-6 4ZM7 9h10m-10 4h5',
  agent: 'M4 5h16v14H4Zm4 4 3 3-3 3m5 0h3',
  locate: 'M19 12a7 7 0 1 1-14 0 7 7 0 1 1 14 0M12 2v6m0 8v6M2 12h6m8 0h6',
  clock: 'M12 6v6l4 2m6-2a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
  'spell-it': 'M3 7h8v11H3Zm10-2h8v11h-8ZM6 14l1-4 1 4m8-6h2v4h-2z',
  'light-chase': 'M3 3h7v7H3Zm11 0h7v7h-7ZM3 14h7v7H3Zm11 0h7v7h-7Zm-9-9 3 3M5 8l3-3',
  'domino-relay': 'M3 5h4v15H3Zm7 0h4v15h-4Zm6 1 3-1 4 14-3 1Z',
  'pick-and-place': 'M4 2h16m-8 0v4M5 11V6h14v5M8 11h8v8H8ZM2 18v4h20v-4',
};
export function icon(kind) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', 'icon');
  path.setAttribute('d', symbols[kind] || symbols.orbit);
  path.setAttribute('stroke', 'currentColor');
  path.setAttribute('stroke-width', kind === 'pause' ? 0 : 1.8);
  path.setAttribute('stroke-linecap', 'round');
  path.setAttribute('stroke-linejoin', 'round');
  path.setAttribute(
    'fill',
    ['play', 'pause', 'restart', 'next'].includes(kind) ? 'currentColor' : 'none',
  );
  svg.append(path);
  return svg;
}
