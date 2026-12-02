// Ana ekran öğeleri: gerçek sistem göstergeleri, gerçek hava/saat, geçici konuşma satırları, mesaj kutusu, ikonlar, holografik paneller.
import { cmd } from './api.js';
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
export { esc };

const WX = {
  clear: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5.3 5.3l1.7 1.7M17 17l1.7 1.7M18.7 5.3 17 7M7 17l-1.7 1.7"/>',
  partly: '<circle cx="9" cy="9" r="3.2"/><path d="M9 2.8v1.5M2.8 9h1.5M4.6 4.6l1 1M13.4 4.6l-1 1"/><path d="M8 19h9.5a3.6 3.6 0 0 0 .4-7.2 5 5 0 0 0-9.5 1.2A3 3 0 0 0 8 19Z"/>',
  cloud: '<path d="M6.5 19h11a4 4 0 0 0 .5-7.97 5.6 5.6 0 0 0-10.7 1.4A3.5 3.5 0 0 0 6.5 19Z"/>',
  fog: '<path d="M6.5 14h11a4 4 0 0 0 .5-7.97 5.6 5.6 0 0 0-10.7 1.4A3.5 3.5 0 0 0 6.5 14Z"/><path d="M5 17.5h14M7 20.5h10"/>',
  rain: '<path d="M6.5 14h11a4 4 0 0 0 .5-7.97 5.6 5.6 0 0 0-10.7 1.4A3.5 3.5 0 0 0 6.5 14Z"/><path d="M8 17l-1 3M12 17l-1 3M16 17l-1 3"/>',
  snow: '<path d="M6.5 14h11a4 4 0 0 0 .5-7.97 5.6 5.6 0 0 0-10.7 1.4A3.5 3.5 0 0 0 6.5 14Z"/><path d="M8 18v.01M12 19.5v.01M16 18v.01M10 21v.01M14 21v.01"/>',
  storm: '<path d="M6.5 13h11a4 4 0 0 0 .5-7.97 5.6 5.6 0 0 0-10.7 1.4A3.5 3.5 0 0 0 6.5 13Z"/><path d="m12.5 13-2.5 4h3l-2 4"/>',
};

export class Hud {
  constructor(app) {
    this.app = app; this.lines = new Map(); this.panels = new Map(); this.tipEl = $('#tip');
    this._bind(); this._clock(); setInterval(() => this._clock(), 1000 * 5);
  }
  reveal(name) { const el = { left: '#left', right: '#right', top: '#top', composer: '#composer', dock: '#dock', status: '#status' }[name]; if (el) $(el).classList.add('on'); }
  revealAll() { ['left', 'right', 'top', 'composer', 'dock', 'status'].forEach((n) => this.reveal(n)); }

  _bind() {
    // araç ipuçları: yalnız fare üzerine gelince
    document.addEventListener('mouseover', (e) => {
      const t = e.target.closest('[data-tip]'); if (!t) return;
      this.tipEl.textContent = t.dataset.tip; this.tipEl.hidden = false;
      const r = t.getBoundingClientRect();
      this.tipEl.style.left = Math.max(8, Math.min(innerWidth - this.tipEl.offsetWidth - 8, r.left + r.width / 2 - this.tipEl.offsetWidth / 2)) + 'px';
      this.tipEl.style.top = (r.top < 80 ? r.bottom + 8 : r.top - 34) + 'px';
    });
    document.addEventListener('mouseout', (e) => { if (e.target.closest('[data-tip]')) this.tipEl.hidden = true; });
    $('#composer').addEventListener('submit', async (e) => {
      e.preventDefault();
      const i = $('#msg'), v = i.value.trim(); if (!v) return;
      i.value = '';
      const r = await cmd('mesaj', { text: v });
      if (!r.ok) this.flash(r.mesaj || 'gönderilemedi', true);
    });
    $('#bCam').addEventListener('click', () => cmd('kamera', { on: !this.app.s.kamera }));
    $('#bMic').addEventListener('click', () => cmd('mik', { on: !!this.app.s.mik_sessiz }));
    $('#bPow').addEventListener('click', (e) => { e.stopPropagation(); this.powerMenu(); });
    $('#settingsBtn').addEventListener('click', (e) => { e.stopPropagation(); const m = $('#menu'); m.hidden = !m.hidden; });
    $('#menu').addEventListener('click', (e) => { const b = e.target.closest('button[data-go]'); if (!b) return; $('#menu').hidden = true; this.app.go(b.dataset.go); });
    document.addEventListener('click', (e) => { if (!e.target.closest('#settingsWrap')) $('#menu').hidden = true; });
  }

  powerMenu() {
    this.panel({ id: 'guc', baslik: 'Güç', tur: 'guc', govde: '' }, true);
  }

  _clock() {
    const d = new Date();
    $('#clock').textContent = d.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
    $('#date').textContent = d.toLocaleDateString('tr-TR', { weekday: 'long', day: 'numeric', month: 'long' });
  }

  /** Gerçek sistem ölçümleri (görev ilerlemesi DEĞİLDİR). Okunamayan değer çizilmez. */
  system(sys) {
    for (const k of ['cpu', 'ram', 'disk', 'pil']) {
      const g = $(`.gauge[data-k=${k}]`), v = sys?.[k];
      const fg = $('.g-fg', g), b = $('b', g);
      if (v == null) { g.classList.add('na'); b.textContent = '--'; fg.style.strokeDashoffset = 100.5; continue; }
      g.classList.remove('na');
      b.textContent = Math.round(v);
      fg.style.strokeDashoffset = (100.5 * (1 - Math.max(0, Math.min(100, v)) / 100)).toFixed(1);
      g.classList.toggle('hot', k === 'pil' ? v < 15 && !sys.sarj : v >= 90);
    }
  }
  weather(w, city) {
    const el = $('#wx');
    if (!w) { el.hidden = true; $('#city').textContent = city || ''; return; }
    el.hidden = false;
    $('#wx-ico').innerHTML = `<svg viewBox="0 0 24 24">${WX[w.tur] || WX.cloud}</svg>`;
    $('#wx-t').textContent = `${w.derece}°`;
    $('#city').textContent = w.sehir || city || '';
  }
  status(text, warn = false) {
    const s = $('#status'); s.textContent = text || ''; s.classList.toggle('warn', !!warn);
    s.style.opacity = text ? '' : '0';
  }
  flash(text, bad = false) { this.addLine({ kim: 'sys', metin: text, t: Date.now() / 1000 }, bad); }

  /** Konuşma metinleri geçicidir: birkaç sn sonra yumuşakça kaybolur. */
  setLines(arr) {
    const box = $('#lines');
    for (const l of arr) {
      const key = l.kim + ':' + Math.floor(l.t * 1000 / 5000) + ':' + (l.kim === 'sys' ? l.metin : '');
      let el = this.lines.get(key);
      if (!el) { el = document.createElement('div'); el.className = 'line ' + l.kim; box.appendChild(el); this.lines.set(key, el); }
      el.textContent = l.metin;
      clearTimeout(el._t); clearTimeout(el._t2);
      const ttl = l.kim === 'jarvis' ? 7000 : 5200;
      el._t = setTimeout(() => el.classList.add('fade'), ttl);
      el._t2 = setTimeout(() => { el.remove(); this.lines.delete(key); }, ttl + 1500);
    }
    while (box.children.length > 4) { const f = box.firstChild; for (const [k, v] of this.lines) if (v === f) this.lines.delete(k); f.remove(); }
  }
  addLine(l) { this.setLines([l]); }

  mic(muted) { $('#bMic').classList.toggle('off', !!muted); $('#bMic').dataset.tip = muted ? 'Mikrofon kapalı — aç' : 'Mikrofon açık'; }
  cam(on) { $('#bCam').classList.toggle('on-cam', !!on); $('#bCam').classList.toggle('off', !on); $('#bCam').dataset.tip = on ? 'Kamera açık' : 'Kamera kapalı'; }

  // ---------------------------------------------------------------- geçici holografik paneller
  panel(p, local = false) {
    let el = this.panels.get(p.id);
    if (!el) {
      el = document.createElement('div'); el.className = 'hp'; this.panels.set(p.id, el); $('#panels').appendChild(el);
      el.innerHTML = `<header><b></b><span><button data-a="min" aria-label="Küçült">–</button><button data-a="x" aria-label="Kapat">×</button></span></header><div class="body"></div>`;
      el.addEventListener('click', (e) => {
        const a = e.target.closest('[data-a]')?.dataset.a;
        if (a === 'min') el.classList.toggle('min');
        if (a === 'x') this.closePanel(p.id, true);
      });
    }
    $('header b', el).textContent = p.baslik;
    $('.body', el).innerHTML = this._body(p);
    clearTimeout(el._auto);
    if (p.kapat) el._auto = setTimeout(() => this.closePanel(p.id, true), p.kapat * 1000);
    this._wireActions(el, p);
  }
  _body(p) {
    const g = p.govde;
    if (p.tur === 'guc') return `<div class="acts" style="margin:0"><button class="btn" data-do="uyku">Uyku modu</button><button class="btn" data-do="mini">Küçült</button><button class="btn warn" data-do="kapat">Kapat</button></div>`;
    if (p.tur === 'gorevler') {
      if (!g.length) return '<div class="empty">Çalışan görev yok.</div>';
      const TR = { calisiyor: 'çalışıyor', duraklatildi: 'duraklatıldı', bitti: 'bitti', hata: 'hata', iptal: 'iptal' };
      return g.map((t) => { const act = t.state === 'calisiyor' || t.state === 'duraklatildi';
        return `<div class="row" style="flex-direction:column;align-items:stretch;gap:2px"><div style="display:flex;justify-content:space-between;gap:10px"><span>${esc(t.title)}</span><i>${TR[t.state] || esc(t.state)}</i></div>`
          + (t.note ? `<i style="font-size:11.5px">${esc(t.note)}</i>` : '')
          + (act ? `<div class="acts" style="margin:6px 0 2px">${t.state === 'duraklatildi' ? `<button class="btn" data-do="resume:${esc(t.id)}">Devam</button>` : `<button class="btn" data-do="pause:${esc(t.id)}">Duraklat</button>`}<button class="btn warn" data-do="cancel:${esc(t.id)}">İptal</button></div>` : '') + '</div>'; }).join('');
    }
    if (p.tur === 'onay') return `<div>${esc(g.metin || '')}</div><div class="acts"><button class="btn ok" data-do="onay">Onayla</button><button class="btn warn" data-do="red">Reddet</button></div>`;
    if (Array.isArray(g)) return g.map((r) => Array.isArray(r) ? `<div class="row"><i>${esc(r[0])}</i><b style="font-weight:300">${esc(r[1])}</b></div>` : `<div>${esc(r)}</div>`).join('');
    if (g && typeof g === 'object' && g.satir) return g.satir.map((r) => `<div class="row"><i>${esc(r[0])}</i><b style="font-weight:300">${esc(r[1])}</b></div>`).join('');
    return `<div>${esc(typeof g === 'string' ? g : JSON.stringify(g))}</div>`;
  }
  _wireActions(el, p) {
    el.querySelectorAll('[data-do]').forEach((b) => b.addEventListener('click', async () => {
      const d = b.dataset.do;
      if (d === 'uyku') { this.closePanel(p.id, true); cmd('uyku'); }
      else if (d === 'mini') { this.closePanel(p.id, true); cmd('mini', { on: true }); }
      else if (d === 'kapat') { this.closePanel(p.id, true); cmd('kapat'); }
      else if (/^(pause|resume|cancel):/.test(d)) { const [a, id] = d.split(':'); const r = await cmd(a, { task_id: id }); if (r.mesaj) this.flash(r.mesaj); }
      else if (d === 'onay' || d === 'red') { await cmd(d === 'onay' ? 'approve' : 'deny', { id: p.govde.id }); this.closePanel(p.id, true); }
    }));
  }
  closePanel(id, tell = false) {
    const el = this.panels.get(id); if (!el) return;
    el.classList.add('out'); this.panels.delete(id);
    setTimeout(() => el.remove(), 520);
    if (tell && id !== 'guc') cmd('panel_kapat', { id });
  }
}
