// AYARLAR — ses, model, araya girme, sesle uyanma, animasyon kalitesi, arayüz sesleri, odak modu, gizlilik/izinler,
// API anahtarları (MASKELİ), modül yönetimi, yedekleme/bakım, tam ekran. Hepsi mevcut ayar dosyasına (beyaz listeli) yazılır.
import { api, cmd } from './api.js';
import { audio } from './audio.js';
import { esc } from './hud.js';
const $ = (s, r = document) => r.querySelector(s);
const GROUPS = [
  ['Ses ve konuşma', ['voice', 'model', 'local_barge', 'mavi_wake']],
  ['Görünüm', ['mavi_kalite', 'mavi_odak', 'mavi_tam_ekran', 'mavi_mini_ustte', 'mavi_mini_konum']],
  ['Arayüz sesleri', ['ui_sound', 'ui_sound_volume']],
  ['Gizlilik ve erişim izinleri', ['screen_access', 'pc_control']],
];
const HINT = { local_barge: 'Açıkken konuşurken sözünü kesebilirsin. Hoparlörle JARVIS kendini kesebilir; kulaklıkla kullan.', mavi_wake: 'Mikrofon izni kapalıysa çalışmaz. Uyku modunda düşük kaynakla dinler.',
  mavi_mini_konum: 'Küçültüldüğünde masaüstünde kalan çekirdeğin köşesi.', model: 'Boş = en iyi ücretsiz modeli otomatik seç. Değişiklik yeniden bağlanınca geçerli.', voice: 'Yeni ses bir sonraki oturumda geçerli.' };
const KALITE_TR = { auto: 'Otomatik', yuksek: 'Yüksek (40.000 parçacık)', orta: 'Orta (20.000)', dusuk: 'Düşük (8.000)' };
const POS_TR = { sag_alt: 'Sağ alt', sol_alt: 'Sol alt', sag_ust: 'Sağ üst', sol_ust: 'Sol üst' };
const THEME_TR = { mavi: 'Electric Blue OS', sade: 'Sade (önceki)', atlas: 'Atlas (önceki)', klasik: 'Klasik (önceki)' };

class Settings {
  constructor(app) { this.app = app; this.el = $('#settings'); this.tab = 'genel'; }
  async enter() { this.el.hidden = false; await this.load(); this.render(); requestAnimationFrame(() => this.el.classList.add('show')); }
  async leave() { this.el.classList.remove('show'); await new Promise((r) => setTimeout(r, 450)); this.el.hidden = true; }
  async load() {
    const [s, k, m] = await Promise.all([api('/api/settings'), api('/api/keys'), api('/api/modules')]).catch(() => [{}, {}, {}]);
    this.rows = Object.fromEntries((s.ayarlar || []).map((r) => [r.anahtar, r])); this.keys = k.anahtarlar || []; this.mods = m.moduller || [];
  }
  field(k) {
    const r = this.rows[k]; if (!r) return '';
    let ctl = '';
    if (r.tur === 'bool') ctl = `<button class="sw${r.deger ? ' on' : ''}" data-k="${k}" role="switch" aria-checked="${!!r.deger}"></button>`;
    else if (r.tur === 'secim') ctl = `<select data-k="${k}">${r.secenekler.map((o) => `<option value="${esc(o)}"${o === r.deger ? ' selected' : ''}>${esc({ mavi_kalite: KALITE_TR, mavi_mini_konum: POS_TR, ui_theme: THEME_TR }[k]?.[o] || o)}</option>`).join('')}</select>`;
    else if (r.tur === 'int') ctl = `<input type="range" data-k="${k}" min="${r.aralik[0]}" max="${r.aralik[1]}" value="${r.deger}" style="accent-color:var(--blue);width:190px"><span style="width:34px;text-align:right;color:var(--dim)" id="v-${k}">${r.deger}</span>`;
    else ctl = `<input type="text" data-k="${k}" value="${esc(r.deger)}" placeholder="otomatik">`;
    return `<div class="field"><label>${esc(r.aciklama)}${HINT[k] ? `<small>${esc(HINT[k])}</small>` : ''}</label>${ctl}</div>`;
  }
  render() {
    const tabs = [['genel', 'Genel'], ['api', 'API anahtarları'], ['moduller', 'Modüller'], ['bakim', 'Yedekleme ve bakım']];
    let body = '';
    if (this.tab === 'genel') {
      body = GROUPS.map(([t, ks]) => `<h2>${t}</h2>${ks.map((k) => this.field(k)).join('')}`).join('')
        + `<h2>Önceki arayüz</h2>${this.field('ui_theme')}<div class="empty" style="font-size:12px">Electric Blue OS açılamazsa JARVIS kendiliğinden önceki arayüze döner. Tema yeniden açılışta geçerli.</div>`
        + `<div class="field"><label>Çing sesini dene</label><button class="btn" id="s-chime">Çal</button></div>`;
    } else if (this.tab === 'api') {
      body = `<h2>API anahtarları</h2><div class="empty" style="font-size:12px">Anahtarlar şifreli saklanır ve burada hiçbir zaman açık gösterilmez (yalnız son 4 karakter). Kayda ve ekran görüntüsüne yazılmaz.</div>`
        + this.keys.map((k) => `<div class="field"><label>${esc(k.ad)}${k.zorunlu ? ' · zorunlu' : ''}<small>${k.kayitli ? esc(k.maske) + ' · ' + esc(k.kaynak) + (k.durum ? ' · ' + esc({ gecerli: 'doğrulandı', gecersiz: 'GEÇERSİZ', dogrulanamadi: 'doğrulanamadı' }[k.durum] || k.durum) : '') : 'kayıtlı değil'}</small></label>`
          + `<input type="password" data-key="${esc(k.id)}" placeholder="${k.id === 'gemini' ? 'Değiştir düğmesiyle' : 'yeni anahtar'}" autocomplete="off" ${k.id === 'gemini' ? 'disabled' : ''}>`
          + `<button class="btn" data-ksave="${esc(k.id)}">${k.id === 'gemini' ? 'Değiştir' : 'Kaydet'}</button>${k.kayitli && k.id !== 'gemini' ? `<button class="btn warn" data-kdel="${esc(k.id)}">Sil</button>` : ''}</div>`).join('');
    } else if (this.tab === 'moduller') {
      body = `<h2>Modül yönetimi</h2><div class="empty" style="font-size:12px">Kapatılan modül yeniden açılışta yüklenmez; diğer modüller etkilenmez.</div>`
        + this.mods.map((m) => `<div class="field"><label>${esc(m.ad)}<small>${m.yuklu === false ? 'yüklenemedi / kapalı' : m.yuklu ? 'yüklü' : 'durum bilinmiyor'}</small></label><button class="sw${m.acik ? ' on' : ''}" data-mod="${esc(m.id)}" role="switch"></button></div>`).join('');
    } else {
      body = `<h2>Yedekleme ve sistem bakımı</h2><div class="field"><label>Şimdi yedek al<small>Ayarlar, hafıza ve notlar yedeklenir. API anahtarı yedeklenmez.</small></label><button class="btn" id="s-backup">Yedek al</button></div>`
        + `<div class="field"><label>Yedek klasörünü aç</label><button class="btn" id="s-bdir">Aç</button></div><div class="empty" id="s-msg"></div>`;
    }
    this.el.innerHTML = `<div class="page"><div class="bar"><h1>Ayarlar</h1><span class="grow"></span><button class="chip" id="s-back">Ana ekran</button></div>`
      + `<div class="tabs">${tabs.map(([id, n]) => `<button class="tab${this.tab === id ? ' on' : ''}" data-tab="${id}">${n}</button>`).join('')}</div><div style="max-width:760px;width:100%;margin:0 auto;padding-bottom:40px">${body}</div></div>`;
    this.bind();
  }
  note(t, ok = true) { const m = $('#s-msg') || this.app.hud; if (m.nodeType) { m.textContent = t; m.className = 'empty ' + (ok ? 'msg-ok' : 'msg-bad'); } else m.flash(t, !ok); }
  async save(k, v) {
    const r = await cmd('ayar_yaz', { anahtar: k, deger: v });
    if (!r.ok) { this.app.hud.flash(r.mesaj || 'kaydedilemedi', true); return; }
    this.rows[k].deger = r.deger;
    if (k === 'mavi_kalite') this.app.core.setQuality(v === 'auto' ? 'auto' : v);
    if (k === 'ui_sound') audio.setEnabled(!!v);
    if (k === 'ui_sound_volume') audio.setVolume(v / 100);
    if (k === 'mavi_odak') document.body.classList.toggle('focus', !!v);
    if (k === 'mavi_tam_ekran') { /* pencere denetimi Python'da */ }
  }
  bind() {
    this.el.querySelectorAll('[data-tab]').forEach((b) => (b.onclick = () => { this.tab = b.dataset.tab; this.render(); }));
    $('#s-back').onclick = () => this.app.go('home');
    this.el.querySelectorAll('.sw[data-k]').forEach((b) => (b.onclick = () => { const on = !b.classList.contains('on'); b.classList.toggle('on', on); this.save(b.dataset.k, on); }));
    this.el.querySelectorAll('select[data-k]').forEach((s) => (s.onchange = () => this.save(s.dataset.k, s.value)));
    this.el.querySelectorAll('input[type=text][data-k]').forEach((s) => (s.onchange = () => this.save(s.dataset.k, s.value)));
    this.el.querySelectorAll('input[type=range][data-k]').forEach((s) => { s.oninput = () => { $('#v-' + s.dataset.k).textContent = s.value; if (s.dataset.k === 'ui_sound_volume') audio.setVolume(s.value / 100); }; s.onchange = () => this.save(s.dataset.k, +s.value); });
    const ch = $('#s-chime'); if (ch) ch.onclick = () => audio.chimeNow();
    this.el.querySelectorAll('[data-ksave]').forEach((b) => (b.onclick = async () => {
      const id = b.dataset.ksave, inp = this.el.querySelector(`[data-key="${id}"]`); const val = inp ? inp.value : '';
      if (id !== 'gemini' && !val.trim()) return this.app.hud.flash('Anahtar boş', true);
      const r = await cmd('anahtar_yaz', { id, deger: val }); if (inp) inp.value = '';
      this.app.hud.flash(r.ok ? (id === 'gemini' ? r.mesaj : 'Anahtar kaydedildi') : (r.mesaj || 'kaydedilemedi'), !r.ok);
      await this.load(); this.render();
    }));
    this.el.querySelectorAll('[data-kdel]').forEach((b) => (b.onclick = async () => { const r = await cmd('anahtar_sil', { id: b.dataset.kdel }); this.app.hud.flash(r.mesaj || 'silindi', !r.ok); await this.load(); this.render(); }));
    this.el.querySelectorAll('.sw[data-mod]').forEach((b) => (b.onclick = async () => { const on = !b.classList.contains('on'); b.classList.toggle('on', on); const r = await cmd('modul', { id: b.dataset.mod, acik: on }); this.app.hud.flash(r.mesaj || '', !r.ok); }));
    const bk = $('#s-backup'); if (bk) bk.onclick = async () => { const r = await cmd('yedek'); this.note(r.mesaj, r.ok); };
    const bd = $('#s-bdir'); if (bd) bd.onclick = async () => { const r = await cmd('yedek_klasoru'); this.note(r.ok ? 'Klasör açıldı' : 'Klasör açılamadı', r.ok); };
  }
}
export default (app) => new Settings(app);
