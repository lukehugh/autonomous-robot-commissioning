// The Python wheel ships this prebuilt. No npm, network or server is required to replay.
import { build } from 'esbuild';
import { gzipSync } from 'node:zlib';
import { writeFileSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

process.chdir(fileURLToPath(new URL('.', import.meta.url)));
const read = (path) => readFileSync(path, 'utf8');
const js = await build({
  entryPoints: ['main.js'],
  bundle: true,
  format: 'iife',
  minify: true,
  legalComments: 'inline',
  target: 'es2022',
  write: false,
});
const css = await build({
  entryPoints: ['style.css'],
  bundle: true,
  minify: true,
  loader: { '.woff2': 'dataurl' },
  write: false,
});
const licenses = [
  'three/LICENSE',
  '@fontsource-variable/manrope/LICENSE',
  '@fontsource/ibm-plex-mono/LICENSE',
].map((path) => read('node_modules/' + path));
licenses.push(
  read('../src/arc/playground/equipment/NOTICE.md'),
  read('../src/arc/playground/equipment/LICENSE'),
  read('../LICENSE'),
);
const html = read('index.html')
  .replace('/* STYLE */', () => css.outputFiles[0].text)
  .replace('/* APPLICATION */', () => js.outputFiles[0].text.replaceAll('</script', '<\\/script'))
  .replace('ASSET_NOTICES', () =>
    licenses.join('\n\n').replaceAll('&', '&amp;').replaceAll('<', '&lt;'),
  );
const built = gzipSync(html, { level: 9 });
writeFileSync('../src/arc/viewer/static/player.html.gz', built);
console.log('Bundled viewer', built.length, 'bytes compressed');
