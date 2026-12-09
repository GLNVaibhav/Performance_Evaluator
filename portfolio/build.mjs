import { cp, mkdir, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const source = new URL('./site/', import.meta.url);
const output = new URL('./dist/', import.meta.url);
const article = await readFile(new URL('index.html', source), 'utf8');
if (/https?:\/\/(?:localhost|127\.0\.0\.1)|\.ts\.net|\/api\/v1/.test(article)) {
  throw new Error('The portfolio must not contain operator URLs or execution endpoints');
}
await mkdir(output, { recursive: true });
await cp(fileURLToPath(source), fileURLToPath(output), { recursive: true });
