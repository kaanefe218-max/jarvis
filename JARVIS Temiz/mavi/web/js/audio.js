// SILENT AWAKENING: özgün, yumuşak, tok ses sentezi (WebAudio). Telifli kayıt YOK.
// Sabitler mavi/ses_fx.py ile BİREBİR aynıdır (testle karşılaştırılır).
//
// Kristal çing: 523.25 / 784 / 1046.5 Hz, göreli genlik 0.22 / 0.065 / 0.018, yükselme 0.012 s,
//               sönüm sabitleri 0.16 / 0.11 / 0.075 s, toplam 0.65 s, yalnız sinüs, başlangıç düzeyi 0.40.
// Enerji sesi:  48 → 71 Hz yumuşak yükselen temel sinüs + düşük seviyeli ikinci harmonik, yumuşak zarf.
export const CHIME = {
  freqs: [523.25, 784, 1046.5], amps: [0.22, 0.065, 0.018], attack: 0.012, tau: [0.16, 0.11, 0.075], total: 0.65, volume: 0.40,
};
export const HUM = { f0: 48, f1: 71, h2: 0.28 };

/** Çingi herhangi bir BaseAudioContext'e (gerçek ya da Offline) `when` saniyesinde planlar. */
export function scheduleChime(ctx, when, volume = CHIME.volume, dest = ctx.destination) {
  const master = ctx.createGain();
  master.gain.setValueAtTime(volume, when);
  master.gain.setValueAtTime(volume, when + CHIME.total - 0.04);
  master.gain.linearRampToValueAtTime(0, when + CHIME.total);          // kesik bitiş yok
  master.connect(dest);
  CHIME.freqs.forEach((f, i) => {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = 'sine'; o.frequency.setValueAtTime(f, when);
    g.gain.setValueAtTime(0, when);
    g.gain.linearRampToValueAtTime(CHIME.amps[i], when + CHIME.attack);  // ≈12 ms yükselme
    g.gain.setTargetAtTime(0, when + CHIME.attack, CHIME.tau[i]);        // üstel sönüm
    o.connect(g); g.connect(master);
    o.start(when); o.stop(when + CHIME.total);
  });
  return master;
}

/** Enerji uğultusu: parçacıklar çoğaldıkça güçlenir; `curve` 0-1 zarf noktaları (yumuşak). */
export function scheduleEnergy(ctx, when, duration, peak = 0.12, dest = ctx.destination, reverse = false) {
  const o1 = ctx.createOscillator(), o2 = ctx.createOscillator(), g1 = ctx.createGain(), g2 = ctx.createGain(), env = ctx.createGain();
  o1.type = o2.type = 'sine';
  const a = reverse ? HUM.f1 : HUM.f0, b = reverse ? HUM.f0 : HUM.f1;
  o1.frequency.setValueAtTime(a, when); o1.frequency.linearRampToValueAtTime(b, when + duration);
  o2.frequency.setValueAtTime(a * 2, when); o2.frequency.linearRampToValueAtTime(b * 2, when + duration);
  g1.gain.value = 1; g2.gain.value = HUM.h2;
  const N = 64, curve = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    const x = i / (N - 1);
    const rise = Math.min(1, x / 0.65), fall = Math.min(1, (1 - x) / 0.25);
    const sm = (v) => 0.5 - 0.5 * Math.cos(Math.PI * Math.max(0, Math.min(1, v)));
    curve[i] = reverse ? (0.5 + 0.5 * Math.cos(Math.PI * x)) * Math.min(1, x / 0.03) : sm(rise) * sm(fall) * (0.35 + 0.65 * x);
  }
  env.gain.setValueAtTime(0, when);
  env.gain.setValueCurveAtTime(curve, when, duration);
  o1.connect(g1); o2.connect(g2); g1.connect(env); g2.connect(env);
  const out = ctx.createGain(); out.gain.value = peak / 1.28; env.connect(out); out.connect(dest);
  o1.start(when); o2.start(when); o1.stop(when + duration + 0.05); o2.stop(when + duration + 0.05);
  return out;
}

export class UiAudio {
  constructor() { this.ctx = null; this.volume = CHIME.volume; this.enabled = true; this.log = []; }
  ensure() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      this.ctx = new AC({ latencyHint: 'interactive' });
    }
    if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
    return this.ctx;
  }
  setVolume(v01) { this.volume = Math.max(0, Math.min(1, v01)); }
  setEnabled(on) { this.enabled = !!on; }
  /** Hazırlık: sayfa açılırken bağlam uyanık olsun (ilk sesin gecikmesi olmasın). */
  warm() { this.ensure(); }
  energy(duration, reverse = false) {
    const c = this.ensure(); if (!c || !this.enabled || this.volume <= 0) return;
    scheduleEnergy(c, c.currentTime + 0.02, duration, 0.30 * this.volume / CHIME.volume * 0.4, c.destination, reverse);
  }
  /** Çingi `perfMs` (performance.now() ekseni) anında DUYULACAK şekilde planlar: çıkış gecikmesi telafi edilir. */
  chimeAtPerf(perfMs) {
    const c = this.ensure(); if (!c || !this.enabled || this.volume <= 0) return null;
    const lat = (c.outputLatency || 0) + (c.baseLatency || 0);
    const dt = (perfMs - performance.now()) / 1000 - lat;
    const when = c.currentTime + Math.max(0.005, dt);
    scheduleChime(c, when, this.volume);
    const rec = { type: 'chime', perf: perfMs, ctxWhen: when, latency: lat, ctxNow: c.currentTime, perfNow: performance.now() };
    this.log.push(rec); return rec;
  }
  chimeNow() { return this.chimeAtPerf(performance.now()); }
}
export const audio = new UiAudio();
