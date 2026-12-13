#!/usr/bin/env node
/**
 * Bağımlılıksız JS sağlık kontrolü:
 *  1) her frontend/js altındaki .js dosyasını ESM olarak sözdizimi kontrol eder
 *  2) import grafiğini doğrular (relative dosyalar + importmap çıplak modülleri)
 *
 * Kullanım: node tools/js_check.mjs
 */
import { readdirSync, readFileSync, existsSync, statSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';

const root = resolve(process.cwd(), 'frontend', 'js');
const allowedBare = new Set([
  'three',
  '@pixiv/three-vrm',
  '@pixiv/three-vrm-animation',
]);
const allowedBarePrefix = ['three/addons/'];

function walk(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    const st = statSync(full);
    if (st.isDirectory()) out.push(...walk(full));
    else if (name.endsWith('.js')) out.push(full);
  }
  return out;
}

const files = walk(root);
const errors = [];
const importRe = /(?:from\s+|import\s*\(\s*)['"]([^'"]+)['"]/g;

for (const file of files) {
  const src = readFileSync(file, 'utf8');
  const rel = file.slice(root.length + 1);
  const check = spawnSync(process.execPath, ['--input-type=module', '--check'], {
    input: src,
    encoding: 'utf8',
  });
  if (check.status !== 0) {
    errors.push(`${rel}: sözdizimi\n${(check.stderr || '').trim()}`);
    continue;
  }
  let m;
  while ((m = importRe.exec(src))) {
    const spec = m[1].replace(/[?#].*$/, '');   // cache-busting ?v=… is not part of the file name
    if (spec.startsWith('.')) {
      const target = resolve(dirname(file), spec);
      if (!existsSync(target)) errors.push(`${rel}: import yok -> ${spec}`);
    } else if (spec.startsWith('/static/')) {
      const target = resolve(process.cwd(), 'frontend', spec.slice('/static/'.length));
      if (!existsSync(target)) errors.push(`${rel}: absolute import yok -> ${spec}`);
    } else if (!allowedBare.has(spec) && !allowedBarePrefix.some((p) => spec.startsWith(p))) {
      errors.push(`${rel}: importmap dışı modül -> ${spec}`);
    }
  }
}

if (errors.length) {
  for (const e of errors) console.error('[FAIL] ' + e);
  console.error(`JS CHECK: ${errors.length} hata`);
  process.exit(1);
}
console.log(`JS CHECK: 0 hata (${files.length} dosya)`);
