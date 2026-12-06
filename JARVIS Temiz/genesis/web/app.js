// JARVIS Electric Blue OS — Fluid Genesis ana ekranı.
// Gerçek durum SSE ile gelir (/api/events: 'durum' + 'olay'); komutlar /api/cmd. Animasyonlar yalnız bu olaylara bağlıdır.
import { Core } from './cekirdek.js';
import { Sound } from './ses.js';

const TOKEN = new URLSearchParams(location.search).get('t') || '';
const $ = s => document.querySelector(s);
const STATES = ['bekleme','dinleme','konusma','dusunme','derin','gorev','kamera','ekran','hata','onarim'];
const COUNTS = {yuksek: 40000, orta: 22000, dusuk: 9000};
const T = {first: 0.55, sphere: 4.18, ringA: 4.40, ringB: 6.55, uiA: 6.60, uiB: 8.20};
const GREEN = [0x30/255, 1, 0xA5/255], RED = [1, 0x40/255, 0x5F/255];

const api = body => fetch('/api/cmd', {method:'POST', headers:{'Content-Type':'application/json','X-Genesis-Token':TOKEN},
  body: JSON.stringify(body)}).then(r => r.json()).catch(() => ({}));

// ------------------------------------------------------------------ durum
const S = {
  state: null, faz: 'bekle',
  g0: null,             // açılış başlangıcı (ses saati)
  genDone: false, uiShown: false,
  w: Object.fromEntries(STATES.map(k => [k, k === 'bekleme' ? 1 : 0])),
  amp: 0, spin: 0, swirl: 0, swirl2: 0,
  dissolve: 0, dissolveTarget: 0, zoom: 0, zoomTarget: 0,
  tint: [0,0,0], tintW: 0, successUntil: 0, successT0: 0,
  ring: {shown: 0, value: null, indet: false, color: 0, erase: 0},
  sleeping: false, closing: false, closeT0: 0, wakeT0: null, view: null,
  lastSoz: '', sozAt: 0, quality: 'yuksek', frameTimes: [], degraded: false,
};

const snd = new Sound();
const glc = $('#gl'), rc = $('#ring'), ctx2 = rc.getContext('2d');
let core = null;
try { core = new Core(glc, COUNTS.yuksek); }
catch (e) { document.body.classList.add('nogl'); console.error(e); }
// WebGL bağlamı kaybolursa (GPU sürücüsü sıfırlaması, ekran/güç değişimi) çekirdek kaybolmasın: kaybı kaydet, geri gelince yeniden kur
const glog = m => { try { api({action:'gpu', metin: m}); } catch (_) {} };
glc.addEventListener('webglcontextlost', e => { e.preventDefault(); glog('baglam KAYBOLDU'); });
glc.addEventListener('webglcontextrestored', () => {
  try { core = new Core(glc, COUNTS[S.quality] || COUNTS.yuksek); glog('baglam geri geldi, cekirdek yeniden kuruldu'); loop.kick(); }
  catch (e) { document.body.classList.add('nogl'); glog('baglam yeniden kurulamadi: ' + e); }
});
setTimeout(() => {                                     // tanı kaydı: hangi grafik birimi (yazılım çizimi mi?)
  let info = 'webgl yok';
  if (core) { const gl = core.gl, ext = gl.getExtension('WEBGL_debug_renderer_info');
    info = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER); }
  api({action:'gpu', metin: `${info} | dpr ${devicePixelRatio} | ${innerWidth}x${innerHeight}`});
}, 1500);

// ------------------------------------------------------------------ yerleşim
let W = 0, H = 0, DPR = 1, CX = 0, CY = 0, R = 0, HX = 0, HY = 0, HR = 0;
const MINI = {x: 78, y: 70, r: 25};          // görünümlerde (Ayarlar/Stüdyo) çekirdek sol üstte mini
function layout(){
  DPR = Math.min(2.5, window.devicePixelRatio || 1);
  W = innerWidth; H = innerHeight;
  for (const c of [glc, rc]) { c.width = Math.round(W*DPR); c.height = Math.round(H*DPR); c.style.width = W+'px'; c.style.height = H+'px'; }
  HX = W/2; HY = H*0.47; HR = Math.min(W*0.19, H*0.255);
  if (!S.view) { CX = HX; CY = HY; R = HR; }
  document.documentElement.style.setProperty('--core-y', (HY + HR*1.24 + 34) + 'px');
  reportFrame();
}
function reportFrame(){
  const side = Math.max(0, (outerWidth - innerWidth)/2), top = Math.max(0, outerHeight - innerHeight - side);
  api({action:'cerceve', ust: Math.round(top*DPR), yan: Math.round(side*DPR)});
}
addEventListener('resize', layout);
layout();

// ------------------------------------------------------------------ olaylar (SSE)
function connect(){
  const es = new EventSource('/api/events?t=' + encodeURIComponent(TOKEN));
  es.addEventListener('durum', e => onState(JSON.parse(e.data)));
  es.addEventListener('olay', e => onEvent(JSON.parse(e.data)));
}
connect();

function onState(d){
  const first = !S.state;
  S.state = d;
  if (d.kalite && d.kalite !== S.quality && COUNTS[d.kalite] && core) { S.quality = d.kalite; core.setCount(COUNTS[d.kalite]); }
  snd.setVolume(d.ses_duzeyi ?? 0.4);
  if (S.g0 === null && (d.faz === 'genesis' || d.faz === 'hazir' || d.faz === 'uyku')) {
    if (d.faz === 'genesis') startGenesis();
    else skipGenesis();
  }
  document.body.classList.toggle('odak', !!d.odak);
  updateUI(d, first);
}

function onEvent(e){
  switch (e.tur){
    case 'basari': success(); break;
    case 'hata': flashError(); break;
    case 'hata_basladi': break;
    case 'bilgi': panel(e.metin, e.seviye || 'bilgi'); break;
    case 'tani': if (!e.hazir) taniPanel(e.sonuc); break;
    case 'uyku': sleep(true); $('#uykuyazi').textContent = (e.mikrofon && e.kelime) ? '“JARVIS” deyince uyanırım' : 'Uyandırmak için dokunun'; break;
    case 'uyan': sleep(false); break;
    case 'kapanis': shutdown(); break;
    case 'geri': S.zoomTarget = 0; setTimeout(() => document.body.classList.remove('dalis'), 80); break;
    case 'ayarlar': openView('ayarlar'); renderSettings(e); break;
    case 'ayar_sonuc': panel(e.metin, 'bilgi', {ms: 3500}); api({action:'ayar_al'}); break;
    case 'studyo': renderStudio(e); break;
    case 'gorunum': if (e.ad === 'studyo') openView('studyo'); break;
    case 'ana': if (S.view) closeView(); break;
  }
}

// ------------------------------------------------------------------ açılış (Fluid Genesis)
async function startGenesis(){
  await snd.resume();
  S.g0 = snd.now() + 0.05;
  snd.energy(S.g0 + T.first, S.g0 + T.sphere, S.g0 + T.ringB);
  snd.ching(S.g0 + T.ringB);
  document.body.classList.add('pre');
}
function skipGenesis(){
  S.g0 = snd.now() - 20; S.genDone = true;
  revealUI(true);
}
function genTime(){ return S.g0 === null ? -1 : snd.now() - S.g0; }

function revealUI(now){
  if (S.uiShown) return;
  S.uiShown = true;
  document.body.classList.remove('pre');
  document.body.classList.add(now ? 'ui-now' : 'ui-in');
}

// ------------------------------------------------------------------ halka olayları
function success(){
  const t = performance.now()/1000;
  S.successT0 = t; S.successUntil = t + 1.6;
  S.ring.value = 1; S.ring.indet = false;
  setTimeout(() => snd.ching(), 380);           // çember tamamlandığı an
}
function flashError(){ S.errFlashUntil = performance.now()/1000 + 1.2; }

// ------------------------------------------------------------------ uyku / kapanış / beyin
function sleep(on){
  glog(on ? 'uyku basladi' : 'uyandi');
  S.sleeping = on;
  if (on) { S.dissolveTarget = 1; document.body.classList.add('uyku'); }
  else {
    S.dissolveTarget = 0; S.dissolve = 0; S.wakeT0 = snd.now();
    document.body.classList.remove('uyku');
    loop.kick();
  }
}
function shutdown(){
  S.closing = true; S.closeT0 = performance.now()/1000;
  document.body.classList.add('kapanis');
  S.dissolveTarget = 1;
  snd.fadeOut(2.6);
  setTimeout(() => api({action:'kapanis_bitti'}), 3000);
  loop.kick();
}
function dive(){
  if (S.zoomTarget > 0 || S.sleeping || !S.genDone) return;
  S.zoomTarget = 1;
  document.body.classList.add('dalis');
  setTimeout(() => api({action:'beyin'}), 1350);
}

// ------------------------------------------------------------------ çizim döngüsü
const ease = x => x<=0?0:x>=1?1:0.5-0.5*Math.cos(Math.PI*x);
const loop = {
  last: performance.now(), raf: 0, idle: false,
  kick(){ if (!this.raf) this.raf = requestAnimationFrame(frame); },
};

function frame(nowMs){
  loop.raf = 0;
  const dd = S.state || {};
  const tx = S.view ? MINI.x : HX, ty = S.view ? MINI.y : HY, tr = S.view ? MINI.r : HR;
  const moving = Math.abs(CX - tx) + Math.abs(CY - ty) + Math.abs(R - tr) > 0.3;
  const calm = !moving && S.genDone && !S.closing && S.zoom === 0 && S.wakeT0 === null && (dd.cekirdek || 'bekleme') === 'bekleme'
    && S.w.bekleme > 0.995 && S.amp < 0.01 && !dd.halka && nowMs/1000 > S.successUntil;
  // DİKKAT: boşta da HER yenilemede çiz (kare atlama/seyreltme YOK). Gömülü (SetParent) Edge'de tarayıcı bir yenilemede
  // tuvali yeniden çizmezse Windows tuvalsiz eski görüntüyü gösteriyor = çekirdek ve çember yanıp söner. Ölçüm 2026-12-06
  // (Intel UHD, 1920x1080 @125%): 30 kare/sn'de karelerin %35-68'inde çekirdek yok, 60'ta %1-2; ayrı (gömülmemiş) pencerede %0.
  // Edge işlemci yükünde ölçülebilir fark çıkmadı. Ara karede ucuz sunma (makas temizleme), görünmez CSS animasyonu,
  // WS_CLIPCHILDREN ve Edge bayrakları (direct-composition, gpu-compositing, angle=gl, vsync) denendi: hiçbiri çözmedi.
  const dt = Math.min(0.1, (nowMs - loop.last)/1000); loop.last = nowMs;
  if (moving) { const kk = 1 - Math.exp(-dt/0.16); CX += (tx - CX)*kk; CY += (ty - CY)*kk; R += (tr - R)*kk; }
  else { CX = tx; CY = ty; R = tr; }
  const t = nowMs/1000;
  const d = S.state || {};
  const g = genTime();

  // açılış saatine bağlı aşamalar
  if (S.g0 !== null && !S.genDone && g >= T.ringB) { S.genDone = true; api({action:'genesis_bitti'}); }
  if (S.g0 !== null && !S.uiShown && g >= T.uiA) revealUI(false);

  // durum ağırlıkları: hedefe yumuşak geçiş
  const target = d.cekirdek && STATES.includes(d.cekirdek) ? d.cekirdek : 'bekleme';
  const k = 1 - Math.exp(-dt/0.32);
  for (const s of STATES) S.w[s] += ((s === target ? 1 : 0) - S.w[s]) * k;
  const ampT = d.ses || 0;
  S.amp += (ampT - S.amp) * (1 - Math.exp(-dt/(ampT > S.amp ? 0.05 : 0.14)));

  // dönüş/burgu hızları (integre: sıçrama yok)
  const w = S.w;
  S.spin += dt * (0.11 + 0.05*w.dinleme + 0.07*w.konusma + 0.16*w.dusunme + 0.22*w.derin + 0.26*w.gorev + 0.05*w.kamera + 0.04*w.ekran);
  S.swirl += dt * (0.9*w.dusunme + 1.3*w.derin);
  S.swirl2 += dt * (1.1*w.derin);

  // dağılma (uyku/kapanış), dalış
  const dsp = S.closing ? 1/2.4 : 1/1.5;
  S.dissolve += Math.sign(S.dissolveTarget - S.dissolve) * Math.min(Math.abs(S.dissolveTarget - S.dissolve), dt*dsp);
  const zsp = S.zoomTarget > S.zoom ? 1/1.35 : 1/0.9;
  S.zoom += Math.sign(S.zoomTarget - S.zoom) * Math.min(Math.abs(S.zoomTarget - S.zoom), dt*zsp);

  // renk tonu: başarı yeşili / hata kırmızısı
  let tint = [0,0,0], tintW = 0;
  if (t < S.successUntil) { const p = (t - S.successT0); tint = GREEN; tintW = p < 0.4 ? 0 : p < 0.65 ? (p-0.4)/0.25*0.85 : p < 1.15 ? 0.85 : 0.85*(1-(p-1.15)/0.45); }
  const errW = Math.max(w.hata, (S.errFlashUntil && t < S.errFlashUntil) ? 0.8 : 0);
  if (errW > tintW) { tint = RED; tintW = errW*0.96; }
  S.tintW += (tintW - S.tintW) * (1 - Math.exp(-dt/0.12)); if (tintW > 0) S.tint = tint;

  // açılış ölçeği: uyanmada hızlı yeniden oluşum
  let gen = g;
  if (S.wakeT0 !== null) { gen = 0.5 + (snd.now() - S.wakeT0)*2.3; if (gen > 6) S.wakeT0 = null; }
  if (S.g0 === null) gen = -1;

  if (core) {
    const scan = [Math.sin(t*0.13), Math.cos(t*0.17), Math.sin(t*0.11+1.3)];
    const n = Math.hypot(...scan);
    core.draw({t, spin:S.spin, swirl:S.swirl, swirl2:S.swirl2, gen, genScale:1, dissolve:S.dissolve, zoom:ease(S.zoom),
      w: S.w, amp: S.amp, scanAxis: scan.map(x => x/n), cx: CX*DPR, cy: CY*DPR, R: R*DPR, dpr: DPR,
      bright: 1.45, tint: S.tint, tintW: S.tintW,
      count: R >= HR*0.98 ? undefined : COUNTS[S.quality] * Math.max(0.02, (R/HR)**2)});
  }
  drawRing(t, g, dt, moving);
  if (!calm) watchQuality(dt);

  // uyku: parçacıklar bitince döngü durur (yalnız çember kalır, kaynak kullanımı ~0)
  const still = S.sleeping && S.dissolve >= 1 && S.zoom === S.zoomTarget;
  const closedDone = S.closing && S.dissolve >= 1 && (t - S.closeT0) > 2.8;
  if (still || closedDone || document.hidden) return;
  loop.kick();
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) { loop.last = performance.now(); loop.kick(); } });
loop.kick();

// otomatik kalite: yetişemeyen donanımda parçacık sayısı düşer (yalnız açılış bittikten sonra ölçülür)
function watchQuality(dt){
  if (!core || !S.genDone || S.degraded || S.sleeping) return;
  S.frameTimes.push(dt);
  if (S.frameTimes.length < 240) return;
  const avg = S.frameTimes.reduce((a,b)=>a+b,0)/S.frameTimes.length;
  S.frameTimes = [];
  if (avg > 0.024) {
    const next = S.quality === 'yuksek' ? 'orta' : 'dusuk';
    if (next !== S.quality) { S.quality = next; core.setCount(COUNTS[next]); glog('kalite dustu: ' + next + ' (ort kare ' + Math.round(avg*1000) + ' ms)'); }
    if (next === 'dusuk') S.degraded = true;
  }
}

// ------------------------------------------------------------------ Pure Ring Progress (tek çember)
let ringSig = '';
function drawRing(t, g, dt, moving){
  const c = ctx2, rr = R*1.24*DPR, cx = CX*DPR, cy = CY*DPR;
  const ring = S.ring, d = S.state || {};
  const top = -Math.PI/2;
  // boştayken halka sabittir: değişmediyse yeniden çizme (tam ekran gölgeli çizim CPU'ya pahalı)
  const animating = moving || !S.genDone || S.closing || S.zoom > 0 || t < S.successUntil || d.halka || S.w.hata > 0.01 || (S.errFlashUntil && t < S.errFlashUntil);
  const sig = animating ? 'a' + t : `s${W}x${H}:${S.sleeping}:${S.view}`;
  if (sig === ringSig) return;
  ringSig = sig;
  c.clearRect(0, 0, rc.width, rc.height);

  // açılışta çizim (12 yönünden saat yönünde, tek hareket), kapanışta ters yönde sönme
  let draw = 1;
  if (S.g0 === null) draw = 0;
  else if (!S.genDone) draw = ease((g - T.ringA)/(T.ringB - T.ringA));
  if (S.closing) draw = Math.max(0, 1 - ease(((t - S.closeT0) - 0.3)/1.2));
  if (S.zoom > 0) c.globalAlpha = 1 - ease(S.zoom); else c.globalAlpha = 1;
  if (draw <= 0) return;
  // neon hale: çekirdeğin arkasında yumuşak buz mavisi ışıma (çizgi/bant değil, parçacık büyümez)
  const ga = (S.sleeping ? 0.05 : 0.16) * draw, gr = R*1.3*DPR;
  const hg = c.createRadialGradient(cx, cy, R*0.1*DPR, cx, cy, gr);
  hg.addColorStop(0, 'rgba(30,190,255,0)'); hg.addColorStop(0.58, `rgba(30,190,255,${ga*0.25})`); hg.addColorStop(0.76, `rgba(60,215,255,${ga})`); hg.addColorStop(1, 'rgba(30,190,255,0)');
  c.shadowBlur = 0; c.fillStyle = hg; c.beginPath(); c.arc(cx, cy, gr, 0, Math.PI*2); c.fill();

  const ok = t < S.successUntil ? Math.max(0, Math.min(1, ((t - S.successT0) - 0.38)/0.25)) * (t > S.successUntil - 0.45 ? (S.successUntil - t)/0.45 : 1) : 0;
  const err = Math.max(S.w.hata, 0);
  const base = mix([40,222,255], ok > 0 ? [48,255,165] : [255,64,95], ok > 0 ? ok : err);
  c.lineCap = 'round';
  c.shadowBlur = 9*DPR; c.shadowColor = `rgba(${base[0]},${base[1]},${base[2]},0.75)`;
  c.strokeStyle = `rgba(${base[0]},${base[1]},${base[2]},${S.sleeping ? 0.75 : 0.92})`;
  c.lineWidth = 1.35*DPR;
  c.beginPath(); c.arc(cx, cy, rr, top, top + Math.PI*2*draw); c.stroke();
  if (!S.genDone && draw > 0 && draw < 1) {               // çizen ucun parıltısı
    const a = top + Math.PI*2*draw;
    c.fillStyle = 'rgba(221,255,255,0.95)'; c.shadowColor = 'rgba(153,255,255,1)'; c.shadowBlur = 14*DPR;
    c.beginPath(); c.arc(cx + rr*Math.cos(a), cy + rr*Math.sin(a), 1.6*DPR, 0, Math.PI*2); c.fill();
  }
  if (!S.genDone || S.closing || S.sleeping) return;

  // görev ilerlemesi: yarı saydam buz mavisi ışık, aynı çember üzerinde (yüzde/çubuk/ikinci halka YOK)
  const h = d.halka;
  const inSuccess = t < S.successUntil;
  if (!h && !inSuccess) { ring.shown = 0; ring.value = null; return; }
  if (h && !inSuccess) { ring.value = h.belirsiz ? null : h.deger; ring.indet = !!h.belirsiz; }
  c.shadowColor = 'rgba(221,255,255,1)'; c.shadowBlur = 14*DPR;
  c.lineWidth = 2.8*DPR;
  if (ring.value === null || ring.indet) {
    // belirsiz ilerleme: çember üzerinde yumuşak dolaşan ışık (sahte yüzde yok)
    const a = top + (t*0.55 % 1)*Math.PI*2, len = Math.PI*0.32;
    const steps = 18;
    for (let i=0;i<steps;i++){
      const f = i/steps;
      c.strokeStyle = `rgba(221,255,255,${0.55*f*f})`;
      c.beginPath(); c.arc(cx, cy, rr, a - len*(1-f), a - len*(1-f) + len/steps + 0.004); c.stroke();
    }
    return;
  }
  ring.shown += (ring.value - ring.shown) * (1 - Math.exp(-dt/(inSuccess ? 0.12 : 0.6)));
  const okc = ok > 0 ? `rgba(48,255,165,${0.6+0.35*ok})` : 'rgba(221,255,255,0.78)';
  c.strokeStyle = okc;
  c.beginPath(); c.arc(cx, cy, rr, top, top + Math.PI*2*Math.max(0.002, ring.shown)); c.stroke();
}
const mix = (a, b, f) => a.map((x,i) => Math.round(x + (b[i]-x)*Math.max(0, Math.min(1, f))));

// ------------------------------------------------------------------ arayüz (DOM)
const TR_W = {clear:'Açık', partly:'Parçalı bulutlu', cloud:'Bulutlu', fog:'Sisli', rain:'Yağmurlu', snow:'Karlı', storm:'Fırtınalı'};
function updateUI(d, first){
  const sys = d.sys || {};
  for (const k of ['cpu','ram','disk','pil']) {
    const el = document.querySelector(`[data-g="${k}"]`); if (!el) continue;
    const v = sys[k];
    el.querySelector('.v').textContent = v == null ? '—' : v + '%';
    const arc = el.querySelector('.arc');
    arc.style.strokeDashoffset = String(113.1 * (1 - (v == null ? 0 : v/100)));
    el.classList.toggle('warn', v != null && (k === 'pil' ? v < 20 && !sys.sarj : v >= 85));
    if (k === 'pil') el.classList.toggle('yok', v == null);
  }
  const hv = d.hava;
  $('#hava').hidden = !hv;
  if (hv) { $('#derece').textContent = hv.derece + '°'; $('#hdurum').textContent = TR_W[hv.tur] || ''; $('#sehir').textContent = hv.sehir || ''; }
  $('#durum').textContent = d.yazi || '';
  $('#durum').classList.toggle('on', !!d.yazi && S.uiShown);
  $('#durum').classList.toggle('kotu', d.cekirdek === 'hata');
  $('#mic').classList.toggle('off', !d.mikrofon);
  $('#mic').dataset.tip = d.mikrofon ? 'Mikrofon açık' : 'Mikrofon kapalı';
  $('#cam').classList.toggle('on', !!d.kamera);
  $('#cam').dataset.tip = d.kamera ? 'Kamerayı kapat' : 'Kamerayı aç';
  const soz = d.soz || {};
  const key = (soz.n || 0) + ':' + (soz.metin || '');
  if (soz.metin && key !== S.lastSoz) {
    S.lastSoz = key; S.sozAt = performance.now();
    const el = $('#soz'); el.textContent = soz.metin.trim(); el.className = 'on ' + (soz.kim === 'user' ? 'sen' : 'jarvis');
  }
  if (taskPanelOpen) renderTasks();
}
setInterval(() => {                                          // konuşma yazısı birkaç saniye sonra yumuşakça kaybolur
  if (S.sozAt && performance.now() - S.sozAt > 4200) { $('#soz').classList.remove('on'); S.sozAt = 0; }
  const n = new Date();
  $('#saat').textContent = n.toLocaleTimeString('tr-TR', {hour:'2-digit', minute:'2-digit'});
  $('#tarih').textContent = n.toLocaleDateString('tr-TR', {day:'numeric', month:'long', year:'numeric', weekday:'long'});
}, 500);

// mesaj kutusu
$('#form').addEventListener('submit', e => {
  e.preventDefault();
  const v = $('#msg').value.trim(); if (!v) return;
  api({action:'mesaj', metin: v}); $('#msg').value = '';
});
// sağ alt simgeler
$('#mic').onclick = () => api({action:'mikrofon'});
$('#cam').onclick = () => api({action:'kamera'});
$('#power').onclick = e => { e.stopPropagation(); toggle('#powermenu'); };
$('#p-mini').onclick = () => { hideMenus(); api({action:'mini'}); };
$('#p-sleep').onclick = () => { hideMenus(); api({action:'uyku'}); };
$('#p-off').onclick = () => { hideMenus(); api({action:'kapat'}); };
// menü (yalnız üç seçenek)
$('#menubtn').onclick = e => { e.stopPropagation(); toggle('#menu'); };
for (const b of document.querySelectorAll('#menu [data-item]')) b.onclick = () => {
  hideMenus();
  const it = b.dataset.item;
  if (it === 'beyin') dive();
  else if (it === 'studyo') openView('studyo');
  else api({action:'menu', item: it});           // ayarlar: arka uç 'ayarlar' olayıyla sayfayı açar
};
function toggle(sel){ const m = $(sel), open = m.classList.contains('on'); hideMenus(); if (!open) m.classList.add('on'); }
function hideMenus(){ for (const m of document.querySelectorAll('.pop')) m.classList.remove('on'); }
addEventListener('click', hideMenus);
addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (document.querySelector('.pop.on') || taskPanelOpen) { hideMenus(); closeTasks(); }
    else if (S.view) closeView();
    else api({action:'esc'});
    return;
  }
  if (S.view) return;
  if (S.sleeping && e.key !== 'Escape') api({action:'uyan'});
  if ((e.key === 'f' || e.key === 'F') && document.activeElement !== $('#msg')) api({action:'odak', acik: !(S.state||{}).odak});
});

// çekirdek: çift tık = organik beyin; çembere tık = görev ayrıntıları; uykudayken tık = uyan
rc.addEventListener('dblclick', e => { if (!S.view && dist(e) < R*1.08) dive(); });
rc.addEventListener('click', e => {
  if (S.sleeping) { api({action:'uyan'}); return; }
  const r = dist(e);
  if (Math.abs(r - R*1.24) < 16 && (S.state||{}).halka) openTasks();
});
rc.addEventListener('mousemove', e => {
  const r = dist(e);
  rc.style.cursor = (Math.abs(r - R*1.24) < 16 && (S.state||{}).halka) || r < R*1.08 ? 'pointer' : 'default';
});
const dist = e => Math.hypot(e.clientX - CX, e.clientY - CY);

// ------------------------------------------------------------------ geçici holografik paneller
function panel(text, level, opts = {}){
  const box = $('#panels');
  const p = document.createElement('div');
  p.className = 'holo ' + level;
  p.innerHTML = '<div class="hd"><span class="tt"></span><button class="min" data-tip="Küçült">–</button><button class="x" data-tip="Kapat">×</button></div><div class="bd"></div>';
  p.querySelector('.tt').textContent = opts.title || (level === 'hata' ? 'Sorun' : level === 'uyari' ? 'Uyarı' : 'JARVIS');
  p.querySelector('.bd').textContent = text;
  p.querySelector('.x').onclick = () => closePanel(p);
  p.querySelector('.min').onclick = () => p.classList.toggle('kucuk');
  box.prepend(p);
  requestAnimationFrame(() => p.classList.add('on'));
  while (box.children.length > 4) box.lastChild.remove();
  if (!opts.sticky) setTimeout(() => { if (!p.matches(':hover')) closePanel(p); else p.addEventListener('mouseleave', () => closePanel(p), {once:true}); }, opts.ms || 8000);
}
function closePanel(p){ p.classList.remove('on'); setTimeout(() => p.remove(), 400); }
function taniPanel(res){
  const bad = Object.entries(res || {}).filter(([,v]) => v.ok === false).map(([k,v]) => `• ${NAMES[k] || k}${v.not ? ': ' + v.not : ''}`);
  if (bad.length) panel(bad.join('\n'), 'uyari', {title:'Hazır olmayan sistemler', ms: 14000});
}
const NAMES = {gemini:'Gemini bağlantısı', ses:'Ses sistemi', mikrofon:'Mikrofon', hafiza:'Hafıza', zeka:'Merkezi zekâ',
  ajanlar:'Ajan sistemi', moduller:'Modüller', gorevler:'Yarım görevler'};

// görev ayrıntıları (çembere tıklayınca): yüzde ya da çubuk YOK
let taskPanelOpen = false;
const STATE_TR = {kuyrukta:'Sırada', calisiyor:'Çalışıyor', bekliyor:'Onay/kota bekliyor'};
function openTasks(){ taskPanelOpen = true; $('#tasks').classList.add('on'); renderTasks(); }
function closeTasks(){ taskPanelOpen = false; $('#tasks').classList.remove('on'); }
$('#tasks .x').onclick = closeTasks;
function renderTasks(){
  const list = $('#tasks .bd'); list.innerHTML = '';
  const ts = (S.state||{}).gorevler || [];
  if (!ts.length) { list.textContent = 'Şu an çalışan görev yok.'; return; }
  for (const t of ts) {
    const row = document.createElement('div'); row.className = 'task';
    row.innerHTML = '<div class="tn"></div><div class="ts"></div><div class="tb"><button data-i="duraklat">Duraklat</button><button data-i="devam">Devam</button><button data-i="iptal">İptal</button></div>';
    row.querySelector('.tn').textContent = t.title;
    row.querySelector('.ts').textContent = [STATE_TR[t.state] || t.state, t.adim, t.not].filter(Boolean).join(' · ');
    for (const b of row.querySelectorAll('button')) {
      if (t.origin === 'jarvis' && b.dataset.i !== 'iptal') b.disabled = true;   // izlenen JARVIS işi: yalnız iptal
      b.onclick = () => api({action:'gorev', islem: b.dataset.i, id: t.id});
    }
    list.appendChild(row);
  }
}

// ------------------------------------------------------------------ tam sayfa görünümler: Ayarlar, Video Stüdyosu
let studioTimer = 0;
function openView(name){
  if (S.view === name) return;
  for (const v of document.querySelectorAll('.view')) v.classList.toggle('on', v.id === 'v-' + name);
  S.view = name; document.body.classList.add('gorunum'); loop.kick();
  clearInterval(studioTimer);
  if (name === 'studyo') { api({action:'studyo_al'}); studioTimer = setInterval(() => api({action:'studyo_al'}), 2500); }
}
function closeView(){
  for (const v of document.querySelectorAll('.view')) v.classList.remove('on');
  S.view = null; document.body.classList.remove('gorunum'); clearInterval(studioTimer); loop.kick();
}
for (const b of document.querySelectorAll('.view .kapat')) b.onclick = closeView;
for (const b of document.querySelectorAll('.view [data-e]')) b.onclick = () => api({action:'ayar_eylem', item: b.dataset.e});

const el = (tag, cls, text) => { const x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; };

function renderSettings(d){
  const box = $('#ay-liste'); box.innerHTML = '';
  let group = '';
  for (const it of d.ayarlar || []) {
    if (it.grup !== group) { group = it.grup; box.appendChild(el('h2', '', group)); }
    const row = el('div', 'satir');
    const lab = el('span', '', it.etiket);
    if (it.yeniden) lab.appendChild(el('small', '', 'yeniden açılışta geçerli'));
    row.appendChild(lab);
    let ctl;
    if (it.tur === 'bool') {
      ctl = el('button', 'anahtar' + (it.deger ? ' acik' : '')); ctl.setAttribute('role', 'switch'); ctl.setAttribute('aria-checked', String(!!it.deger));
      ctl.onclick = () => { const v = !ctl.classList.contains('acik'); ctl.classList.toggle('acik', v); api({action:'ayar', anahtar: it.anahtar, deger: v}); };
    } else if (it.tur === 'secim') {
      ctl = el('select');
      for (const o of it.secenekler) { const op = el('option', '', o.ad); op.value = o.deger; if (o.deger === it.deger) op.selected = true; ctl.appendChild(op); }
      ctl.onchange = () => api({action:'ayar', anahtar: it.anahtar, deger: ctl.value});
    } else {
      ctl = el('input'); ctl.type = 'range'; ctl.min = it.min; ctl.max = it.max; ctl.value = it.deger;
      ctl.onchange = () => api({action:'ayar', anahtar: it.anahtar, deger: Number(ctl.value)});
    }
    row.appendChild(ctl); box.appendChild(row);
  }
  const api_ = $('#ay-api'); api_.innerHTML = '';
  for (const a of d.api || []) {
    const r = el('div', 'api');
    r.appendChild(el('span', '', a.ad + (a.zorunlu ? ' *' : '')));
    const right = el('span');
    if (a.kayitli) { right.appendChild(el('span', 'm', a.maske + '  ')); right.appendChild(el('span', a.durum === 'GEÇERSİZ' ? 'bad' : a.durum === 'Doğrulandı' ? 'ok' : '', a.durum)); }
    else right.appendChild(el('span', 'yok', 'yok'));
    r.appendChild(right); api_.appendChild(r);
  }
  const od = $('#ay-odak'); od.classList.toggle('acik', !!(S.state||{}).odak);
  od.onclick = () => { const v = !od.classList.contains('acik'); od.classList.toggle('acik', v); api({action:'odak', acik: v}); };
}

// Stüdyo: yüzde YOK; aşamalar nokta + zaman çizelgesi bölütleri, ilerleme yalnız çekirdeğin halkasında
for (const r of document.querySelectorAll('input[name=st-tur]')) r.onchange = () => { $('#st-sure').hidden = r.value !== 'uzun' || !r.checked; };
$('#st-form').addEventListener('submit', e => {
  e.preventDefault();
  const tur = document.querySelector('input[name=st-tur]:checked').value;
  api({action:'studyo_baslat', tur, metin: $('#st-konu').value.trim(), dk: Number($('#st-dk').value) || 8});
  $('#st-konu').value = '';
});
let stVideo = '';
function setVideo(url){
  if (!url || url === stVideo) return;
  stVideo = url; const v = $('#st-video'); v.src = url; $('#st-videoyok').hidden = true;
}
function renderStudio(d){
  const isler = $('#st-isler'); isler.innerHTML = '';
  if (!(d.isler || []).length) isler.appendChild(el('p', 'not', 'Şu an üretim yok.'));
  for (const j of d.isler || []) {
    const box = el('div', 'is'); box.appendChild(el('div', 'ib', j.baslik));
    for (const a of j.asamalar) box.appendChild(el('div', 'asama ' + (a.durum === 'çalışıyor' ? 'calisiyor' : a.durum === 'bitti' ? 'bitti' : a.durum === 'hata' ? 'hata' : ''), a.ad));
    if (j.not) box.appendChild(el('div', 'not', j.not));
    isler.appendChild(box);
  }
  const zaman = $('#st-zaman'); zaman.innerHTML = '';
  const cur = (d.isler || [])[0];
  if (cur) for (const a of cur.asamalar) {
    const seg = el('div', 'seg ' + (a.durum === 'çalışıyor' ? 'calisiyor' : a.durum === 'bitti' ? 'bitti' : a.durum === 'hata' ? 'hata' : ''));
    seg.title = a.ad + ' · ' + a.durum; seg.appendChild(el('span', '', a.ad)); zaman.appendChild(seg);
  }
  const sh = $('#st-sahne'); sh.innerHTML = '';
  if (!(d.sahneler || []).length) sh.appendChild(el('p', 'not', 'Sahne listesi senaryo yazılınca görünür.'));
  for (const c of d.sahneler || []) { const r = el('div', 'sahne'); r.appendChild(el('b', '', String(c.no))); r.appendChild(document.createTextNode((c.yer ? c.yer + ' — ' : '') + c.ozet)); sh.appendChild(r); }
  const co = $('#st-cikti'); co.innerHTML = '';
  if (!(d.ciktilar || []).length) co.appendChild(el('p', 'not', 'Henüz video yok.'));
  for (const o of d.ciktilar || []) {
    const b = el('button', 'cikti', o.konu || o.tur); b.appendChild(el('small', '', `${o.tur} · ${o.tarih}`));
    b.onclick = () => setVideo(o.url); co.appendChild(b);
  }
  if (!stVideo && (d.ciktilar || [])[0]) setVideo(d.ciktilar[0].url);
  $('#st-dk').value = $('#st-dk').value || d.varsayilan_dk || 8;
}
