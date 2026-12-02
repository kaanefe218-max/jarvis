// Mavi arayüz uçtan uca test yardımcıları: GERÇEK Python sunucusu (mavi_harness.py) + gerçek Chromium (WebGL2/WebAudio).
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');
const http = require('http');

function startHarness(env = {}) {
  return new Promise((resolve, reject) => {
    const py = process.env.MAVI_PY || '/usr/bin/python3.12';
    const p = spawn(py, [path.join(__dirname, '..', 'mavi_harness.py')], { env: { ...process.env, JARVIS_NO_SOUND: '1', ...env }, stdio: ['pipe', 'pipe', 'inherit'] });
    let buf = '';
    p.stdout.on('data', (d) => { buf += d; const i = buf.indexOf('\n'); if (i >= 0) { try { resolve({ proc: p, ...JSON.parse(buf.slice(0, i)) }); } catch (e) { reject(e); } buf = ''; } });
    p.on('exit', (c) => reject(new Error('harness çıktı ' + c)));
    setTimeout(() => reject(new Error('harness zaman aşımı')), 20000);
  });
}
function ctl(h, body) {
  return new Promise((res, rej) => {
    const u = new URL(h.control); const data = JSON.stringify(body);
    const r = http.request({ host: u.hostname, port: u.port, method: 'POST', headers: { 'Content-Length': Buffer.byteLength(data) } }, (m) => { let s = ''; m.on('data', (d) => (s += d)); m.on('end', () => res(JSON.parse(s))); });
    r.on('error', rej); r.end(data);
  });
}
async function launch(h, { w = 1600, h: hh = 900, dsf = 1, query = '' } = {}) {
  const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required', '--ignore-gpu-blocklist'] });
  const ctx = await browser.newContext({ viewport: { width: w, height: hh }, deviceScaleFactor: dsf });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push('pageerror: ' + e.message + ' ' + (e.stack || '').split('\n').slice(0, 3).join(' | ')));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  await page.goto(h.url + query);
  return { browser, page, errors };
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
module.exports = { startHarness, ctl, launch, sleep };
