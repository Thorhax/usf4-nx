// pgr4-nx (2026-12-11, the user: "please add this" (blacklight_reswitch's LSFG frame generation), "my dll is here ..."):
// the LSFG shader cache from the player's own Lossless.dll (Lossless Scaling), for <the port's folder>/lsfg/Cache (the base: the web installer makes it in the browser the same way). It
// runs blacklight_reswitch's preparer (installer/wasm/lsfgprep-bundle.js of https://github.com/lemasterxar5/blacklight_reswitch:
// lsfg-deko3d + SPIRV-Cross + uam built to WebAssembly, GPL-3.0) as its installer runs it in the browser, but in an empty
// Node VM context (no require, no process, no file system, no network): this script hands it the DLL's bytes and writes
// the files it returns. Neither the bundle, the DLL nor the cache belongs in this repository; the cache is the player's.
//   node tools/lsfg_prepare.mjs <lsfgprep-bundle.js> <Lossless.dll> <OUT>    (then copy OUT to sdmc:/config/lsfg/Cache/Deko3D: the base's ports 732-733)
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import vm from 'node:vm';

const [bundlePath, dllPath, outDir] = process.argv.slice(2);
const dll = readFileSync(dllPath);
if (dll.length < 1024 || dll[0] !== 0x4d || dll[1] !== 0x5a)
  throw new Error('not a DLL');

const box = {
  self: { location: { href: '' } },
  console: { log: () => {}, warn: (m) => process.stderr.write('[warn] ' + m + '\n'), error: (m) => process.stderr.write('[err] ' + m + '\n') },
  TextDecoder, TextEncoder,
  performance: { now: () => performance.now() },
  setTimeout, clearTimeout,
  crypto: { getRandomValues: (a) => globalThis.crypto.getRandomValues(a) },
};
box.globalThis = box;
const ctx = vm.createContext(box);
vm.runInContext(readFileSync(bundlePath, 'utf8'), ctx, { timeout: 30000 });
const wasmB64 = vm.runInContext('self.LSFGPREP.wasm', ctx);
const wasm = Buffer.from(wasmB64, 'base64');
vm.runInContext(vm.runInContext('self.LSFGPREP.js', ctx), ctx, { timeout: 30000 });
box.__wasm = new Uint8Array(wasm);
box.__log = (m) => process.stderr.write('[lsfgprep] ' + m + '\n');
const M = await vm.runInContext(
  'createLsfgPrep({ wasmBinary: __wasm, print: () => {}, printErr: (m) => __log(m) })', ctx);
M.FS.writeFile('/Lossless.dll', new Uint8Array(dll.buffer, dll.byteOffset, dll.length));
for (const [label, perf] of [['Performance', 1], ['Quality', 0]]) {
  const t0 = Date.now();
  const out = '/out/' + label;
  M.FS.mkdirTree(out);
  const rc = M.ccall('lsfgprep_run', 'number', ['string', 'string', 'number'], ['/Lossless.dll', out, perf]);
  if (rc !== 0)
    throw new Error(label + ': ' + (M.UTF8ToString(M.ccall('lsfgprep_error', 'number', [], [])) || 'code ' + rc));
  const dir = join(outDir, label);
  mkdirSync(dir, { recursive: true });
  let files = 0, bytes = 0;
  for (const name of M.FS.readdir(out)) {
    if (name === '.' || name === '..')
      continue;
    const data = M.FS.readFile(out + '/' + name);
    writeFileSync(join(dir, name), data);
    files++;
    bytes += data.length;
  }
  console.log(`${label}: ${files} files, ${bytes} bytes, ${((Date.now() - t0) / 1000).toFixed(1)} s`);
}
