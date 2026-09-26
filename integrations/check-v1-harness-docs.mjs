// Optional documentation validation, no model calls or browser automation.
// npm install --prefix .stratum/docs-tools --ignore-scripts --no-audit --no-fund mermaid@12.0.0 happy-dom@20.14.5
import { readFile, access } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, resolve } from 'node:path';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(resolve(root, '.stratum/docs-tools/package.json'));
const { Window } = await import(pathToFileURL(require.resolve('happy-dom')));
const window = new Window();
globalThis.window = window;
globalThis.document = window.document;
const { default: mermaid } = await import(pathToFileURL(require.resolve('mermaid')));
mermaid.initialize({ startOnLoad: false, securityLevel: 'strict' });
const source = await readFile(resolve(root, 'TECHNICAL_V1_HARNESS.md'), 'utf8');
const blocks = [...source.matchAll(/```mermaid\s*\n([\s\S]*?)```/g)];
for (const [index, block] of blocks.entries()) {
  const parsed = await mermaid.parse(block[1]);
  if (!parsed) throw new Error(`Diagram ${index + 1} did not parse`);
}
const links = [...source.matchAll(/\[[^\]]+\]\(([^)]+)\)/g)]
  .map(match => match[1]).filter(link => !/^(https?:|#)/.test(link));
for (const link of links) await access(resolve(root, link.split('#')[0]));
console.log(JSON.stringify({ mermaid_diagrams_parsed: blocks.length, local_links_checked: links.length, model_calls: 0 }));
window.happyDOM.abort();
