// Electric Blue OS — ana düzenleyici. Çekirdek durumu, çember, ses ve ekranlar GERÇEK JARVIS olaylarına (SSE) bağlıdır.
import { api, cmd, connect, on, store, QUERY } from './api.js';
import { Core } from './core.js';
import { Ring } from './ring.js';
import { Genesis, T } from './genesis.js';
import { audio } from './audio.js';
import { Hud, esc } from './hud.js';

const $ = (s) => document.querySelector(s);
const app = { s: {}, view: 'home', go: null, hud: null, core: null, ring: null, audio, lay: null, layT: null, views: {} };
window.__mavi = app;

let core;
try { core = new Core($('#gl')); }
catch (e) { document.body.classList.add('nogl'); cmd('gl_hata', { hata: String(e).slice(0, 120) }); throw e; }
const ring = new Ring();
const hud = new Hud(app);
Object.assign(app, { core, ring, hud });

// ------------------------------------------------------------------ yerleşim
function layoutFor(view) {
  const W = innerWidth, H = innerHeight;
  if (view === 'home') return { cx: W / 2, cy: H * 0.46, r: Math.min(W, H) * 0.215, D: 5 };
  if (view === 'brain') return { cx: W / 2, cy: H / 2, r: Math.min(W, H) * 0.032, D: 5 };
  return { cx: W / 2, cy: 46, r: 22, D: 5 };                       // stüdyo / ayarlar: küçültülmüş canlı çekirdek, tek ilerleme göstergesi
}
const RING_K = 1.09;
function applyLayout(l) {
  core.setLayout(l.cx, l.cy, l.r, l.D);
  ring.layout(l.cx, l.cy, l.r * RING_K);
  const st = document.documentElement.style;
  st.setProperty('--core-x', l.cx + 'px'); st.setProperty('--core-y', l.cy + 'px'); st.setProperty('--core-r', l.r + 'px');
}
app.lay = layoutFor('home'); app.layT = app.lay; applyLayout(app.lay); app.applyLayout = applyLayout;
addEventListener('resize', () => { core.resize(); app.layT = layoutFor(app.view); app.lay = { ...app.layT, ...(app.diving ? { D: app.lay.D } : {}) }; applyLayout(app.lay); });

// ------------------------------------------------------------------ durum → arayüz
let genesisDone = false, closing = false;
function applyState(s) {
  app.s = s;
  if (!genesisDone && !app.skipGen) return;
  if (!closing) core.setState(s.durum || 'idle');
  document.body.classList.toggle('sleep', !!s.uyku);
  document.body.classList.toggle('focus', !!s.odak);
  core.setVisible(!s.uyku && !closing);
  hud.mic(s.mik_sessiz); hud.cam(s.kamera);
  const warn = s.durum === 'error' || s.durum === 'repair';
  const label = s.durum === 'idle' ? '' : (s.durum === 'error' && s.hata ? s.hata : s.etiket);
  hud.status(label, warn);
}
function applyAyar(a) {
  if (!a || !Object.keys(a).length) return;
  core.setQuality(a.mavi_kalite === 'auto' || !a.mavi_kalite ? 'auto' : a.mavi_kalite);
  audio.setEnabled(a.ui_sound !== false);
  if (typeof a.ui_sound_volume === 'number') audio.setVolume(a.ui_sound_volume / 100);
}

let started = false;
function startGenesis() {
  if (started) return; started = true;
  core.update(0.016); core.render();                              // gölgelendirici derleme ısınması (açılış akıcı olsun)
  const speed = parseFloat(QUERY.get('hiz') || '1') || 1;
  app.genesis = new Genesis({
    core, ring, audio, speed,
    reveal: (n) => hud.reveal(n),
    onDone: (log) => {
      genesisDone = true; document.body.classList.remove('booting'); hud.reveal('status');
      app.genesisLog = log;
      applyState(app.s); ring.apply(app.s.halka);
      cmd('genesis_bitti');                                       // Python: gerçek tanılamaya göre sesli selam
    },
  });
  app.genesis.start();
}

on('snap', (s) => {
  app.s = s;
  ring.lastSeq = s.halka ? s.halka.tamam_seq : 0;                  // açılıştan önce bitmiş işler için sahte tamamlanma animasyonu yok
  hud.system(s.sistem); hud.weather(s.hava, s.konum);
  if (s.satirlar && s.satirlar.length) hud.setLines(s.satirlar);
  applyAyar(s.ayar);
  if (!s.ayar || !Object.keys(s.ayar).length) api('/api/settings').then((r) => { const a = {}; (r.ayarlar || []).forEach((x) => (a[x.anahtar] = x.deger)); applyAyar(a); app.s.ayar = a; });
  Object.values(s.paneller || {}).forEach((p) => hud.panel(p));
  if (s.uyku) { document.body.classList.add('sleep'); }
  if (s.acilis === 'tamam') { app.skipGen = true; genesisDone = true; document.body.classList.remove('booting'); hud.revealAll(); ring.setDrawn(1); core.visK = s.uyku ? 0 : 1; core.visT = core.visK; applyState(s); }
  else startGenesis();
  ring.apply(s.halka);
});
on('durum', (d) => {
  if (d.sistem !== undefined) hud.system(d.sistem);
  if (d.hava !== undefined || d.konum !== undefined) hud.weather(app.s.hava, app.s.konum);
  if (d.ayar !== undefined) applyAyar(d.ayar);
  applyState(app.s);
});
on('halka', (h) => { ring.apply(h); refreshTasksPanel(); });
on('seviye', (e) => { if (app.s.durum === 'speaking') core.setVoice(Math.min(1, e.voice * 1.4)); else core.setVoice(0); });
on('satir', (e) => hud.setLines(e.satirlar));
on('panel', (e) => hud.panel(e.p));
on('panel_kapat', (e) => hud.closePanel(e.id));
on('ui', (e) => { if (e.d.ekran) app.go(e.d.ekran); });
on('uyku', (e) => { app.s.uyku = e.uyku; applyState(app.s); });
on('kapanis', () => closeSequence());
on('tur_sonu', () => {});

ring.onComplete = () => audio.chimeNow();                          // görev bitti: çember tamamlandı karesinde çing
ring.onClick = () => openTasksPanel();

function openTasksPanel() {
  const h = app.s.halka || {};
  hud.panel({ id: 'gorevler', baslik: 'Görevler', tur: 'gorevler', govde: h.gorevler || [] });
}
function refreshTasksPanel() { if (hud.panels.has('gorevler')) openTasksPanel(); }

// ------------------------------------------------------------------ ekranlar
async function load(name) {
  if (app.views[name]) return app.views[name];
  try { const m = await import(`./${name}.js`); app.views[name] = m.default(app); return app.views[name]; }
  catch (e) { console.error('görünüm yüklenemedi', name, e); hud.flash(`${name} ekranı yüklenemedi`, true); return null; }
}
app.go = async function go(view) {
  if (view === app.view || app.busyGo) return;
  app.busyGo = true;
  const prev = app.view;
  try {
    if (prev !== 'home') await app.views[prev]?.leave?.(view);
    if (view === 'home') { app.view = 'home'; app.layT = layoutFor('home'); document.body.classList.remove('inview'); }
    else {
      const v = await load(view === 'brain' ? 'brain' : view);
      if (!v) return;
      app.view = view; app.layT = layoutFor(view); document.body.classList.add('inview');
      await v.enter(prev);
    }
  } finally { app.busyGo = false; }
};

addEventListener('dblclick', (e) => {                              // çekirdeğe çift tık: beyin ↔ ana ekran
  if (document.body.classList.contains('booting')) return;
  const l = app.lay, d = Math.hypot(e.clientX - l.cx, e.clientY - l.cy);
  if (d > Math.max(l.r * 1.25, 40) || e.target.closest('.hp,#agentCard,#brain-sys,.page,#composer,#dock,#top,.chip')) return;
  app.go(app.view === 'brain' ? 'home' : 'brain');
});
addEventListener('keydown', (e) => { if (e.key === 'Escape' && app.view !== 'home') app.go('home'); });
addEventListener('keydown', (e) => { if (e.key === 'F11') { e.preventDefault(); cmd('tam_ekran', { on: !document.fullscreenElement }); } });

// ------------------------------------------------------------------ kapanış
function closeSequence() {
  if (closing) return; closing = true;
  document.body.classList.add('closing');
  audio.energy(3.2, true);
  core.setVisible(false);
  const t0 = performance.now();
  (function step() {
    const f = Math.max(0, 1 - (performance.now() - t0) / 2200);
    ring.setDrawn(f * f * (3 - 2 * f));                            // çember ters yönde söner
    if (f > 0) requestAnimationFrame(step);
  })();
}

// ------------------------------------------------------------------ ana döngü
let last = performance.now(), frames = 0, fpsT = last;
function frame(now) {
  requestAnimationFrame(frame);
  if (document.hidden) { last = now; return; }
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  if (app.genesis) app.genesis.step(now);
  // yerleşim yumuşak geçişi
  const k = 1 - Math.exp(-dt / 0.28), a = app.lay, b = app.layT;
  if (!app.diving && b && (Math.abs(a.cx - b.cx) + Math.abs(a.cy - b.cy) + Math.abs(a.r - b.r) > 0.05)) {
    app.lay = { cx: a.cx + (b.cx - a.cx) * k, cy: a.cy + (b.cy - a.cy) * k, r: a.r + (b.r - a.r) * k, D: app.diving ? a.D : 5 };
    applyLayout(app.lay);
  }
  const sleepIdle = app.s.uyku && core.visK === 0 && !closing;
  if (!sleepIdle) core.update(dt); else core.update(dt * 0.0);
  ring.tick(dt);
  if (!sleepIdle || !app._clearedSleep) {
    core.render(true); app.renders = (app.renders || 0) + 1;
    app._clearedSleep = sleepIdle;
  }
  app.views[app.view]?.frame?.(dt, now);
  frames++; if (now - fpsT > 1000) { app.fps = frames * 1000 / (now - fpsT); frames = 0; fpsT = now; }
}
requestAnimationFrame(frame);
setTimeout(() => { if (!started && !store.connected) startGenesis(); }, 2500);   // köprü yoksa bile açılış oynar (test/önizleme)

// çekirdek kalite otomatik düştüğünde kullanıcıya sessizce bildirilir
core.onQuality = (q, ms) => cmd('kalite_bildir', { kalite: q, ms: Math.round(ms) });

Object.assign(app, {
  debug: () => ({ ...core.debug(), fps: app.fps, view: app.view, genesisDone, ringDrawn: ring.drawn, ringDisp: ring.disp, ringIndet: ring.indet }),
  skipGenesis: () => app.genesis?.skip(),
});
// JARVIS penceresine gömülüyken tarayıcının kendi başlık çubuğu görünmesin: kalınlığı ölçülüp JARVIS'e bildirilir
function reportFrame() {
  const dpr = devicePixelRatio || 1, side = Math.max(0, (outerWidth - innerWidth) / 2), top = Math.max(0, outerHeight - innerHeight - side);
  cmd('cerceve', { ust: Math.round(top * dpr), yan: Math.round(side * dpr) });
}
addEventListener('load', () => setTimeout(reportFrame, 600));
addEventListener('resize', () => setTimeout(reportFrame, 300));
addEventListener('keydown', (e) => { if (e.key === 'F10') { e.preventDefault(); cmd('mini', { on: true }); } });
connect();
