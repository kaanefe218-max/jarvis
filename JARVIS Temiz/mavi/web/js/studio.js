// CREATIVE STUDIO — mevcut üretim sistemlerini tek stüdyo arayüzünde birleştirir.
// Sol: sahne listesi · Orta: GERÇEK video önizlemesi · Sağ: üretim aşamaları + çalışan ajanlar · Alt: video/ses/altyazı zaman çizelgesi.
// Çekirdek küçültülmüş olarak üstte canlı kalır ve TEK görev ilerleme göstergesidir (ayrı çubuk/yüzde yok).
// Gerçek video üretilmeden temsili önizleme tamamlanmış video gibi gösterilmez; veri yoksa boş durum yazılır.
import { api, cmd, TOKEN } from './api.js';
import { esc } from './hud.js';
const $ = (s, r = document) => r.querySelector(s);

export const STAGES = ['Araştırma', 'Konu seçimi', 'Senaryo', 'Seslendirme', 'Görsel ve animasyon üretimi', 'Montaj', 'Altyazı', 'Kalite kontrolü', 'Yayın paketi'];
const MARK = { bekliyor: ['○', ''], calisiyor: ['◔', 'run'], bitti: ['✓', 'done'], hata: ['✗', 'err'], atlandi: ['–', ''] };
const TXT = { bekliyor: 'bekliyor', calisiyor: 'çalışıyor', bitti: 'tamam', hata: 'hata', atlandi: 'atlandı' };
export const TYPES = [
  { id: 'uzun_video', ad: '8 dk YouTube videosu', destek: false, not: 'Uzun video üretim hattı henüz yok; Animasyon/Film seçeneği uzun biçimli dizi bölümü üretir.' },
  { id: 'shorts', ad: 'YouTube Shorts', destek: true }, { id: 'reels', ad: 'Instagram Reels', destek: true }, { id: 'tiktok', ad: 'TikTok', destek: true },
  { id: 'animasyon', ad: 'Animasyon', destek: true }, { id: 'film', ad: 'Film / dizi bölümü', destek: true },
];
const LANGS = ['İngilizce', 'Türkçe', 'İspanyolca', 'Almanca', 'Fransızca'];
const FORMATS = { shorts: ['Dikey 9:16'], reels: ['Dikey 9:16'], tiktok: ['Dikey 9:16'], animasyon: ['Dikey 9:16', 'Yatay 16:9'], film: ['Yatay 16:9', 'Dikey 9:16'], uzun_video: ['Yatay 16:9'] };
const RES = ['1080p', '720p'];

class Studio {
  constructor(app) { this.app = app; this.el = $('#studio'); this.info = null; this.sel = 0; this.timer = null; this.form = { tip: 'shorts', dil: 'İngilizce', bicim: 'Dikey 9:16', coz: '1080p', konu: '' }; }
  async enter() {
    this.el.hidden = false; this.render(); await this.refresh();
    requestAnimationFrame(() => this.el.classList.add('show'));
    this.timer = setInterval(() => this.refresh(), 2500);
  }
  async leave() { clearInterval(this.timer); this.el.classList.remove('show'); await new Promise((r) => setTimeout(r, 450)); this.el.hidden = true; }
  async refresh() { try { this.info = await api('/api/studio'); } catch { this.info = { is: null }; } this.paint(); }

  render() {
    this.el.innerHTML = `<div class="page">
      <div class="bar"><h1>Video Stüdyosu</h1><span class="grow"></span><button class="chip" id="st-back">Ana ekran</button></div>
      <div class="selrow" id="st-form"></div>
      <div class="studio-grid" style="margin-top:14px">
        <div class="col"><h2 style="margin-top:0">Sahneler</h2><div id="st-scenes"></div></div>
        <div class="col"><div class="preview" id="st-prev"></div><div id="st-pkg"></div></div>
        <div class="col"><h2 style="margin-top:0">Üretim aşamaları</h2><div id="st-stages"></div><h2>Çalışan ajanlar</h2><div id="st-agents"></div><h2>Kanallar</h2><div id="st-chan"></div></div>
      </div>
      <div class="timeline" id="st-tl"></div></div>`;
    $('#st-back').onclick = () => this.app.go('home');
    this.renderForm();
  }
  renderForm() {
    const f = this.form, box = $('#st-form'); const T = TYPES.find((t) => t.id === f.tip);
    const sel = (id, opts, val, dis) => `<select id="${id}">${opts.map((o) => { const v = o.id || o, n = o.ad || o; return `<option value="${esc(v)}"${v === val ? ' selected' : ''}${o.destek === false ? ' disabled' : ''}>${esc(n)}${o.destek === false ? ' (yakında)' : ''}</option>`; }).join('')}</select>`;
    box.innerHTML = sel('f-tip', TYPES, f.tip) + sel('f-dil', LANGS, f.dil) + sel('f-bicim', FORMATS[f.tip] || ['Dikey 9:16'], f.bicim) + sel('f-coz', RES, f.coz)
      + `<input id="f-konu" type="text" placeholder="Konu (boş bırakırsan JARVIS seçer)" value="${esc(f.konu)}" style="background:rgba(0,140,255,.06);border:1px solid var(--line);border-radius:7px;padding:7px 10px;color:var(--ice);outline:0;min-width:260px;font-size:12px">`
      + `<button class="btn" id="f-go">Üret</button><span class="empty" id="f-msg" style="padding:0"></span>`;
    for (const id of ['tip', 'dil', 'bicim', 'coz']) $('#f-' + id).onchange = (e) => { f[id] = e.target.value; if (id === 'tip') { f.bicim = (FORMATS[f.tip] || ['Dikey 9:16'])[0]; this.renderForm(); } };
    $('#f-konu').oninput = (e) => (f.konu = e.target.value);
    $('#f-go').onclick = async () => { const r = await cmd('uret', f); const m = $('#f-msg'); m.textContent = r.mesaj || ''; m.className = 'empty ' + (r.ok ? 'msg-ok' : 'msg-bad'); setTimeout(() => this.refresh(), 800); };
    if (T && T.not) { const m = $('#f-msg'); m.textContent = T.not; }
  }

  paint() {
    const I = this.info || {}, job = I.is;
    // --- sahneler
    const scenes = I.sahneler || [];
    $('#st-scenes').innerHTML = scenes.length ? scenes.map((s, i) => `<div class="scene${i === this.sel ? ' on' : ''}" data-i="${i}">${esc(s.no ?? i + 1)}. ${esc(s.baslik || 'Sahne')}<i>${esc(s.metin || '')}${s.sure ? ' · ' + esc(s.sure) + ' sn' : ''}</i></div>`).join('')
      : '<div class="empty">Henüz sahne yok. Üretim başladığında senaryo sahneleri burada listelenir.</div>';
    $('#st-scenes').querySelectorAll('.scene').forEach((e) => (e.onclick = () => { this.sel = +e.dataset.i; this.paint(); }));
    // --- önizleme: yalnız gerçek dosya
    const prev = $('#st-prev');
    const want = I.medya ? `/api/media/${I.medya}?t=${encodeURIComponent(TOKEN)}` : '';
    if (want && prev.dataset.src !== want) { prev.dataset.src = want; prev.innerHTML = `<video controls preload="metadata" src="${want}"></video>`; }
    else if (!want && prev.dataset.src !== '') { prev.dataset.src = ''; prev.innerHTML = `<div class="empty" style="text-align:center;padding:30px">${job ? 'Video üretiliyor — bitince gerçek önizleme burada oynatılır.' : 'Önizlenecek gerçek video yok.<br>Üst satırdan bir üretim başlat ya da JARVIS\'e söyle.'}</div>`; }
    // --- aşamalar
    const given = Object.fromEntries((I.asamalar || []).map((x) => [x.ad, x]));
    const stg = STAGES.map((ad) => given[ad] || { ad, durum: 'bekliyor' });                 // 9 aşama her zaman görünür
    $('#st-stages').innerHTML = stg.map((s) => { const [m, c] = MARK[s.durum] || MARK.bekliyor; return `<div class="stage-row ${c}"><span class="ck">${m}</span><span>${esc(s.ad)}${s.detay ? `<br><small style="color:var(--dim)">${esc(s.detay)}</small>` : ''}</span><em>${TXT[s.durum] || ''}</em></div>`; }).join('');
    const ag = I.ajanlar || [];
    $('#st-agents').innerHTML = ag.length ? ag.map((a) => `<div class="stage-row run"><span class="ck">●</span><span>${esc(a.ad)}<br><small style="color:var(--dim)">${esc(a.is || '')}</small></span></div>`).join('') : '<div class="empty">Şu an çalışan stüdyo ajanı yok.</div>';
    const ch = I.kanallar || [];
    $('#st-chan').innerHTML = ch.length ? ch.map((c) => `<div class="stage-row${c.aktif ? ' done' : ''}"><span class="ck">${c.aktif ? '✓' : '○'}</span><span>${esc(c.ad)}</span><em>${c.aktif ? 'aktif kanal' : ''}</em></div>`).join('') : '<div class="empty">Bağlı YouTube kanalı yok (Ayarlar › API anahtarları / JARVIS\'e "kanalımı bağla" de).</div>';
    // --- yayın paketi + önizleme
    const p = I.paket;
    $('#st-pkg').innerHTML = p ? `<h2>Yayın paketi</h2><div class="field"><label>Başlık<small>${esc(p.baslik || 'veri yok')}</small></label></div><div class="field"><label>Açıklama<small>${esc((p.aciklama || 'veri yok').slice(0, 220))}</small></label></div><div class="field"><label>Etiketler<small>${esc((p.etiketler || []).join(' ') || 'veri yok')}</small></label></div>`
      + `<div class="acts" style="display:flex;gap:8px;margin-top:10px"><button class="btn" id="pk-ask">JARVIS'e yayın sor</button><span class="empty" style="padding:0;align-self:center">Yayın yalnız senin onayınla yapılır.</span></div>` : '';
    const ask = $('#pk-ask'); if (ask) ask.onclick = async () => { const r = await cmd('yayin_sor'); this.app.hud.flash(r.mesaj || 'iletildi'); };
    // --- zaman çizelgesi
    const Z = I.zaman, tl = $('#st-tl');
    if (!Z || !Z.sure_sn) { tl.innerHTML = '<div class="empty">Zaman çizelgesi: üretilmiş video yok.</div>'; return; }
    const lane = (name, arr, cls) => `<div class="track"><b>${name}</b><div class="lane">${(arr || []).map((c) => `<div class="clip ${cls}" style="left:${(c.bas / Z.sure_sn * 100).toFixed(2)}%;width:${Math.max(0.6, (c.son - c.bas) / Z.sure_sn * 100).toFixed(2)}%" title="${esc(c.ad || '')}">${esc(c.ad || '')}</div>`).join('')}</div></div>`;
    tl.innerHTML = lane('Video', Z.video, '') + lane('Ses', Z.ses, 'aud') + lane('Altyazı', Z.altyazi, 'sub');
  }
}
export default (app) => new Studio(app);
