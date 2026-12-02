// Çekirdeğin TEK ince elektrik mavisi çemberi + PURE RING PROGRESS.
// Görev ilerlemesi yalnız bu çemberin üzerinde, yarı saydam buz mavisi ışık olarak saat 12'den saat yönünde dolar.
// Yüzde yazısı, ayrı çubuk, ikinci halka YOK. Miktar bilinmiyorsa sahte yüzde yerine yumuşak hareketli ışık gösterilir.
// Görev bitince: çember tamamlanır → kısa süre yeşil → kristal çing → tekrar elektrik mavisi.
const $ = (s) => document.querySelector(s);

export class Ring {
  constructor() {
    this.svg = $('#ring'); this.base = $('#ring-base'); this.prog = $('#ring-prog'); this.spin = $('#ring-spin'); this.hit = $('#ring-hit');
    this.cx = 0; this.cy = 0; this.r = 100; this.C = 628;
    this.drawn = 0;            // çemberin kendisinin çizilmişlik oranı (açılış/kapanış)
    this.target = 0; this.disp = 0; this.indet = false; this.indetOp = 0; this.t = 0;
    this.completing = false; this.onComplete = null; this.onClick = null; this.lastSeq = 0; this.active = 0;
    this.hit.addEventListener('click', () => this.onClick && this.onClick());
    this.visible = true; this.okUntil = 0; this.progOp = 0.55;
    this.log = [];
  }
  layout(cx, cy, r) {
    this.cx = cx; this.cy = cy; this.r = r; this.C = 2 * Math.PI * r;
    for (const el of [this.base, this.prog, this.spin, this.hit]) {
      el.setAttribute('cx', cx); el.setAttribute('cy', cy); el.setAttribute('r', r);
      el.setAttribute('transform', `rotate(-90 ${cx} ${cy})`);           // başlangıç: saat 12 yönü, çizim: saat yönü
    }
    this._paint();
  }
  /** Çemberin çizilmişlik oranı 0-1 (Fluid Genesis'te tek hareketle 0→1; kapanışta ters yönde 1→0). */
  setDrawn(f) { this.drawn = Math.max(0, Math.min(1, f)); this._paint(); }
  setVisible(on) { this.svg.style.display = on ? '' : 'none'; this.visible = on; }
  _paint() {
    const C = this.C;
    this.base.style.strokeDasharray = `${this.drawn * C} ${C * 2}`;
    this.base.style.opacity = this.drawn > 0 ? '' : '0';
    const v = this.disp * this.drawn * C;
    this.prog.style.strokeDasharray = `${v} ${C * 2}`;
    this.prog.style.opacity = (v > 0.5 ? this.progOp : 0);
    const seg = C * 0.17;
    const off = -((this.t * 0.22) % 1) * C;                               // saat yönünde akan yumuşak ışık
    this.spin.style.strokeDasharray = `${seg} ${C - seg}`;
    this.spin.style.strokeDashoffset = `${off}`;
    this.spin.style.opacity = String(0.55 * this.indetOp * (this.drawn > 0.99 ? 1 : 0));
  }
  /** Sunucudan gelen halka özeti (mavi/halka.py): {mod, doluluk, belirsiz, aktif, tamam_seq, tamam_ok} */
  apply(h) {
    if (!h) return;
    this.active = h.aktif || 0;
    this.svg.classList.toggle('clickable', this.active > 0);
    this.hit.style.pointerEvents = '';
    if (h.aktif > 0) {
      this.target = h.doluluk || 0;
      this.indet = !!h.belirsiz;
      this.completing = false;
    } else if (h.tamam_seq !== this.lastSeq) {
      this.target = h.tamam_ok ? 1 : this.disp;                          // hatayla biten toplu iş: yalan "tamam" yok
      this.indet = false;
      if (h.tamam_ok && this.lastSeq !== null) this.completing = true;
      else { this.target = 0; }
    } else if (!this.completing) { this.target = 0; this.indet = false; }
    this.lastSeq = h.tamam_seq;
  }
  tick(dt) {
    this.t += dt;
    this.disp += (this.target - this.disp) * (1 - Math.exp(-dt / (this.completing ? 0.12 : 0.35)));
    this.indetOp += ((this.indet ? 1 : 0) - this.indetOp) * (1 - Math.exp(-dt / 0.4));
    if (this.completing && this.disp > 0.985) {
      this.completing = false; this.disp = 1; this.target = 1;
      this.svg.classList.add('ok'); this.okUntil = this.t + 1.5;
      this.log.push({ type: 'complete', perf: performance.now() });
      if (this.onComplete) this.onComplete();                            // kristal çing: çember tam dolduğu karede
    }
    if (this.okUntil && this.t > this.okUntil) {
      this.okUntil = 0; this.svg.classList.remove('ok'); if (!this.active) this.target = 0;
    }
    if (!this.active && !this.completing && !this.okUntil && this.disp < 0.002) this.disp = 0;
    this._paint();
  }
}
