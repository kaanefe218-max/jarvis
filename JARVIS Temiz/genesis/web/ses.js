// Silent Awakening: özgün WebAudio sentezi (kayıt/dosya yok, filmden ses yok).
// Enerji: 48→71 Hz yumuşak yükselen sinüs + düşük ikinci harmonik, ani genlik sıçraması yok, açılış bitince söner.
// Çing: 523,25 / 784 / 1046,5 Hz sinüs, genlik 0,22/0,065/0,018, ~12 ms yükselme, sönüm sabitleri 0,16/0,11/0,075 sn, ~0,65 sn.
// Saat: AudioContext. Görüntü, duyulan sesin saatiyle (getOutputTimestamp) ilerler → çing ile halka aynı anda.

export class Sound {
  constructor(){
    this.ctx = null;
    this.volume = 0.4;
    this.master = null;
    this.hum = null;
    try {
      this.ctx = new (window.AudioContext || window.webkitAudioContext)({latencyHint:'interactive'});
      this.master = this.ctx.createGain();
      this.master.gain.value = this.volume;
      this.master.connect(this.ctx.destination);
    } catch (e) { this.ctx = null; }
  }

  ok(){ return !!this.ctx && this.ctx.state === 'running'; }
  async resume(){ try { if (this.ctx && this.ctx.state !== 'running') await this.ctx.resume(); } catch (e) {} }

  setVolume(v){
    this.volume = Math.max(0, Math.min(1, v));
    if (this.master) this.master.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.05);
  }

  // Duyulan sesin bağlam saati (sn). Ses yoksa performance saati.
  now(){
    if (!this.ok()) return performance.now()/1000;
    const ts = this.ctx.getOutputTimestamp ? this.ctx.getOutputTimestamp() : null;
    if (ts && ts.contextTime > 0) return ts.contextTime + (performance.now() - ts.performanceTime)/1000;
    return this.ctx.currentTime - (this.ctx.outputLatency || this.ctx.baseLatency || 0);
  }
  // görsel saat (now) → zamanlama saati (currentTime) farkı
  lead(){ return this.ok() ? Math.max(0, this.ctx.currentTime - this.now()) : 0; }

  // Açılış enerjisi: t0 = parçacıkların başladığı an, peak = küre tamamlandığı an, end = çember kapandığı an (görsel saat)
  energy(t0, peak, end){
    if (!this.ok()) return;
    const c = this.ctx, L = this.lead();
    const a = t0 + L, p = peak + L, e = end + L;
    const g = c.createGain(); g.gain.value = 0; g.connect(this.master);
    const o1 = c.createOscillator(); o1.type = 'sine';
    const o2 = c.createOscillator(); o2.type = 'sine';
    const g2 = c.createGain(); g2.gain.value = 0.14;
    o1.frequency.setValueAtTime(48, a); o1.frequency.exponentialRampToValueAtTime(71, e);
    o2.frequency.setValueAtTime(96, a); o2.frequency.exponentialRampToValueAtTime(142, e);
    o1.connect(g); o2.connect(g2); g2.connect(g);
    g.gain.setValueAtTime(0, a);
    g.gain.linearRampToValueAtTime(0.10, a + (p - a)*0.5);
    g.gain.linearRampToValueAtTime(0.32, p);
    g.gain.setValueAtTime(0.32, e);
    g.gain.setTargetAtTime(0, e, 0.9);          // sürekli uğultu yok: çemberden sonra yumuşakça söner
    o1.start(a); o2.start(a); o1.stop(e + 6); o2.stop(e + 6);
    this.hum = {g, o1, o2};
  }

  ching(at){
    if (!this.ok()) return;
    const c = this.ctx;
    const t = Math.max(c.currentTime + 0.005, (at ?? this.now()) + this.lead());
    for (const [f, amp, tau] of [[523.25, 0.22, 0.16], [784, 0.065, 0.11], [1046.5, 0.018, 0.075]]){
      const o = c.createOscillator(); o.type = 'sine'; o.frequency.value = f;
      const g = c.createGain();
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(amp, t + 0.012);
      g.gain.setTargetAtTime(0, t + 0.012, tau);
      o.connect(g); g.connect(this.master);
      o.start(t); o.stop(t + 0.65);
    }
  }

  // Kapanış: derin enerji yavaşça iner ve söner
  fadeOut(dur = 2.4){
    if (!this.ok()) return;
    const c = this.ctx, t = c.currentTime;
    const g = c.createGain(); g.gain.value = 0; g.connect(this.master);
    const o = c.createOscillator(); o.type = 'sine';
    o.frequency.setValueAtTime(66, t); o.frequency.exponentialRampToValueAtTime(40, t + dur);
    o.connect(g);
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(0.22, t + 0.25);
    g.gain.setTargetAtTime(0, t + 0.4, dur/3.2);
    o.start(t); o.stop(t + dur + 1.5);
  }
}
