// FLUID GENESIS — sinematik açılış. Zamanlama şartnamedeki örnekle aynıdır (saniye):
//  0–0.40 tam siyah · 0.55 ilk parçacık · 0.87→3 · 1.16→7 · 1.43→10 · 1.71→20 · 1.98→30 · 2–4.18 hızlanan yoğunlaşma
//  (65→190→720→2.500→8.500→22.000→40.000) · 4.40–6.55 tek hareketle kesintisiz çember (saat 12'den saat yönünde) ·
//  6.55 kristal çing · 6.60–8.20 arayüz elemanları sırayla belirir.
// Parçacık sayıları birer kilometre taşıdır; aralarda sert sıçrama yoktur (log uzayında sürekli geçiş + yumuşatma).
export const MILESTONES = [
  [0.40, 0], [0.55, 1], [0.87, 3], [1.16, 7], [1.43, 10], [1.71, 20], [1.98, 30],
  [2.35, 65], [2.70, 190], [3.05, 720], [3.40, 2500], [3.70, 8500], [3.97, 22000], [4.18, 40000],
];
export const T = { ringStart: 4.40, ringEnd: 6.55, spreadStart: 1.98, spreadEnd: 4.45, revealStart: 6.60, revealEnd: 8.20, firstParticle: 0.55 };
const REVEAL = [[6.60, 'left'], [6.85, 'right'], [7.10, 'top'], [7.40, 'composer'], [7.70, 'dock']];
const easeIO = (x) => x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
const ss = (x) => { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); };

/** Zamana göre HEDEF parçacık sayısı (log uzayında sürekli; ilk parçacık yumuşakça belirir). */
export function countAt(t) {
  const M = MILESTONES;
  if (t <= M[0][0]) return 0;
  if (t >= M[M.length - 1][0]) return M[M.length - 1][1];
  for (let i = 0; i < M.length - 1; i++) {
    const [ta, na] = M[i], [tb, nb] = M[i + 1];
    if (t >= ta && t <= tb) {
      const f = (t - ta) / (tb - ta);
      if (na === 0) return ss(f) * nb;
      return Math.exp(Math.log(na) + f * (Math.log(nb) - Math.log(na)));
    }
  }
  return 0;
}

export class Genesis {
  constructor({ core, ring, audio, reveal, onDone, speed = 1 }) {
    Object.assign(this, { core, ring, audio, reveal, onDone, speed });
    this.t0 = 0; this.running = false; this.sm = 0; this.revealed = new Set(); this.chimeScheduled = false;
    this.log = { ringDone: null, chime: null, chimeStart: null, ringStart: null, particleMarks: [], frames: [] };
    this._marks = new Set(); this.energyStarted = false; this._last = 0;
  }
  start(now = performance.now()) {
    this.t0 = now; this.running = true; this._last = now;
    this.core.genesis = { count: 0, spread: 0 };
    this.core.setState('idle');
    this.ring.setDrawn(0);
    this.audio.ensure();
  }
  now() { return this.running ? (performance.now() - this.t0) / 1000 * this.speed : 0; }
  step(now) {
    if (!this.running) return false;
    const t = (now - this.t0) / 1000 * this.speed;
    const dt = Math.max(0.001, (now - this._last) / 1000); this._last = now;
    this.log.frames.push(dt * 1000);
    // parçacık sayısı: sürekli hedefe yumuşak yaklaşır (kilometre taşları arasında basamak yok)
    const target = countAt(t);
    this.sm += (target - this.sm) * (1 - Math.exp(-dt / 0.045));
    if (target > 100 && target - this.sm < target * 0.004) this.sm = target;      // asimptot gecikmesi olmasın: kilometre taşı zamanında tamamlanır
    if (t < T.firstParticle - 0.02) this.sm = Math.min(this.sm, target);
    const spread = easeIO(Math.max(0, Math.min(1, (t - T.spreadStart) / (T.spreadEnd - T.spreadStart))));
    this.core.genesis = { count: this.sm, spread };
    for (const [n, label] of [[1, 'n1'], [3, 'n3'], [7, 'n7'], [10, 'n10'], [20, 'n20'], [30, 'n30'], [65, 'n65'], [190, 'n190'], [720, 'n720'],
      [2500, 'n2500'], [8500, 'n8500'], [22000, 'n22000'], [40000, 'n40000']]) {
      if (!this._marks.has(label) && this.sm >= n - 0.5) { this._marks.add(label); this.log.particleMarks.push({ n, t: +t.toFixed(3) }); }
    }
    // enerji sesi: ilk parçacıkla başlar, küre oluşurken güçlenir, çing anında biter (sürekli uğultu yok)
    if (!this.energyStarted && t >= T.firstParticle) { this.energyStarted = true; this.audio.energy((T.ringEnd - T.firstParticle) / this.speed); }
    // çember: tek hareketle 360°
    const rf = Math.max(0, Math.min(1, (t - T.ringStart) / (T.ringEnd - T.ringStart)));
    if (rf > 0 && this.log.ringStart === null) this.log.ringStart = performance.now();
    this.ring.setDrawn(easeIO(rf));
    // çing: çember 360°'ye ulaştığı ANDA (çıkış gecikmesi telafili, önceden planlanır)
    if (!this.chimeScheduled && t >= T.ringEnd - 0.25) {
      this.chimeScheduled = true;
      const when = this.t0 + (T.ringEnd / this.speed) * 1000;
      const rec = this.audio.chimeAtPerf(when);
      this.log.chime = { targetPerf: when, rec };
    }
    if (rf >= 1 && this.log.ringDone === null) this.log.ringDone = performance.now();
    for (const [at, name] of REVEAL) if (t >= at && !this.revealed.has(name)) { this.revealed.add(name); this.reveal(name); }
    if (t >= T.revealEnd) { this.running = false; this.core.genesis = null; this.core.visK = 1; this.onDone && this.onDone(this.log); }
    return this.running;
  }
  skip() {
    if (!this.running) return;
    this.running = false; this.core.genesis = null; this.core.visK = 1; this.ring.setDrawn(1);
    for (const [, n] of REVEAL) { this.revealed.add(n); this.reveal(n); }
    this.onDone && this.onDone(this.log);
  }
}
