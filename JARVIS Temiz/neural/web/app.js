// NEURAL SYSTEM V9 — Advanced Intelligence Engine (Sistem ekranı)
// Görsel durumların TAMAMI arka ucun ürettiği olaylardan beslenir (SSE). Gerçek modda sahte hareket yoktur.
// Boştayken çizim döngüsü tamamen durur (GPU harcamaz); yalnız olay, etkileşim ya da gerçek aktif ajan çizim üretir.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

const TOKEN = new URLSearchParams(location.search).get('t') || '';
const FOCUS = new URLSearchParams(location.search).get('odak') || '';
const EMBED = new URLSearchParams(location.search).get('gomulu') === '1';   // JARVIS penceresine gömülü
// Electric Blue OS paleti (Fluid Genesis ana ekranıyla aynı): simsiyah zemin, elektrik mavisi, buz mavisi ilerleme
const HEX = { bg: 0x000000, panel: 0x041A1F, active: 0x99FFFF, idle: 0x3F7A80, done: 0x30FFA5, err: 0xFF405F, appr: 0xE7BA68, text: 0xDDFFFF, ice: 0xDDFFFF };
const CSS = { active: '#99FFFF', idle: '#5A9298', done: '#30FFA5', err: '#FF405F', appr: '#E7BA68' };
const GIRIS = new URLSearchParams(location.search).get('giris') === '1';   // ana ekrandan çift tıkla gelindi: çekirdekten dışarı açılış
// Şartnamedeki görsel organizasyon (Araştırma/Stüdyo/Finans/Yazılım/Kalite/Operasyon) GERÇEK 22 ajana eşlenir; ajanlar silinmez.
const DEPT_AD = { arastirma: 'Araştırma', studyo: 'Stüdyo', finans: 'Finans', yazilim: 'Yazılım', kalite: 'Kalite', operasyon: 'Operasyon' };
const KISA = { a01: 'Web', a02: 'Trend', a03: 'Kaynak', a04: 'Analiz', a05: 'Yayın', a06: 'Senaryo', a07: 'Montaj', a08: 'Ses', a09: 'Görsel',
  a10: 'Piyasa', a11: 'Kripto', a12: 'Risk', a13: 'Hata', a14: 'Kod', a15: 'Mimar', a16: 'Performans', a17: 'Denetim', a18: 'Test', a19: 'Güvenlik',
  a20: 'Plan', a21: 'Yürütme', a22: 'Hafıza' };
const CORE_R = 104, RING_R = 128;                   // çekirdek küre ve TEK ince ışık çemberi (metalik halka / bölme yok)
const STATUS = { idle: 'idle', active: 'active', retrying: 'active', waiting: 'idle', approval: 'appr', done: 'done', error: 'err' };
const STATUS_TR = { idle: 'bekliyor', active: 'aktif', retrying: 'yeniden deniyor', waiting: 'kota/sıra bekliyor', approval: 'onay bekliyor', done: 'tamamlandı', error: 'hata' };
const KIND_COL = { gorev: HEX.active, sonuc: HEX.active, denetim: HEX.done, onay: HEX.appr, hata: HEX.err };
const QUAL = { yuksek: { pr: 2, parts: 11000, fps: 60, aa: true }, orta: { pr: 1.25, parts: 6500, fps: 45, aa: true }, dusuk: { pr: 1, parts: 2600, fps: 30, aa: false } };
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tm = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString('tr-TR', { hour12: false }) : '–';
const dur = (ms) => ms == null ? '–' : ms < 1000 ? `${Math.round(ms)} ms` : ms < 60000 ? `${(ms / 1000).toFixed(1)} sn` : `${Math.round(ms / 60000)} dk`;

// ------------------------------------------------------------------ durum
function blankState() { return { agents: {}, tasks: [], hist: [], approvals: [], counters: {}, budget: {}, events: [], lastSeq: 0, taskCh: new Map() }; }
const S = { real: blankState(), sim: blankState(), replay: null, mode: 'gercek', yapi: null, sel: null, selCh: null, dim: false,
  animPaused: false, view: '3d', quality: localStorage.getItem('nq') || 'yuksek', dept: '', tab: 'ajan', fps: 0, health: null };
const vis = () => S.replay || (S.mode === 'sim' ? S.sim : S.real);

async function api(path, body) {
  const url = path + (path.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(TOKEN);
  const opt = body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Neural-Token': TOKEN }, body: JSON.stringify(body) } : {};
  const r = await fetch(url, opt);
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}
const cmd = async (action, extra = {}) => { try { const r = await api('/api/cmd', { action, ...extra }); toast(r.sonuc || r.hata || 'tamam'); return r; } catch (e) { toast('Komut gönderilemedi: ' + e.message, 'err'); } };

function applySnapshot(st, snap) {
  st.agents = {}; for (const [id, a] of Object.entries(snap.ajanlar || {})) st.agents[id] = { ...a };
  st.tasks = snap.gorevler || []; st.hist = snap.gecmis || []; st.approvals = snap.onaylar || [];
  st.counters = snap.sayaclar || {}; st.budget = snap.butce || {}; st.lastSeq = Math.max(st.lastSeq, snap.son_seq || 0);
  if (snap.kanal_aktif) st.taskCh = new Map(Object.entries(snap.kanal_aktif).map(([k, v]) => [k, new Set(v)]));   // görev-kanal sayımı (arka uç)
  st.incidents = snap.olaylar || []; st.paused = snap.duraklatildi; st.estop = snap.acil; st.lastVoice = snap.son_sesli || st.lastVoice;
}
async function loadState(kanal = 'gercek') {
  try {
    const snap = await api('/api/state' + (kanal === 'sim' ? '?kanal=sim' : ''));
    if (!S.yapi) { S.yapi = snap.yapi; buildWorld(); }
    if (kanal === 'sim') { S.simInfo = snap; } else applySnapshot(S.real, snap);
    refreshVisual(); panels();
  } catch (e) { setConn('bad', 'durum alınamadı: ' + e.message); }
}
let stateTimer = 0;
const scheduleState = () => { if (!stateTimer) stateTimer = setTimeout(() => { stateTimer = 0; loadState(); }, 350); };

// ------------------------------------------------------------------ olaylar (SSE: otomatik yeniden bağlanma + Last-Event-ID telafisi)
const streams = {};
function connect(kanal) {
  if (streams[kanal]) return;
  const st = kanal === 'sim' ? S.sim : S.real;
  const es = new EventSource(`/api/events?t=${encodeURIComponent(TOKEN)}&kanal=${kanal}&since=${st.lastSeq}`);
  streams[kanal] = es;
  es.onopen = () => { if (kanal === 'gercek') { setConn('', 'canlı bağlantı · olay #' + st.lastSeq); scheduleState(); } };
  es.onerror = () => { if (kanal === 'gercek') setConn('warn', 'bağlantı koptu, yeniden bağlanılıyor (eksik olaylar telafi edilecek)…'); };
  es.addEventListener('resync', () => loadState());
  es.addEventListener('ui', (m) => { try { const d = JSON.parse(m.data); if (d.giris) startIntro(); if (d.odak) applyFocus(d.odak); } catch { /* yok say */ } });
  es.onmessage = (m) => { let ev; try { ev = JSON.parse(m.data); } catch { return; } onEvent(st, ev, kanal); };
}
function onEvent(st, ev, kanal) {
  if (ev.seq && ev.seq <= st.lastSeq && kanal === 'gercek') return;
  st.lastSeq = Math.max(st.lastSeq, ev.seq || 0);
  st.events.push(ev); if (st.events.length > 1500) st.events.splice(0, st.events.length - 1500);
  const live = !S.replay && ((kanal === 'sim') === (S.mode === 'sim'));
  reduce(st, ev, live);
  if (kanal === 'gercek') {
    if (/^(task|approval|incident|budget|system\.emergency|system\.resumed)/.test(ev.event_type)) scheduleState();
    if (ev.event_type === 'system.health_updated') S.health = { ...(S.health || {}), ...(ev.resource_usage || {}) };
    if (S.mode === 'gercek') {
      if (ev.event_type === 'task.completed') toast('✔ ' + ev.payload_summary);
      if (ev.event_type === 'task.failed' || ev.event_type === 'incident.opened') toast('✘ ' + ev.payload_summary, 'err');
      if (ev.event_type === 'approval.requested') toast('Onay bekleniyor: ' + ev.payload_summary, 'appr');
      if (ev.event_type === 'budget.limit_reached') toast('Bütçe/kota: ' + ev.payload_summary, 'appr');
    }
    setConn('', 'canlı bağlantı · olay #' + st.lastSeq);
  }
  panelsSoon();
}
function reduce(st, ev, live) {
  const a = ev.agent_id && st.agents[ev.agent_id];
  const t = ev.event_type;
  if (t === 'tool.started' && ev.resource_usage?.kaynak === 'gemini_live') {
    st.lastVoice = ev;                                                   // JARVIS'in sesli isteğe yaptığı gerçek işlem
    if (live && ev.resource_usage.ajan === 'core') { coreFlashUntil = performance.now() + 1400; want(); }   // ajansız: Core kendisi
  }
  if (t === 'system.mode' && ev.status === 'sim_reset') { for (const x of Object.values(st.agents)) Object.assign(x, { status: 'idle', step: '' }); packets.length = 0; for (const v of [...Object.values(veins), ...Object.values(vein2d)]) v.packs.length = 0; st.events = [ev]; st.taskCh = new Map(); refreshVisual(); return; }
  const ru = ev.resource_usage || {};
  if (a) {
    if (ru.arac !== undefined && t !== 'tool.completed' && t !== 'tool.failed') a.tool = ru.arac;
    if (ru.api) a.api = ru.api;
    if (ru.model) a.model = ru.model;
    if (ru.veri) a.data = ru.veri;
    if (ru.peer) a.peer = ru.peer;
    if (t === 'tool.completed' || t === 'tool.failed') { a.ok = t === 'tool.completed'; a.tool = ''; }
    if (t === 'task.progress' && ev.progress != null) a.progress = ev.progress;
    if (t === 'agent.activated') { a.status = 'active'; a.step = ev.payload_summary; a.task_id = ev.task_id; a.started_at = ev.timestamp; a.ok = null; }
    else if (t === 'agent.completed') { a.status = 'done'; a.last_result = ev.payload_summary; a.ok = true; a.tool = ''; }
    else if (t === 'agent.failed') { a.status = 'error'; a.last_error = ev.payload_summary; a.ok = false; a.tool = ''; }
    else if (t === 'agent.retrying') { a.status = 'retrying'; if (live) flash(ev.agent_id, HEX.appr); }
    else if (t === 'agent.idle') { a.status = 'idle'; }
    else if (t === 'approval.requested') { a.status = 'approval'; }
    else if (t === 'approval.granted') { a.status = 'active'; }
    else if (t === 'tool.completed' || t === 'tool.started') { if (live) flash(ev.agent_id, HEX.active, 0.45); }
    else if (t === 'tool.failed') { if (live) flash(ev.agent_id, HEX.err, 0.6); }
  }
  if (t === 'message.sent' && ev.task_id && ev.source_agent_id && ev.target_agent_id) {
    const ch = [ev.source_agent_id, ev.target_agent_id].sort().join('~');
    if (!st.taskCh.has(ch)) st.taskCh.set(ch, new Set());
    st.taskCh.get(ch).add(ev.task_id);
    for (const [x, y] of [[ev.source_agent_id, ev.target_agent_id], [ev.target_agent_id, ev.source_agent_id]]) if (st.agents[x]) st.agents[x].peer = y;
  }
  if ((t === 'task.completed' || t === 'task.failed' || t === 'task.cancelled') && ev.task_id) {
    for (const set of st.taskCh.values()) set.delete(ev.task_id);          // görev bitti: yalnız bu göreve ait ışık söner
    setTimeout(() => { for (const x of Object.values(st.agents)) if (x.task_id === ev.task_id && x.status !== 'error') x.status = 'idle'; refreshVisual(); }, 5000);
  }
  if (t === 'message.sent' && live) sendPacket(ev.source_agent_id, ev.target_agent_id, KIND_COL[ev.status] ?? HEX.active);
  if (live) refreshVisual();
}

// ------------------------------------------------------------------ yerleşim
const DEPT_POS = { sol_ust: [-560, 250, 10], ust_orta: [0, 345, -40], sag_ust: [560, 250, 10], sag_alt: [560, -250, 10], alt_orta: [0, -345, -40], sol_alt: [-560, -250, 10] };
const POS = {}; const DEPT_OF = {}; const ROLE = {}; const MGR = {};   // MGR: ajan → bağlı olduğu üst birim (uzman→yönetici→core)
const SEG_ORDER = [];
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
function layout() {
  POS.core = new THREE.Vector3(0, 0, 0);
  for (const d of S.yapi.departments) {
    const m = new THREE.Vector3(...DEPT_POS[d.konum]);
    POS[d.yonetici] = m; DEPT_OF[d.yonetici] = d.id; ROLE[d.yonetici] = 'yonetici'; MGR[d.yonetici] = 'core';
    for (const u of d.uzmanlar) MGR[u] = d.yonetici;
    const out = new THREE.Vector2(m.x, m.y * 1.6).normalize();
    const n = d.uzmanlar.length, spread = n > 3 ? 1.75 : 1.35;
    d.uzmanlar.forEach((id, i) => {
      const ang = Math.atan2(out.y, out.x) + (n === 1 ? 0 : (i / (n - 1) - 0.5) * spread);
      const r = 150 + (i % 2) * 28;
      POS[id] = new THREE.Vector3(m.x + Math.cos(ang) * r, m.y + Math.sin(ang) * r * 0.78, m.z + [-55, 40, -20, 60][i % 4]);
      DEPT_OF[id] = d.id; ROLE[id] = 'uzman';
    });
  }
  ROLE.core = 'core';
  const ids = S.yapi.agents.filter((a) => a.id !== 'core').sort((a, b) => a.no - b.no).map((a) => a.id);
  SEG_ORDER.splice(0, SEG_ORDER.length, ...ids);
}
function curveFor(ch) {
  const A = POS[ch.a].clone(), B = POS[ch.b].clone(), r = rng([...ch.id].reduce((h, c) => h * 31 + c.charCodeAt(0), 7));
  if (ch.a === 'core') A.copy(B.clone().setZ(0).normalize().multiplyScalar(RING_R + 6));
  const mid = A.clone().lerp(B, 0.5), dir = B.clone().sub(A), len = dir.length(), perp = new THREE.Vector3(-dir.y, dir.x, 0).normalize();
  const pts = [A];
  if (ch.tur === 'dal') {   // organik dallanma: aynı departmanın dalları ortak bir gövdeden ayrılır
    const out = A.clone().setZ(0).normalize().multiplyScalar(42);
    const trunk = A.clone().add(out).add(new THREE.Vector3(0, 0, (r() - 0.5) * 20));
    pts.push(trunk, trunk.clone().lerp(B, 0.55).add(perp.clone().multiplyScalar((r() - 0.5) * 30)).add(new THREE.Vector3(0, 0, (r() - 0.5) * 40)));
  } else {
    const bow = ch.tur === 'capraz' ? 0.22 : 0.1;
    const side = ch.tur === 'capraz' ? (mid.length() > 1 ? Math.sign(perp.dot(mid)) || 1 : 1) : (r() > 0.5 ? 1 : -1);
    pts.push(A.clone().lerp(B, 0.28).add(perp.clone().multiplyScalar(side * len * bow * (0.6 + r() * 0.5))).add(new THREE.Vector3(0, 0, (r() - 0.5) * 90)));
    pts.push(A.clone().lerp(B, 0.68).add(perp.clone().multiplyScalar(side * len * bow * (0.3 + r() * 0.5))).add(new THREE.Vector3(0, 0, (r() - 0.5) * 70)));
  }
  pts.push(B);
  return new THREE.CatmullRomCurve3(pts, false, 'centripetal');
}

// ------------------------------------------------------------------ 3D sahne
const stage = $('#stage'), glc = $('#gl'), c2d = $('#c2d');
let renderer = null, scene, cam, camP, camO, controls, coreGroup, sphere, ringMesh, capLines, segs = [], mgrMeshes = {}, specMesh, specIdx = {}, halos = {}, veins = {}, pick = [], packetPts;
const packets = []; const flashes = []; let coreFlashUntil = 0;
let webgl = true, composer = null, renderPass = null, bloom = null;
function renderScene() { if (composer) composer.render(); else renderer.render(scene, cam); }
// Damar = 3 katman: (1) koyu metalik mavi DIŞ doku (her zaman görünür, hareketsiz), (2) yarı saydam ışık taşıyan İÇ damar
// (aktif görev bağlantısında KESİNTİSİZ cyan yanar; uOn 0..1 yumuşak geçiş), (3) gerçek veri aktarımında kaynaktan hedefe
// giden parlak, kuyruklu ELEKTRİK PAKETLERİ (uPk: konum, şiddet, yön).
const TAPER_GLSL = `float taper(float x, float tp, float seed){ return (1.0-tp*x)*(0.82+0.18*sin(x*23.0+seed)); }`;
const veinVS = `uniform float uRad; uniform float uSeed; uniform float uTaper; varying vec2 vUv; varying vec3 vN; varying vec3 vV;
${TAPER_GLSL}
void main(){ vUv=uv; vec3 p=position-normal*uRad*(1.0-taper(uv.x,uTaper,uSeed));
vec4 mv=modelViewMatrix*vec4(p,1.0); vN=normalize(normalMatrix*normal); vV=normalize(-mv.xyz); gl_Position=projectionMatrix*mv; }`;
const veinFS = `uniform vec3 uBase; uniform vec3 uCol; uniform float uOn; uniform float uOp; uniform float uSel; uniform float uSeed;
varying vec2 vUv; varying vec3 vN; varying vec3 vV;
void main(){ float rim=pow(1.0-abs(dot(vN,vV)),1.6);
vec3 c=uBase*(0.20+0.60*rim)+vec3(0.62,0.78,0.92)*pow(rim,6.0)*0.32;      // metalik gövde + kenar parlaması
c*=0.90+0.10*sin(vUv.x*320.0+uSeed*5.0);                                   // ince boyuna doku
c+=uCol*uOn*(0.08+0.30*rim)+vec3(0.25,0.55,0.75)*uSel*0.22;
gl_FragColor=vec4(c, clamp(uOp*(0.42+0.48*rim)+uOn*0.12,0.0,1.0));
#include <colorspace_fragment>
}`;
const coreFS = `uniform vec3 uCol; uniform float uOn; uniform float uOp; uniform float uTime; uniform float uSeed; uniform vec4 uPk[4]; uniform vec3 uPc[4];
varying vec2 vUv; varying vec3 vN; varying vec3 vV;
void main(){ float face=1.0-pow(1.0-abs(dot(vN,vV)),2.0);
float steady=0.96+0.04*sin(vUv.x*36.0-uTime*0.9+uSeed);                    // kesintisiz ışık; çok hafif canlılık (nefes YOK)
vec3 c=uCol*uOn*(0.30+0.70*face)*steady; float a=uOn*(0.30+0.50*face);
for(int i=0;i<4;i++){ float d=(vUv.x-uPk[i].x)*uPk[i].z;                  // d<0: başın arkası (kuyruk)
  float head=exp(-d*d*2600.0); float tail=d<0.0?exp(d*16.0)*0.6:0.0; float k=(1.9*head+tail)*uPk[i].y;
  c+=mix(uPc[i],vec3(1.0),head*0.55)*k*1.5; a+=k*0.9; }
gl_FragColor=vec4(c, clamp(a,0.0,1.0)*uOp);
#include <colorspace_fragment>
}`;
// Çekirdek: ana ekrandaki gibi mikro parçacıklı küre. Nokta boyutu SABİT ve küçük (ANGLE'da >1-2 px nokta pahalı, şartname:
// "parçacıkları büyütme"); görünürlük yalnız parlaklık/opaklıkla. Hareket: yavaş nefes + bağımsız küçük salınım, iş varken iç burgu.
const ptsVS = `attribute float aPhase; attribute float aR; uniform float uTime; uniform float uLvl; uniform float uPR; uniform float uGrow; varying float vA;
void main(){ vec3 n=normalize(position); float t=uTime*(0.35+0.9*uLvl);
float sw=uLvl*0.35*sin(t*1.7+aPhase*6.28);                                     // iş varken iç burgu (çizgi/şerit yok)
float c=cos(sw), s=sin(sw); vec3 q=vec3(c*n.x-s*n.z, n.y, s*n.x+c*n.z);
float r=aR*(1.0+0.018*sin(uTime*0.9)+0.012*sin(uTime*2.3+aPhase*12.0)+0.03*uLvl*sin(t*3.1+aPhase*9.0));
vec4 mv=modelViewMatrix*vec4(q*r*uGrow,1.0);
float f=dot(normalize((modelViewMatrix*vec4(q,0.0)).xyz),vec3(0.0,0.0,1.0)); vA=(0.28+0.72*(f*0.5+0.5))*(0.55+0.45*aR/${CORE_R}.0);
gl_PointSize=uPR>1.6?2.0:1.0; gl_Position=projectionMatrix*mv; }`;
const ptsFS = `uniform vec3 uCol; uniform float uOp; varying float vA; void main(){ gl_FragColor=vec4(uCol*0.9, vA*uOp);
#include <colorspace_fragment>
}`;
// TEK ince çember + görev ilerlemesi: yarı saydam buz mavisi ışık saat 12'den saat yönünde dolar; ilerleme bilinmiyorsa
// çember üzerinde dolaşan yumuşak ışık (belirsiz). Yüzde/çubuk yok. uCol: tamamlanınca kısa süre yeşil.
const ringVS = `varying vec2 vP; void main(){ vP=position.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }`;
const ringFS = `uniform float uProg; uniform float uInd; uniform float uTime; uniform float uOn; uniform vec3 uCol; uniform vec3 uBase; varying vec2 vP;
void main(){ float a=fract(0.25-atan(vP.y,vP.x)/6.2831853);                    // 0 = saat 12, saat yönünde artar
float base=0.85; float fill=uOn*(1.0-uInd)*smoothstep(uProg+0.004,uProg-0.004,a);
float h=fract(a-uTime*0.22); float ind=uOn*uInd*(exp(-pow(min(h,1.0-h)*9.0,2.0))*0.9);
vec3 c=uBase*base*(1.0-0.6*max(fill,ind))+uCol*(fill*0.95+ind); gl_FragColor=vec4(c, clamp(0.55+fill*0.45+ind*0.45,0.0,1.0));
#include <colorspace_fragment>
}`;

function haloTex() {
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,.45)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(c);
}
function initGL() {
  const q = QUAL[S.quality] || QUAL.yuksek;
  try {
    renderer = new THREE.WebGLRenderer({ canvas: glc, antialias: q.aa, powerPreference: 'high-performance' });
  } catch (e) { webgl = false; renderer = null; return false; }
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, q.pr));
  renderer.setClearColor(HEX.bg, 1);
  scene = new THREE.Scene(); scene.fog = new THREE.Fog(HEX.bg, 1300, 3200);
  camP = new THREE.PerspectiveCamera(40, 1, 5, 6000); camO = new THREE.OrthographicCamera(-800, 800, 450, -450, -3000, 3000); cam = camP;
  controls = new OrbitControls(cam, glc); controls.enableDamping = true; controls.dampingFactor = 0.09; controls.minDistance = 250; controls.maxDistance = 2600;
  controls.addEventListener('change', () => { interactUntil = performance.now() + 1200; want(); });
  scene.add(new THREE.AmbientLight(0x5f7f96, 1.25)); const dl = new THREE.DirectionalLight(0xddffff, 1.6); dl.position.set(-300, 500, 900); scene.add(dl);
  const pl = new THREE.PointLight(0x99ffff, 1.2, 900); pl.position.set(0, 0, 160); scene.add(pl);
  if (S.quality === 'yuksek' || S.quality === 'orta') {              // kontrollü bloom: yalnız gerçekten parlak kısımlar (eşik yüksek)
    try {
      composer = new EffectComposer(renderer); renderPass = new RenderPass(scene, cam); composer.addPass(renderPass);
      // dar ve kontrollü: yüksek eşik, sıfır yarıçap, alt (geniş) katmanlar neredeyse kapalı → ekrana pus/bulanıklık yayılmaz
      bloom = new UnrealBloomPass(new THREE.Vector2(800, 450), S.quality === 'yuksek' ? 0.55 : 0.35, 0.0, 0.72); composer.addPass(bloom);
      bloom.compositeMaterial.uniforms.bloomFactors.value = [1.0, 0.55, 0.18, 0.0, 0.0];
      // efekt hattında temizleme rengi doğrusal hedefe sRGB bileşenleriyle yazılıyor (ölçüldü: #04080E → #223242); dengele
      renderer.setClearColor(new THREE.Color(HEX.bg).convertSRGBToLinear(), 1);
      composer.addPass(new OutputPass());
    } catch (e) { composer = null; }
  }
  return true;
}
function buildWorld() {
  layout();
  if (webgl && !renderer && S.quality !== '2d') initGL();
  if (!renderer) { webgl = false; glc.hidden = true; c2d.hidden = false; $('#c-view').disabled = true; buildLabels(); fit(); want(); return; }
  const q = QUAL[S.quality] || QUAL.yuksek; const HT = haloTex();
  // --- çekirdek: ana ekrandaki mikro parçacık küre + TEK ince çember (görev ilerlemesi yalnız burada). Metalik halka/bölme/bant YOK.
  coreGroup = new THREE.Group(); scene.add(coreGroup);
  const N = q.parts, pos = new Float32Array(N * 3), ph = new Float32Array(N), rad = new Float32Array(N), rr0 = rng(97);
  for (let i = 0; i < N; i++) {                      // rastgele yönler, yoğunluk dış kabukta (ana ekran küresinin hissi)
    const u = rr0() * 2 - 1, th = rr0() * Math.PI * 2, s = Math.sqrt(1 - u * u);
    pos.set([Math.cos(th) * s, u, Math.sin(th) * s], i * 3); ph[i] = rr0(); rad[i] = CORE_R * (0.55 + 0.45 * Math.pow(rr0(), 0.35));
  }
  const sg = new THREE.BufferGeometry(); sg.setAttribute('position', new THREE.BufferAttribute(pos, 3)); sg.setAttribute('aPhase', new THREE.BufferAttribute(ph, 1)); sg.setAttribute('aR', new THREE.BufferAttribute(rad, 1));
  sg.boundingSphere = new THREE.Sphere(new THREE.Vector3(), CORE_R * 1.2);
  sphere = new THREE.Points(sg, new THREE.ShaderMaterial({ vertexShader: ptsVS, fragmentShader: ptsFS, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    uniforms: { uTime: { value: 0 }, uLvl: { value: 0 }, uPR: { value: renderer.getPixelRatio() }, uGrow: { value: 1 }, uOp: { value: 0.42 }, uCol: { value: new THREE.Color(HEX.active) } } }));
  scene.add(sphere);
  ringMesh = new THREE.Mesh(new THREE.RingGeometry(RING_R - 1.1, RING_R + 1.1, 256), new THREE.ShaderMaterial({ vertexShader: ringVS, fragmentShader: ringFS, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    uniforms: { uProg: { value: 0 }, uInd: { value: 0 }, uTime: { value: 0 }, uOn: { value: 0 }, uCol: { value: new THREE.Color(HEX.ice) }, uBase: { value: new THREE.Color(0x99FFFF) } } }));
  coreGroup.add(ringMesh);
  const coreHit = new THREE.Mesh(new THREE.CircleGeometry(RING_R + 10, 48), new THREE.MeshBasicMaterial({ visible: false }));
  coreHit.userData = { kind: 'core' }; coreGroup.add(coreHit); pick.push(coreHit);
  // --- ajanlar: organik hücreler (parlak çekirdek + yumuşak hale + kılcal damar uzantıları); kutu/metal düğüm yok
  const mg = new THREE.SphereGeometry(8.5, 20, 14);
  for (const d of S.yapi.departments) {
    const id = d.yonetici;
    const mesh = new THREE.Mesh(mg, new THREE.MeshStandardMaterial({ color: HEX.idle, metalness: 0.0, roughness: 0.55, emissive: HEX.idle, emissiveIntensity: 0.35 }));
    mesh.position.copy(POS[id]); mesh.userData = { kind: 'ag', id }; scene.add(mesh); mgrMeshes[id] = mesh; pick.push(mesh);
  }
  const specs = S.yapi.agents.filter((a) => a.rol === 'uzman');
  specMesh = new THREE.InstancedMesh(new THREE.SphereGeometry(5, 14, 10), new THREE.MeshStandardMaterial({ color: 0xffffff, metalness: 0.0, roughness: 0.6 }), specs.length);
  const mtx = new THREE.Matrix4();
  specs.forEach((a, i) => { mtx.makeTranslation(POS[a.id].x, POS[a.id].y, POS[a.id].z); specMesh.setMatrixAt(i, mtx); specMesh.setColorAt(i, new THREE.Color(HEX.idle)); specIdx[a.id] = i; });
  specMesh.userData = { kind: 'spec', ids: specs.map((a) => a.id) }; scene.add(specMesh); pick.push(specMesh);
  const hitGeoM = new THREE.SphereGeometry(32, 8, 6), hitGeoS = new THREE.SphereGeometry(22, 8, 6), hitMat = new THREE.MeshBasicMaterial({ visible: false });
  for (const a of S.yapi.agents) {           // kolay tıklama: düğümden büyük, görünmez yakalama küresi
    if (a.id === 'core') continue;
    const hm = new THREE.Mesh(a.rol === 'yonetici' ? hitGeoM : hitGeoS, hitMat); hm.position.copy(POS[a.id]); hm.userData = { kind: 'ag', id: a.id };
    scene.add(hm); pick.push(hm);
  }
  for (const a of S.yapi.agents) {
    if (a.id === 'core') continue;
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: HT, color: HEX.idle, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false }));
    const s = a.rol === 'yonetici' ? 78 : 42; sp.scale.set(s, s, 1); sp.position.copy(POS[a.id]); sp.userData.base = s; scene.add(sp); halos[a.id] = sp;
  }
  // --- damarlar: her biri GERÇEK bir kanal (kayit.CHANNELS)
  for (const ch of S.yapi.channels) {
    const curve = curveFor(ch), rad = ch.tur === 'ana' ? 3.4 : ch.tur === 'capraz' ? 2.0 : 1.5;
    const geo = new THREE.TubeGeometry(curve, ch.tur === 'dal' ? 48 : 96, rad, q.parts > 2000 ? 8 : 5, false);
    const seed = Math.random() * 6, taperV = ch.tur === 'ana' ? 0.45 : 0.55;
    const mat = new THREE.ShaderMaterial({ vertexShader: veinVS, fragmentShader: veinFS, transparent: true, depthWrite: false,
      uniforms: { uRad: { value: rad }, uSeed: { value: seed }, uTaper: { value: taperV }, uBase: { value: new THREE.Color(0x0f4a52) },
        uCol: { value: new THREE.Color(HEX.active) }, uOn: { value: 0 }, uOp: { value: 0.85 }, uSel: { value: 0 } } });
    const mesh = new THREE.Mesh(geo, mat); mesh.renderOrder = 1; scene.add(mesh);
    const crad = rad * 0.46;                                         // iç, ışık taşıyan damar
    const cgeo = new THREE.TubeGeometry(curve, ch.tur === 'dal' ? 64 : 128, crad, q.parts > 2000 ? 6 : 4, false);
    const cmat = new THREE.ShaderMaterial({ vertexShader: veinVS, fragmentShader: coreFS, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uRad: { value: crad }, uSeed: { value: seed }, uTaper: { value: taperV }, uCol: { value: new THREE.Color(HEX.active) }, uOn: { value: 0 },
        uOp: { value: 1 }, uTime: { value: 0 }, uPk: { value: [0, 1, 2, 3].map(() => new THREE.Vector4(-9, 0, 1, 0)) },
        uPc: { value: [0, 1, 2, 3].map(() => new THREE.Color(HEX.active)) } } });
    const cmesh = new THREE.Mesh(cgeo, cmat); cmesh.renderOrder = 2; scene.add(cmesh);
    const hit = new THREE.Mesh(new THREE.TubeGeometry(curve, 24, rad * 4 + 4, 4, false), new THREE.MeshBasicMaterial({ visible: false }));
    hit.userData = { kind: 'ch', id: ch.id }; scene.add(hit); pick.push(hit);
    veins[ch.id] = { ch, curve, mesh, mat, cmat, packs: [], on: 0, onT: 0, col: new THREE.Color(HEX.active), colT: new THREE.Color(HEX.active) };
  }
  // --- ince kılcal damarlar: her hücreden dışarı uzanan, hareketsiz ve soluk uzantılar (yalnız doku; ışık TAŞIMAZ, aktif görünmez).
  // Tek LineSegments = tek çizim çağrısı.
  const cap = [], rc = rng(4242);
  const twig = (from, dir, len, depth) => {
    let p = from.clone(), d = dir.clone().normalize(); const n = 7;
    for (let i = 0; i < n; i++) {
      d.add(new THREE.Vector3((rc() - 0.5) * 0.55, (rc() - 0.5) * 0.55, (rc() - 0.5) * 0.4)).normalize();
      const q = p.clone().add(d.clone().multiplyScalar(len / n)); cap.push(p.x, p.y, p.z, q.x, q.y, q.z); p = q;
      if (depth < 2 && i === 3 && rc() < 0.7) twig(p, d.clone().add(new THREE.Vector3((rc() - 0.5) * 1.6, (rc() - 0.5) * 1.6, 0)), len * 0.55, depth + 1);
    }
  };
  for (const a of S.yapi.agents) {
    if (a.id === 'core') continue;
    const P0 = POS[a.id], out = P0.clone().setZ(0).normalize(), k = a.rol === 'yonetici' ? 5 : 3;
    for (let i = 0; i < k; i++) {
      const ang = (i / k) * Math.PI * 2 + rc() * 1.2, dir = new THREE.Vector3(Math.cos(ang), Math.sin(ang), (rc() - 0.5) * 0.6).add(out.clone().multiplyScalar(0.8));
      twig(P0, dir, (a.rol === 'yonetici' ? 70 : 46) * (0.7 + rc() * 0.6), 0);
    }
  }
  for (let i = 0; i < 26; i++) {                     // çekirdeğin çevresinde ince saçaklar (çemberin dışından)
    const ang = rc() * Math.PI * 2, d = new THREE.Vector3(Math.cos(ang), Math.sin(ang), (rc() - 0.5) * 0.5);
    twig(d.clone().multiplyScalar(RING_R + 8), d, 40 + rc() * 50, 1);
  }
  const cg = new THREE.BufferGeometry(); cg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(cap), 3));
  capLines = new THREE.LineSegments(cg, new THREE.LineBasicMaterial({ color: 0x2fa8b0, transparent: true, opacity: 0.22, blending: THREE.AdditiveBlending, depthWrite: false }));
  scene.add(capLines);
  const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(64 * 3), 3));
  pg.setAttribute('color', new THREE.BufferAttribute(new Float32Array(64 * 3), 3)); pg.setDrawRange(0, 0);
  packetPts = new THREE.Points(pg, new THREE.PointsMaterial({ size: 34, map: HT, vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, sizeAttenuation: true }));
  scene.add(packetPts);
  buildLabels(); resize(); fit(); refreshVisual(); want();
}

// ------------------------------------------------------------------ etiketler (DOM)
const labels = {};
function buildLabels() {
  const box = $('#labels'); box.innerHTML = '';
  for (const d of S.yapi.departments) {
    const ag = S.yapi.agents.find((a) => a.id === d.yonetici);
    const dn = DEPT_AD[d.id] || d.ad;
    const el = document.createElement('div'); el.className = 'lbl dept'; el.textContent = dn; box.appendChild(el); labels['d:' + d.id] = el;
    el.title = `${dn} — yönetici: ${ag.ad}`; el.onclick = () => selectAgent(d.yonetici);
    const o = document.createElement('option'); o.value = d.id; o.textContent = dn; $('#c-dept').appendChild(o);
  }
  for (const a of S.yapi.agents) {
    if (a.id === 'core') continue;
    const el = document.createElement('div'); el.className = 'lbl ag'; el.textContent = KISA[a.id] || String(a.no).padStart(2, '0'); box.appendChild(el); labels[a.id] = el;
    el.title = `#${a.no} ${a.ad}`; el.onclick = () => selectAgent(a.id);
  }
  const c = document.createElement('div'); c.className = 'lbl dept core'; c.textContent = 'J.A.R.V.I.S.'; box.appendChild(c); labels.core = c;
  for (const el of Object.values(labels)) { el._w = el.offsetWidth; el._h = el.offsetHeight; }   // boyut bir kez ölçülür (yazı değişmez)
}
const v3 = new THREE.Vector3();
// Yazı yerleşimi + çakışma ayıklama: önce çekirdek, sonra bölümler, sonra çalışan/seçili/üzerine gelinen ajanlar, en son boştakiler.
// Bölüm/çekirdek yazısı çakışırsa boş yere kaydırılır; ajan numarası çakışırsa gizlenir (üzerine gelince/tıklayınca görünür).
function labelPri(k, st) {
  if (k === 'core') return 4;
  if (k.startsWith('d:')) return 3;
  return (['active', 'retrying', 'approval', 'error'].includes(st.agents[k]?.status) || S.sel === k || S.hover === k) ? 2 : 1;
}
function placeLabels(project) {
  const w = stage.clientWidth, h = stage.clientHeight, st = vis(), items = [];
  for (const [k, el] of Object.entries(labels)) {
    let p;
    if (k === 'core') p = new THREE.Vector3(0, -RING_R - 22, 0);
    else if (k.startsWith('d:')) {            // bölüm adı yöneticinin ÇEKİRDEĞE bakan tarafında (uzmanlar dış tarafta)
      const m = POS[S.yapi.departments.find((x) => x.id === k.slice(2)).yonetici];
      p = m.clone().add(new THREE.Vector3(-m.x, -m.y, 0).normalize().multiplyScalar(46));
    } else p = POS[k].clone().add(new THREE.Vector3(0, ROLE[k] === 'yonetici' ? -22 : -15, 0));
    const [x, y, ok] = project(p, w, h);
    if (!k.startsWith('d:') && k !== 'core') {
      const s = STATUS[st.agents[k]?.status] || 'idle';
      el.className = 'lbl ag' + ({ active: ' act', err: ' err', appr: ' apr', done: ' don' }[s] || '') + (fadedOf(k) ? ' faded' : '') + (S.sel === k ? ' sel' : '');
    } else if (k.startsWith('d:')) el.classList.toggle('faded', !!S.dept && S.dept !== k.slice(2));
    if (!el._w) { el.style.display = ''; el._w = el.offsetWidth; el._h = el.offsetHeight; }
    items.push({ k, el, x, y, ok, pri: labelPri(k, st) });
  }
  items.sort((a, b) => b.pri - a.pri);
  const placed = [], over = (r) => placed.some((q) => r.x < q.x + q.w && r.x + r.w > q.x && r.y < q.y + q.h && r.y + r.h > q.y);
  for (const it of items) {
    if (!it.ok) { it.el.style.display = 'none'; continue; }
    const W = it.el._w + 6, H = it.el._h + 2;
    let r = { x: it.x - W / 2, y: it.y - H / 2, w: W, h: H }, y = it.y;
    let x = it.x;
    if (over(r)) {
      if (it.pri < 2) { it.el.style.display = 'none'; continue; }
      let moved = false;                    // bölüm/çekirdek: dikey kaydır; çalışan/seçili ajan numarası: yakına (her yöne) kaydır
      const lim = it.pri >= 3 ? 96 : 40, dirs = it.pri >= 3 ? [[0, 1], [0, -1]] : [[0, 1], [0, -1], [1, 0], [-1, 0], [1, 1], [-1, 1], [1, -1], [-1, -1]];
      for (let d = 6; d <= lim && !moved; d += 6) {
        for (const [dx, dy] of dirs) {
          const r2 = { ...r, x: r.x + dx * d, y: r.y + dy * d };
          if (!over(r2)) { r = r2; x = it.x + dx * d; y = it.y + dy * d; moved = true; break; }
        }
      }
      if (!moved && it.pri < 3) { it.el.style.display = 'none'; continue; }
    }
    placed.push(r);
    it.el.style.display = ''; it.el.style.left = x + 'px'; it.el.style.top = y + 'px';
  }
}
function selectAgent(id) { S.sel = id; S.selCh = null; showTab('ajan'); showDetail(id); refreshVisual(); }
const proj3 = (p, w, h) => { v3.copy(p); if (cam === camO) v3.z = 0; v3.project(cam); return [(v3.x * 0.5 + 0.5) * w, (-v3.y * 0.5 + 0.5) * h, v3.z < 1 && v3.z > -1]; };

// ------------------------------------------------------------------ görsel durum ← olaylar
function fadedOf(id) {
  const st = vis(); const s = st.agents[id]?.status || 'idle';
  if (S.dept && DEPT_OF[id] !== S.dept && id !== 'core') return true;
  return S.dim && (s === 'idle' || s === 'waiting');
}
// Çalışan ajana giden yol: Core → yönetici → uzman (görevin atandığı kanal). Ajan çalıştığı sürece yanık kalır.
const LIT_COL = { active: HEX.active, retrying: HEX.active, approval: HEX.appr, error: HEX.err };
const LIT_RANK = { [HEX.err]: 1, [HEX.appr]: 2, [HEX.active]: 3 };
function litChannels() {
  const st = vis(), out = new Map();
  for (const [id, a] of Object.entries(st.agents)) {
    const c = LIT_COL[a.status];
    if (c == null || !MGR[id]) continue;
    for (let cur = id; MGR[cur]; cur = MGR[cur]) {
      const ch = [cur, MGR[cur]].sort().join('~');
      if (!out.has(ch) || LIT_RANK[c] > LIT_RANK[out.get(ch)]) out.set(ch, c);
    }
  }
  return out;
}
// Aktif görev bağlantıları: (a) çalışan/onay bekleyen/hatalı ajanın atama yolu (durum renginde) + (b) çalışan her görevin GERÇEKTEN
// kullandığı kanallar (st.taskCh: kanal → görev kümesi). Bir kanal onu kullanan bütün görevler bitene kadar yanık kalır.
function activeChannels() {
  const st = vis(), out = litChannels();
  for (const [ch, set] of st.taskCh || []) if (set.size && !out.has(ch)) out.set(ch, HEX.active);
  return out;
}
function chActive(ch) { return activeChannels().has(ch.id); }
const AV = {};                                   // ajan görsel durumu: mevcut → hedef renk (yumuşak geçiş)
let transUntil = 0;
function agentTarget(id) {
  const st = vis(), s = STATUS[st.agents[id]?.status] || 'idle', faded = fadedOf(id);
  const c = new THREE.Color(HEX[s]); if (faded) c.multiplyScalar(0.35);
  return { c, emi: s === 'idle' ? 0.10 : s === 'active' ? 0.75 : 0.5, halo: faded ? 0.08 : s === 'idle' ? 0.16 : s === 'active' ? 0.85 : 0.6, s };
}
function refreshVisual() {
  if (!S.yapi) return;
  if (renderer) {
    for (const id of Object.keys(halos)) {
      const t = agentTarget(id);
      AV[id] ??= { c: t.c.clone(), emi: t.emi, halo: t.halo };
      Object.assign(AV[id], { tc: t.c, temi: t.emi, thalo: t.halo, s: t.s });
    }
    const lit = activeChannels();
    for (const v of Object.values(veins)) {
      const lc = lit.get(v.ch.id), act = lc != null;
      v.onT = act ? 1 : 0;
      if (act) v.colT.setHex(lc);
      v.faded = (S.dept && !(DEPT_OF[v.ch.a] === S.dept || DEPT_OF[v.ch.b] === S.dept)) || (S.dim && !act && !v.packs.length);
      v.mat.uniforms.uSel.value = S.selCh === v.ch.id ? 1 : 0;
    }
    transUntil = performance.now() + 900;
  }
  want();
}
// her karede: renk/ışık hedefe yumuşakça yaklaşır; çalışan ajan düzenli nabız atar
function applyVisual(now, dt) {
  const k = Math.min(1, dt * 5), pulse = S.animPaused ? 0 : Math.sin(animTime * 3.4);
  for (const [id, a] of Object.entries(AV)) {
    a.c.lerp(a.tc, k); a.emi += (a.temi - a.emi) * k; a.halo += (a.thalo - a.halo) * k;
    const beat = a.s === 'active' ? 0.5 + 0.5 * pulse : 0;
    const mesh = mgrMeshes[id];
    if (mesh) {
      mesh.material.color.copy(a.c); mesh.material.emissive.copy(a.c); mesh.material.emissiveIntensity = a.emi + 0.35 * beat;
      mesh.material.transparent = true; mesh.material.opacity = fadedOf(id) ? 0.3 : 1;
    }
    if (specIdx[id] != null) { const c = a.c.clone().multiplyScalar(1 + 0.45 * beat); specMesh.setColorAt(specIdx[id], c); }
    const sp = halos[id]; sp.material.color.copy(a.c); sp.material.opacity = a.halo * (1 + 0.25 * beat);
  }
  if (specMesh?.instanceColor) specMesh.instanceColor.needsUpdate = true;
  for (const v of Object.values(veins)) {
    v.on += (v.onT - v.on) * Math.min(1, dt * 4); v.col.lerp(v.colT, k);
    v.mat.uniforms.uOn.value = v.on; v.mat.uniforms.uCol.value.copy(v.col); v.mat.uniforms.uOp.value = v.faded ? 0.25 : 0.85;
    v.cmat.uniforms.uOn.value = v.on; v.cmat.uniforms.uCol.value.copy(v.col); v.cmat.uniforms.uOp.value = v.faded ? 0.35 : 1;
    v.cmat.uniforms.uTime.value = animTime;
  }
}
function flash(id, color, amp = 1) { if (!S.animPaused) { flashes.push({ id, color, t0: performance.now(), amp }); want(); } }
let lastPacketAt = 0;
function sendPacket(a, b, color) {
  const id = [a, b].sort().join('~'); const v = veins[id] || vein2d[id];
  if (!v) return;
  const now = performance.now(), start = Math.max(now, lastPacketAt + 260); lastPacketAt = start;
  const fwd = v.ch.a === a, len = v.curve.getLength ? v.curve.getLength() : 500;
  const p = { v, start, dur: Math.max(650, Math.min(1500, len * 1.9)), fwd, color: new THREE.Color(color) };   // sabit hızda akar
  packets.push(p); v.packs.push(p); if (packets.length > 60) { const old = packets.shift(); old.v.packs.splice(old.v.packs.indexOf(old), 1); }
  want();
}

// ------------------------------------------------------------------ çekirdek çemberi: görev ilerlemesi (yalnız burada; yüzde yok)
// Toplu ilerleme: aynı iş grubu boyunca biten görev "tam" sayılır; biri bitince diğerlerinin ışığı geri gitmez.
// İlerleme gerçek değilse (0 bildiren görevler) dolma yerine çember üzerinde dolaşan belirsiz ışık gösterilir.
const ring = { on: 0, onT: 0, prog: 0, progT: 0, ind: 0, indT: 0, group: new Map(), greenUntil: 0, col: new THREE.Color(HEX.ice) };
let coreLvl = 0, introUntil = 0, introT0 = 0, introEnd = null;
const ACTIVE_T = ['kuyrukta', 'calisiyor', 'bekliyor', 'duraklatildi'];
function ringSync() {
  if (S.mode !== 'gercek' || S.replay) { ring.group.clear(); ring.onT = 0; return; }
  const act = (S.real.tasks || []).filter((t) => ACTIVE_T.includes(t.state));
  for (const t of act) { const g = ring.group.get(t.id) || { p: 0, known: false }; const p = +t.progress || 0; g.p = Math.max(g.p, p); g.known = g.known || p > 0; g.done = false; ring.group.set(t.id, g); }
  for (const [id, g] of ring.group) if (!act.some((t) => t.id === id)) { g.done = true; g.p = 1; g.ok = (S.real.hist || []).find((x) => x.id === id)?.state === 'tamamlandi'; }
  if (!act.length) {
    if (ring.group.size) {                          // grup bitti: çember tamamlanır, başarılıysa kısa yeşil + kristal çing
      const ok = [...ring.group.values()].some((g) => g.ok);
      ring.group.clear(); ring.progT = 1; ring.indT = 0;
      if (ok) { ring.greenUntil = performance.now() + 1300; chime(); }
      setTimeout(() => { if (!ring.group.size) { ring.onT = 0; want(); } }, ok ? 1500 : 500);
    } else ring.onT = 0;
    want(); return;
  }
  const gs = [...ring.group.values()], known = gs.filter((g) => g.known || g.done);
  ring.onT = 1; ring.indT = known.length ? 0 : 1;
  ring.progT = known.length ? gs.reduce((s, g) => s + (g.known || g.done ? g.p : 0), 0) / gs.length : 0;
  want();
}
function updateRing(now, dt) {
  const k = Math.min(1, dt * 3);
  ring.on += (ring.onT - ring.on) * k; ring.ind += (ring.indT - ring.ind) * k;
  ring.prog += (Math.max(ring.prog, ring.progT) - ring.prog) * Math.min(1, dt * 2);   // grup içinde geri gitmez
  if (ring.on < 0.01 && ring.onT === 0) ring.prog = 0;
  ring.col.lerp(new THREE.Color(now < ring.greenUntil ? HEX.done : HEX.ice), Math.min(1, dt * 6));
  const u = ringMesh.material.uniforms;
  u.uOn.value = ring.on; u.uInd.value = ring.ind; u.uProg.value = ring.prog; u.uTime.value = animTime; u.uCol.value.copy(ring.col);
}
let actx = null;
function chime() {                                  // kısa kristal "çing" (sentez; telifli ses yok)
  if (document.hidden) return;
  try {
    actx = actx || new AudioContext(); const t = actx.currentTime, g = actx.createGain(); g.connect(actx.destination);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.12, t + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + 1.6);
    for (const [f, a] of [[2093, 1], [3136, 0.5], [4186, 0.28]]) { const o = actx.createOscillator(), h = actx.createGain(); o.type = 'sine'; o.frequency.value = f; h.gain.value = a; o.connect(h); h.connect(g); o.start(t); o.stop(t + 1.7); }
  } catch { /* ses yoksa sessiz */ }
}
// ------------------------------------------------------------------ giriş: ana ekrandan çift tıkla → kamera çekirdeğin İÇİNDEN geri çekilir, ağ belirir
function startIntro() {
  if (!renderer || cam !== camP) return;
  fit(); introEnd = camP.position.clone(); introT0 = performance.now(); introUntil = introT0 + 1150;
  controls.enabled = false; document.body.classList.remove('giris'); void document.body.offsetWidth; document.body.classList.add('giris');
  updateIntro(introT0); want();
}
function updateIntro(now) {
  if (!introEnd) return;
  const t = Math.min(1, (now - introT0) / (introUntil - introT0)), e = 1 - Math.pow(1 - t, 3), tg = controls.target;
  camP.position.copy(tg).add(introEnd.clone().sub(tg).multiplyScalar(0.06 + 0.94 * e)); camP.lookAt(tg);
  sphere.material.uniforms.uOp.value = 0.42 * Math.min(1, 0.35 + t);
  if (t >= 1) { introEnd = null; controls.enabled = true; sphere.material.uniforms.uOp.value = 0.42; }
}
// ------------------------------------------------------------------ çekirdeğe tıkla: görev ayrıntıları + duraklat / devam / iptal (yüzde yok)
function tasksHTML() {
  const act = (S.real.tasks || []).filter((t) => ACTIVE_T.includes(t.state));
  const rows = act.map((t) => {
    const run = t.steps.filter((s) => ['calisiyor', 'onay', 'kota'].includes(s.state)).map((s) => esc(s.title)).join(' · ');
    const done = t.steps.filter((s) => s.state === 'bitti').length;
    return `<div class="tk"><b>${esc(t.title)}</b><div class="muted">${esc(t.state)}${t.paused_reason ? ' (' + esc(t.paused_reason) + ')' : ''} · ${done}/${t.steps.length} aşama bitti</div>
      ${run ? `<div class="note">Şu an: ${run}</div>` : ''}
      <div class="row ctl"><button data-p="${t.id}">Duraklat</button><button data-r="${t.id}">Devam</button><button data-c="${t.id}">İptal</button></div></div>`;
  }).join('');
  return `<button class="x" id="dx">✕</button><h3>JARVIS Çekirdeği</h3><div class="muted">Görev ilerlemesi yalnız çekirdeğin çemberinde gösterilir.</div>
    <div class="h">Çalışan görevler</div>${rows || '<div class="muted">Şu an çalışan görev yok.</div>'}
    <div class="row ctl" style="margin-top:10px"><button id="tk-all">Hepsini durdur</button><button id="tk-es" class="danger">ACİL DURDUR</button></div>`;
}
function showTasks() {
  const d = $('#detail'); d.hidden = false; d.dataset.id = ''; d.dataset.ch = ''; d.dataset.core = '1'; d.innerHTML = tasksHTML();
  $('#dx').onclick = () => { d.hidden = true; d.dataset.core = ''; };
  d.querySelectorAll('[data-p]').forEach((b) => { b.onclick = () => cmd('pause', { task_id: b.dataset.p }); });
  d.querySelectorAll('[data-r]').forEach((b) => { b.onclick = () => cmd('resume', { task_id: b.dataset.r }); });
  d.querySelectorAll('[data-c]').forEach((b) => { b.onclick = () => cmd('cancel', { task_id: b.dataset.c }); });
  $('#tk-all').onclick = () => cmd('pause_all');
  $('#tk-es').onclick = () => { if (confirm('Tüm görevler iptal edilecek ve bekleyen onaylar kapatılacak. Acil durdurma yapılsın mı?')) cmd('estop'); };
}

// ------------------------------------------------------------------ çizim döngüsü (olay güdümlü; boşta DURUR)
let raf = 0, last = 0, interactUntil = 0, animTime = 0, frames = 0, fpsT = performance.now();
function want() { if (!raf && !document.hidden) raf = requestAnimationFrame(frame); }
function animating(now) {
  const st = vis();
  const live = !S.animPaused && (packets.length || flashes.length || Object.values(st.agents).some((a) => ['active', 'retrying'].includes(a.status)));
  return live || now < interactUntil || now < transUntil || (!S.animPaused && now < coreFlashUntil) || now < introUntil || ring.on > 0.01
    || (!S.animPaused && !document.hidden);         // çekirdek boşta da yavaşça nefes alır (düşük kare hızında)
}
function idleNow(now) {
  const st = vis();
  return !packets.length && !flashes.length && now >= interactUntil && now >= transUntil && now >= introUntil && now >= coreFlashUntil
    && ring.on < 0.01 && !Object.values(st.agents).some((a) => ['active', 'retrying'].includes(a.status));
}
function frame(now) {
  raf = 0;
  const cap = idleNow(now) ? 1000 / 24 : 1000 / (QUAL[S.quality] || QUAL.dusuk).fps;   // boşta 24 kare/sn yeter (yavaş nefes)
  if (now - last < cap - 2) { want(); return; }
  const dt = Math.min(0.1, (now - last) / 1000 || 0.016); last = now;
  if (!S.animPaused) animTime += dt;
  frames++; if (now - fpsT > 1000) { S.fps = Math.round(frames * 1000 / (now - fpsT)); frames = 0; fpsT = now; }
  update(now, dt);
  if (renderer) { controls.update(); renderScene(); placeLabels(proj3); } else draw2d(now);
  if (animating(now)) want();
}
function update(now, dt) {
  const st = vis();
  const nAct = Object.values(st.agents).filter((a) => ['active', 'retrying'].includes(a.status)).length;
  // paketler: veri aktarımı kaynaktan hedefe ilerleyen ışık
  for (let i = packets.length - 1; i >= 0; i--) { const p = packets[i]; if (!S.animPaused && now - p.start > p.dur) { packets.splice(i, 1); p.v.packs.splice(p.v.packs.indexOf(p), 1); } }
  for (let i = flashes.length - 1; i >= 0; i--) if (now - flashes[i].t0 > 650) flashes.splice(i, 1);
  if (!renderer) return;
  coreGroup.quaternion.copy(cam.quaternion);
  const coreBusy = !S.animPaused && now < coreFlashUntil;
  if (!S.animPaused) sphere.rotation.y += dt * (coreBusy ? 0.5 : nAct ? 0.22 : 0.06);   // bekleme: yavaş dönüş
  const lvlT = Math.max(Math.min(1, nAct / 4), coreBusy ? 0.9 : 0); coreLvl += (lvlT - coreLvl) * Math.min(1, dt * 2.5);   // yumuşak geçiş
  sphere.material.uniforms.uTime.value = animTime; sphere.material.uniforms.uLvl.value = coreLvl;
  updateRing(now, dt); updateIntro(now);
  applyVisual(now, dt);
  const parr = packetPts.geometry.attributes.position.array, carr = packetPts.geometry.attributes.color.array; let k = 0;
  for (const v of Object.values(veins)) {
    for (let j = 0; j < 4; j++) {
      const p = v.packs[j];
      if (!p || now < p.start) { v.cmat.uniforms.uPk.value[j].set(-9, 0, 1, 0); continue; }
      const t = Math.min(1, (now - p.start) / p.dur), u = p.fwd ? t : 1 - t;
      const fade = Math.min(1, t * 8) * Math.min(1, (1 - t) * 6);          // baş/son yumuşak; yön: fwd → uv artar
      v.cmat.uniforms.uPk.value[j].set(u, 1.15 * fade, p.fwd ? 1 : -1, 0); v.cmat.uniforms.uPc.value[j].copy(p.color);
      if (k < 64) { const q = v.curve.getPointAt(u); parr.set([q.x, q.y, cam === camO ? 0 : q.z], k * 3);
        const w = 0.55 * fade; carr.set([p.color.r * (1 - w) + w, p.color.g * (1 - w) + w, p.color.b * (1 - w) + w], k * 3); k++; }
    }
  }
  packetPts.geometry.setDrawRange(0, k); packetPts.geometry.attributes.position.needsUpdate = true; packetPts.geometry.attributes.color.needsUpdate = true;
  for (const [id, sp] of Object.entries(halos)) {
    const s = st.agents[id]?.status; let sc = sp.userData.base;
    if (!S.animPaused && (s === 'active' || s === 'retrying')) sc *= 1 + 0.14 * Math.sin(animTime * 3.4);
    const f = flashes.find((x) => x.id === id); if (f) { const t = (now - f.t0) / 650; sc *= 1 + f.amp * 0.6 * Math.sin(t * Math.PI); }
    sp.scale.set(sc, sc, 1);
  }
}

// ------------------------------------------------------------------ 2D çizim (WebGL yoksa / düşük donanım)
const vein2d = {};
let img2d = null, view2d = { s: 1, x: 0, y: 0 };
function draw2d(now) {
  if (!S.yapi) return;
  const st = vis(), dpr = Math.min(devicePixelRatio || 1, 1.5), w = stage.clientWidth, h = stage.clientHeight;
  if (c2d.width !== w * dpr) { c2d.width = w * dpr; c2d.height = h * dpr; }
  const g = c2d.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.fillStyle = CSS.bg || '#04080E'; g.fillStyle = '#04080E'; g.fillRect(0, 0, w, h);
  const s = Math.min(w / 1650, h / 1150) * view2d.s, ox = w / 2 + view2d.x, oy = h / 2 + view2d.y, P = (p) => [ox + p.x * s, oy - p.y * s];
  if (!Object.keys(vein2d).length) for (const ch of S.yapi.channels) vein2d[ch.id] = { ch, curve: curveFor(ch), packs: [], pts: null };
  const lit2 = activeChannels();
  for (const v of Object.values(vein2d)) {
    v.pts = v.pts || v.curve.getPoints(32);
    const lc = lit2.get(v.ch.id), act = lc != null; g.beginPath(); v.pts.forEach((p, i) => { const [x, y] = P(p); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.strokeStyle = act ? '#' + new THREE.Color(lc).getHexString() : '#2a6a72'; g.globalAlpha = (S.dim && !act) || (S.dept && DEPT_OF[v.ch.a] !== S.dept && DEPT_OF[v.ch.b] !== S.dept) ? 0.25 : 0.75;
    g.lineWidth = (v.ch.tur === 'ana' ? 3 : v.ch.tur === 'capraz' ? 2 : 1.3) * Math.max(0.6, s); g.stroke(); g.globalAlpha = 1;
    for (const p of v.packs) { if (now < p.start) continue; const t = Math.min(1, (now - p.start) / p.dur), q = v.curve.getPointAt(p.fwd ? t : 1 - t), [x, y] = P(q);
      g.fillStyle = '#' + p.color.getHexString(); g.shadowColor = g.fillStyle; g.shadowBlur = 14; g.beginPath(); g.arc(x, y, 4, 0, 7); g.fill(); g.shadowBlur = 0; }
  }
  const [cx, cy] = P(POS.core);                    // 2D: çekirdek = küçük noktalardan küre + TEK ince çember (görsel yok)
  if (!img2d) { const r0 = rng(97); img2d = Array.from({ length: 900 }, () => { const u = r0() * 2 - 1, th = r0() * 6.283, q = Math.sqrt(1 - u * u), rr = 0.55 + 0.45 * Math.pow(r0(), 0.35); return [Math.cos(th) * q * rr, u * rr, Math.sin(th) * q * rr]; }); }
  const R = CORE_R * s, rot = animTime * 0.06, cr = Math.cos(rot), sr = Math.sin(rot);
  g.fillStyle = CSS.active;
  for (const [x, y, z] of img2d) { const X = x * cr - z * sr, Z = x * sr + z * cr; g.globalAlpha = 0.25 + 0.55 * (Z * 0.5 + 0.5); g.fillRect(cx + X * R, cy - y * R, 1, 1); }
  g.globalAlpha = 0.5; g.strokeStyle = '#99FFFF'; g.lineWidth = 1.2; g.beginPath(); g.arc(cx, cy, RING_R * s, 0, 7); g.stroke();
  if (ring.onT || ring.on > 0.01) { g.globalAlpha = 0.9; g.strokeStyle = now < ring.greenUntil ? CSS.done : '#DDFFFF'; g.lineWidth = 2; g.beginPath();
    if (ring.indT) { const a0 = -Math.PI / 2 + animTime * 1.4; g.arc(cx, cy, RING_R * s, a0, a0 + 0.7); } else g.arc(cx, cy, RING_R * s, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.max(ring.progT, 0.001)); g.stroke(); }
  g.globalAlpha = 1;
  for (const a of S.yapi.agents) {
    if (a.id === 'core') continue;
    const [x, y] = P(POS[a.id]), r = (a.rol === 'yonetici' ? 16 : 7) * Math.max(0.7, s * 1.2), col = CSS[STATUS[st.agents[a.id]?.status] || 'idle'];
    g.globalAlpha = fadedOf(a.id) ? 0.3 : 1; g.fillStyle = col; g.shadowColor = col; g.shadowBlur = st.agents[a.id]?.status === 'idle' ? 0 : 16;
    g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); g.shadowBlur = 0; g.globalAlpha = 1;
  }
  placeLabels((p, w2, h2) => { const [x, y] = P(p); return [x, y, true]; });
}
function pick2d(cx, cy) {
  const w = stage.clientWidth, h = stage.clientHeight, s = Math.min(w / 1650, h / 1150) * view2d.s, ox = w / 2 + view2d.x, oy = h / 2 + view2d.y;
  let best = null, bd = 18;
  for (const a of S.yapi.agents) { if (a.id === 'core') continue; const x = ox + POS[a.id].x * s, y = oy - POS[a.id].y * s, d = Math.hypot(cx - x, cy - y); if (d < bd) { bd = d; best = { kind: 'ag', id: a.id }; } }
  return best;
}

// ------------------------------------------------------------------ etkileşim
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
function hitAt(ev) {
  const r = stage.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  if (!renderer) return pick2d(x, y);
  mouse.set((x / r.width) * 2 - 1, -(y / r.height) * 2 + 1); ray.setFromCamera(mouse, cam);
  const hits = ray.intersectObjects(pick, false);
  for (const h of hits) {
    const u = h.object.userData;
    if (u.kind === 'spec') return { kind: 'ag', id: u.ids[h.instanceId] };
    if (u.kind === 'seg' || u.kind === 'ag') return { kind: 'ag', id: u.id };
    if (u.kind === 'ch') return { kind: 'ch', id: u.id };
    if (u.kind === 'core') return { kind: 'core' };
  }
  return null;
}
let hoverT = 0;
stage.addEventListener('pointermove', (ev) => {
  if (performance.now() - hoverT < 40 || ev.buttons) return; hoverT = performance.now();
  const h = hitAt(ev), tip = $('#tip');
  const hv = h?.kind === 'ag' ? h.id : null;
  if (hv !== S.hover) { S.hover = hv; want(); }                        // üzerine gelinen ajanın numarası her zaman görünür
  if (!h) { tip.hidden = true; stage.style.cursor = ''; return; }
  stage.style.cursor = 'pointer'; tip.hidden = false;
  const r = stage.getBoundingClientRect(); tip.style.left = (ev.clientX - r.left + 14) + 'px'; tip.style.top = (ev.clientY - r.top + 10) + 'px';
  if (h.kind === 'core') { tip.innerHTML = '<b>JARVIS Çekirdeği</b><br>Tıkla: görevler · çift tıkla: ana ekran'; return; }
  if (h.kind === 'ag') { const a = agentInfo(h.id), st = vis().agents[h.id] || {}; tip.innerHTML = `<b>${esc(a.ad)}</b> <span class="muted">#${a.no}</span><br>${esc(a.uzmanlik)}<br><span style="color:${CSS[STATUS[st.status] || 'idle']}">${esc(STATUS_TR[st.status] || 'bekliyor')}</span>${st.step ? ' · ' + esc(st.step) : ''}`; }
  else { const ch = S.yapi.channels.find((c) => c.id === h.id); tip.innerHTML = `<b>Kanal</b> ${esc(agentInfo(ch.a).ad)} ↔ ${esc(agentInfo(ch.b).ad)}<br><span class="muted">${{ ana: 'ana damar (Core ↔ yönetici)', dal: 'ince damar (yönetici ↔ uzman)', capraz: 'departmanlar arası doğrudan kanal' }[ch.tur]}</span>`; }
});
let downAt = null, coreClickT = 0;
stage.addEventListener('pointerdown', (ev) => { downAt = [ev.clientX, ev.clientY]; });
stage.addEventListener('pointerup', (ev) => {
  if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 5) return;
  const h = hitAt(ev); if (!h) { S.sel = null; S.selCh = null; $('#detail').hidden = true; refreshVisual(); return; }
  if (h.kind === 'core') { clearTimeout(coreClickT); coreClickT = setTimeout(showTasks, 280); return; }   // çift tıklamayla karışmasın
  if (h.kind === 'ag') { selectAgent(h.id); return; }
  S.selCh = h.id; S.sel = null; showTab('iletisim'); showVein(h.id);
  refreshVisual();
});
// çekirdeğe çift tıklama → JARVIS ana ekranına dön (Fluid Genesis: organik beyinden çıkış)
stage.addEventListener('dblclick', (ev) => {
  if (!EMBED) return;
  const r = stage.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  let cx = r.width / 2, cy = r.height / 2;
  if (renderer) { const v = new THREE.Vector3(0, 0, 0).project(cam); cx = (v.x + 1) / 2 * r.width; cy = (1 - v.y) / 2 * r.height; }
  else { cx += view2d.x; cy += view2d.y; }
  if (Math.hypot(x - cx, y - cy) < Math.min(r.width, r.height) * 0.16) { clearTimeout(coreClickT); document.body.classList.add('cikis'); cmd('home'); setTimeout(() => document.body.classList.remove('cikis'), 1200); }
});
stage.addEventListener('wheel', (ev) => { if (!renderer) { view2d.s = Math.max(0.5, Math.min(3, view2d.s * (ev.deltaY < 0 ? 1.1 : 0.9))); want(); } }, { passive: true });
function fit(target = null, radius = null) {
  if (!renderer) { view2d = { s: 1, x: 0, y: 0 }; want(); return; }
  const w = stage.clientWidth, h = stage.clientHeight, a = w / Math.max(1, h);
  const c = target || new THREE.Vector3(0, 0, 0), R = radius || null;
  const all = new THREE.Box3().setFromPoints(Object.values(POS)), sz = all.getSize(new THREE.Vector3());
  const W = R ? R * 2.4 : sz.x + 300, H = R ? R * 2.4 : sz.y + 240, f = Math.tan(THREE.MathUtils.degToRad(camP.fov / 2));
  const d = Math.max(H / (2 * f), W / (2 * f * a)) * 1.05;
  camP.position.set(c.x, c.y - d * 0.06, c.z + d); camP.lookAt(c);
  camO.left = -W / 2 * Math.max(1, a * H / W); camO.right = -camO.left; camO.top = H / 2 * Math.max(1, W / (a * H)); camO.bottom = -camO.top; camO.position.set(c.x, c.y, 1500); camO.zoom = 1; camO.updateProjectionMatrix();
  controls.target.copy(c); controls.update(); interactUntil = performance.now() + 400; want();
}
function resize() {
  const w = stage.clientWidth, h = stage.clientHeight;
  if (renderer) { renderer.setSize(w, h, false); camP.aspect = w / Math.max(1, h); camP.updateProjectionMatrix(); if (composer) { composer.setSize(w, h); bloom.resolution.set(w, h); } }
  want();
}
new ResizeObserver(resize).observe(stage);
document.addEventListener('visibilitychange', () => { if (!document.hidden) want(); });
$('#c-reset').onclick = () => { S.dept = ''; $('#c-dept').value = ''; fit(); refreshVisual(); };
$('#c-view').onclick = () => {
  if (!renderer) return;
  const to2 = cam === camP; cam = to2 ? camO : camP; controls.object = cam; controls.enableRotate = !to2; if (renderPass) renderPass.camera = cam;
  $('#c-view').textContent = to2 ? '3D' : '2D'; S.view = to2 ? '2d' : '3d'; fit(); refreshVisual();
};
$('#c-focus').onclick = () => {
  const st = vis(); const act = Object.entries(st.agents).filter(([id, a]) => ['active', 'retrying', 'approval', 'error'].includes(a.status) && POS[id]).map(([id]) => POS[id]);
  if (!act.length) { toast('Şu an aktif ajan yok; tüm ağ gösteriliyor.'); fit(); return; }
  const box = new THREE.Box3().setFromPoints(act); const c = box.getCenter(new THREE.Vector3()); fit(c, Math.max(160, box.getSize(new THREE.Vector3()).length() / 2 + 90));
};
$('#c-dim').onclick = (e) => { S.dim = !S.dim; e.target.classList.toggle('on', S.dim); refreshVisual(); };
$('#c-anim').onclick = (e) => { S.animPaused = !S.animPaused; e.target.classList.toggle('on', S.animPaused); e.target.textContent = S.animPaused ? 'Animasyonu sürdür' : 'Animasyonu duraklat'; if (!S.animPaused) want(); toast(S.animPaused ? 'Animasyon duraklatıldı (görevler çalışmaya devam ediyor).' : 'Animasyon sürüyor.'); };
$('#c-dept').onchange = (e) => { S.dept = e.target.value; if (S.dept) { const d = S.yapi.departments.find((x) => x.id === S.dept); const pts = [d.yonetici, ...d.uzmanlar].map((id) => POS[id]); const b = new THREE.Box3().setFromPoints(pts); fit(b.getCenter(new THREE.Vector3()), 200); showTab('ajan'); } else fit(); refreshVisual(); };
$('#c-q').value = S.quality; $('#c-q').onchange = (e) => { localStorage.setItem('nq', e.target.value); location.reload(); };
$('#b-full').onclick = () => { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); };
// alt paneller gizlenebilir: organizma tüm ekranı kaplar (tercih hatırlanır)
const setPanels = (off) => { document.body.classList.toggle('panelsiz', off); $('#b-panel').classList.toggle('on', off); localStorage.setItem('np', off ? '1' : ''); };
$('#b-panel').onclick = () => setPanels(!document.body.classList.contains('panelsiz'));
setPanels(localStorage.getItem('np') === '1');
$('#b-home').onclick = async () => { await cmd('home'); if (!EMBED) setTimeout(() => window.close(), 400); };
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { $('#detail').hidden = true; S.sel = null; refreshVisual(); } });

// ------------------------------------------------------------------ paneller
function agentInfo(id) { return S.yapi.agents.find((a) => a.id === id) || { ad: id, no: '', uzmanlik: '' }; }
function setConn(cls, text) { const c = $('#conn'); c.className = cls; c.textContent = text; }
function toast(text, cls = '') { const t = document.createElement('div'); t.className = 'toast ' + cls; t.textContent = text; $('#toasts').appendChild(t); setTimeout(() => t.remove(), 7200); }
let panelT = 0; function panelsSoon() { if (!panelT) panelT = setTimeout(() => { panelT = 0; panels(); }, 250); }
function curTask() { const st = vis(); return st.tasks?.[0] || null; }
function panels() {
  if (!S.yapi) return;
  const st = vis(), c = st.counters || {};
  $('#s-units').textContent = S.yapi.toplam_birim;
  const act = Object.values(st.agents).filter((a) => ['active', 'retrying'].includes(a.status)).length;
  $('#s-active').textContent = act;
  const minAgo = Date.now() / 1000 - 60, msgs = st.events.filter((e) => e.event_type === 'message.sent' && e.timestamp >= minAgo).length;
  $('#s-flow').textContent = msgs + '/dk'; $('#s-flow2').textContent = S.mode === 'gercek' && !S.replay ? `bugün ${c.veri_aktarimi_bugun ?? 0}` : '';
  $('#s-done').textContent = S.mode === 'gercek' && !S.replay ? (c.tamamlanan_bugun ?? 0) : '–';
  const errs = Object.values(st.agents).filter((a) => a.status === 'error').length;
  $('#s-state').textContent = S.replay ? 'TEKRAR' : S.mode === 'sim' ? 'SİMÜLASYON' : (c.genel_durum || '–') + (errs ? ` · ${errs} hata` : '');
  $('#s-state').style.color = errs || c.genel_durum === 'ACİL DURDURMA' ? CSS.err : c.genel_durum === 'ÇALIŞIYOR' ? CSS.active : '';
  const t = S.mode === 'gercek' && !S.replay ? curTask() : null;
  if (t) {
    $('#cur-title').textContent = t.title; $('#cur-mode').textContent = (t.v9_ad ? `${t.v9_ad} · ` : '') + `${t.mode_ad} · ${t.state}` + (t.paused_reason ? ` (${t.paused_reason})` : '');
    $('#cur-mode').title = t.v9_neden || '';
    const running = t.steps.filter((s) => ['calisiyor', 'onay', 'kota'].includes(s.state));
    $('#cur-phase').textContent = running.length ? 'Aşama: ' + running.map((s) => `${s.title}${s.title.includes(agentInfo(s.agent).ad) ? '' : ' — ' + agentInfo(s.agent).ad}${s.state !== 'calisiyor' ? ' (' + ({ onay: 'onay bekliyor', kota: 'kota bekliyor' }[s.state]) + ')' : ''}`).join(' · ') : 'Sıradaki adım hazırlanıyor';
    $('#cur-steps').innerHTML = t.steps.map((s) => `<span class="chip ${s.state}" title="${esc(agentInfo(s.agent).ad)}${s.error ? ' — ' + esc(s.error) : ''}${s.ozet ? '\n' + esc(s.ozet) : ''}" data-ag="${s.agent}">${esc(s.title)}</span>`).join('');
    $('#cur-steps').querySelectorAll('.chip').forEach((el) => { el.onclick = () => { S.sel = el.dataset.ag; showTab('ajan'); showDetail(el.dataset.ag); refreshVisual(); }; });
  } else {
    $('#cur-title').textContent = S.mode === 'sim' ? 'Simülasyon: ' + (S.simInfo?.senaryolar?.[$('#sim-s').value] || '') : S.replay ? 'Tekrar oynatma' : 'Çalışan görev yok';
    $('#cur-mode').textContent = ''; $('#cur-steps').innerHTML = '';
    const lv = st.lastVoice, ag = lv?.resource_usage?.ajan;
    $('#cur-phase').textContent = S.mode === 'sim' ? 'Bu ekrandaki hareketler SİMÜLASYONDUR; gerçek görev, araç ya da API çağrısı yoktur.'
      : lv ? `Son sesli işlem: ${lv.status} → ${ag && ag !== 'core' ? agentInfo(ag).ad : 'JARVIS Core doğrudan yaptı (ajan gerekmedi)'} · ${tm(lv.timestamp)}`
      : 'Ağ boşta: tüm birimler görünür, veri akışı yok.';
  }
  const ap = S.mode === 'gercek' ? S.real.approvals : [];
  $('#approvals').innerHTML = ap.length ? ap.map((a) => `<div class="appr"><p><b>${esc(agentInfo(a.agent_id).ad)}</b>: ${esc(a.summary)}</p><button class="primary" data-ok="${a.id}">Onayla</button> <button data-no="${a.id}">Reddet</button> <span class="muted">${tm(a.created)}</span></div>`).join('') : '<div class="muted">Bekleyen onay yok.</div>';
  $('#approvals').querySelectorAll('[data-ok]').forEach((b) => armApprove(b));
  $('#approvals').querySelectorAll('[data-no]').forEach((b) => { b.onclick = () => cmd('deny', { id: b.dataset.no }); });
  const hist = S.mode === 'gercek' ? S.real.hist : [];
  $('#hist').innerHTML = hist.length ? hist.slice(0, 14).map((t) => `<div class="hrow" data-t="${t.id}"><span>${esc(t.title)}</span><span class="st-${t.state}">${t.state} · ${tm(t.ended || t.created)}</span></div>`).join('') : '<div class="muted">Henüz geçmiş görev yok.</div>';
  $('#hist').querySelectorAll('.hrow').forEach((r) => { r.onclick = () => { showTab('gecmis', r.dataset.t); }; });
  if (S.sel && !$('#detail').hidden && $('#detail').dataset.id === S.sel) showDetail(S.sel);   // ajan kartı canlı
  else if (S.selCh && !$('#detail').hidden && $('#detail').dataset.ch === S.selCh) showVein(S.selCh);   // damar kartı canlı
  renderTab();
  ringSync();
  if (!$('#detail').hidden && $('#detail').dataset.core === '1') showTasks();
}
const seen = {};
function armApprove(b) {   // yanlış tıklamaya karşı iki adım: ilk basış hazırlar, 4 sn içinde ikinci basış onaylar; ilk 1,5 sn tıklama sayılmaz
  const id = b.dataset.ok; seen[id] ??= performance.now(); let armed = 0;
  b.onclick = () => {
    if (performance.now() - seen[id] < 1500) return;
    if (!armed) { armed = performance.now(); b.textContent = 'Emin misin? Tekrar bas'; setTimeout(() => { armed = 0; b.textContent = 'Onayla'; }, 4000); return; }
    cmd('approve', { id });
  };
}
const curId = () => curTask()?.id;
$('#t-pause').onclick = () => cmd('pause', { task_id: curId() });
$('#t-resume').onclick = () => cmd('resume', { task_id: curId() });
$('#t-cancel').onclick = () => cmd('cancel', { task_id: curId() });
$('#t-retry').onclick = () => cmd('retry');
$('#t-pauseall').onclick = () => cmd('pause_all');
$('#t-estop').onclick = () => { if (confirm('Tüm görevler iptal edilecek ve bekleyen onaylar kapatılacak. Acil durdurma yapılsın mı?')) cmd('estop'); };
$('#newtask').onsubmit = (e) => { e.preventDefault(); const g = $('#goal').value.trim(); if (g.length < 4) return; if (S.mode !== 'gercek') { toast('Görev yalnız gerçek modda verilebilir.', 'appr'); return; } cmd('submit', { goal: g }); $('#goal').value = ''; };
// Ajan kartı: "ŞU AN ne yapıyor" canlı güncellenir (yeni olay geldikçe); görev, adım, ayrıntı, ilerleme, süre ve son hareketler.
const EV_TR = { 'agent.activated': 'başladı', 'agent.completed': 'bitirdi', 'agent.failed': 'hata', 'agent.retrying': 'yeniden deniyor',
  'agent.idle': 'boşa çıktı', 'tool.started': 'araç', 'tool.completed': 'araç tamam', 'tool.failed': 'araç hatası', 'message.sent': 'gönderdi',
  'message.received': 'aldı', 'approval.requested': 'onay istedi', 'approval.granted': 'onaylandı', 'approval.denied': 'reddedildi', 'memory.write': 'hafızaya yazdı',
  'memory.read': 'hafızadan okudu' };
function agentNow(id) {
  const st = vis();
  for (const t of st.tasks || []) {
    const s = t.steps.find((x) => x.agent === id && ['calisiyor', 'onay', 'kota'].includes(x.state));
    if (s) return { t, s };
  }
  return null;
}
function since(ts) { if (!ts) return ''; const s = Math.max(0, Math.round(Date.now() / 1000 - ts)); return s < 90 ? `${s} sn` : `${Math.round(s / 60)} dk`; }
function detailHTML(id) {
  const a = agentInfo(id), st = vis().agents[id] || {}, col = CSS[STATUS[st.status] || 'idle'], now = agentNow(id);
  const busy = ['active', 'retrying', 'approval', 'waiting'].includes(st.status);
  let block;
  if (now) {
    const { t, s } = now;
    block = `<div class="now" style="border-color:${col}"><div class="h">ŞU AN</div>
      <b style="color:${col}">${esc(STATUS_TR[st.status] || s.state)}</b> · ${esc(s.title)}
      ${s.note ? `<div class="note">${esc(s.note)}</div>` : ''}
      <div class="muted">Görev: ${esc(t.title)}</div>
      ${s.started ? `<div class="muted">Bu adımda ${since(s.started)}</div>` : ''}</div>`;
  } else if (busy) {
    block = `<div class="now" style="border-color:${col}"><div class="h">ŞU AN</div><b style="color:${col}">${esc(STATUS_TR[st.status])}</b> · ${esc(st.step || '')}</div>`;
  } else {
    block = `<div class="now idle"><div class="h">ŞU AN</div>Boşta — şu an bir iş yapmıyor.${st.last_result ? `<div class="muted">Son işi: ${esc(st.last_result)}${st.last_at ? ' · ' + since(st.last_at) + ' önce' : ''}</div>` : ''}</div>`;
  }
  const evs = vis().events.filter((e) => (e.agent_id === id || e.source_agent_id === id || e.target_agent_id === id) && EV_TR[e.event_type]).slice(-7).reverse();
  const conn = connOf(st.api), none = '<span class="none">veri yok</span>';
  const trace = `<div class="kv tr">
    <span>Görev</span><span>${now ? esc(now.t.title) : none}</span>
    <span>Araç</span><span>${st.tool ? `<b style="color:${CSS.active}">${esc(st.tool)}</b> (çalışıyor)` : none}</span>
    <span>API / servis</span><span>${st.api ? esc(st.api) + (conn ? ` <i class="cd ${conn.bagli === true ? 'on' : conn.bagli === false ? 'off' : 'na'}">${conn.bagli === true ? 'bağlı' : conn.bagli === false ? 'bağlı değil' : 'internet servisi'}</i>` : '') : none}</span>
    <span>Model</span><span>${st.model ? esc(st.model) : none}</span>
    <span>İletişim</span><span>${st.peer ? esc(agentInfo(st.peer).ad) : none}</span>
    <span>Veri / dosya</span><span>${st.data ? esc(st.data) : none}</span>
    <span>Başladı</span><span>${st.started_at ? tm(st.started_at) + ' · ' + since(st.started_at) + ' önce' : none}</span>
    <span>Sonuç</span><span>${st.ok === true ? `<b style="color:${CSS.done}">başarılı</b>` : st.ok === false ? `<b style="color:${CSS.err}">başarısız</b>` : busy ? 'sürüyor' : none}</span>
    </div>`;
  return `<button class="x" id="dx">✕</button><h3>${esc(a.ad)}</h3><div class="muted">#${a.no} · ${esc(a.rol)} · ${esc(S.yapi.departments.find((x) => x.id === a.dept)?.ad || 'Merkez')}</div>
  ${block}${trace}
  ${st.last_error ? `<div class="err">Son hata: ${esc(st.last_error)}</div>` : ''}
  <div class="h">Son hareketler</div>${evs.length ? evs.map((e) => `<div class="ev"><span>${tm(e.timestamp)}</span> ${esc(EV_TR[e.event_type])}${e.event_type.startsWith('message.') ? ` (${esc(agentInfo(e.source_agent_id).ad)} → ${esc(agentInfo(e.target_agent_id).ad)})` : ''}: ${esc((e.payload_summary || '').slice(0, 110))}</div>`).join('') : '<div class="muted">Bu oturumda hareket yok.</div>'}
  <div class="h">Uzmanlık</div><div class="muted">${esc(a.uzmanlik)}</div>`;
}
function showDetail(id) {
  const d = $('#detail');
  d.hidden = false; d.dataset.id = id; d.dataset.ch = ''; d.dataset.core = '';
  d.innerHTML = detailHTML(id);
  $('#dx').onclick = () => { d.hidden = true; S.sel = null; refreshVisual(); };
}
// Bağlı servisler (arka uçtan; ağ isteği yapılmadan yerel tespit)
S.conn = [];
function connOf(api) { if (!api) return null; const l = api.toLowerCase(); return S.conn.find((c) => l.includes(c.ad.toLowerCase().split(' (')[0])) || null; }
async function refreshConn() { try { if (S.mode === 'gercek') S.conn = (await api('/api/tools')).baglantilar || []; } catch { /* sonra */ } }
// Damar kartı: kaynak, hedef, durum, onu kullanan görevler, aktarılan verinin güvenli özeti
function veinHTML(chId) {
  const st = vis(), ch = S.yapi.channels.find((c) => c.id === chId); if (!ch) return '';
  const tids = [...(st.taskCh?.get(chId) || [])], all = [...(st.tasks || []), ...(st.hist || [])];
  const msgs = st.events.filter((e) => e.event_type === 'message.sent' && [e.source_agent_id, e.target_agent_id].sort().join('~') === chId);
  const lc = activeChannels().get(chId), moving = veins[chId]?.packs.length || vein2d[chId]?.packs.length;
  const state = moving ? 'veri aktarımı (ışık paketleri akıyor)' : lc != null ? 'aktif görev bağlantısı (kesintisiz yanık)' : 'bekleyen bağlantı';
  const col = moving || lc != null ? CSS.active : CSS.idle, last = msgs[msgs.length - 1];
  return `<button class="x" id="dx">✕</button><h3>Kanal</h3><div class="muted">${{ ana: 'ana damar (Core ↔ yönetici)', dal: 'ince damar (yönetici ↔ uzman)', capraz: 'departmanlar arası doğrudan kanal' }[ch.tur]}</div>
  <div class="now" style="border-color:${col}"><div class="h">DURUM</div><b style="color:${col}">${state}</b></div>
  <div class="kv tr"><span>Kaynak</span><span>${esc(agentInfo(ch.a).ad)}</span><span>Hedef</span><span>${esc(agentInfo(ch.b).ad)}</span>
  <span>Görev(ler)</span><span>${tids.length ? tids.map((t) => esc(all.find((x) => x.id === t)?.title || t)).join('<br>') : '<span class="none">yok</span>'}</span>
  <span>Son aktarım</span><span>${last ? `${tm(last.timestamp)} · ${esc(agentInfo(last.source_agent_id).ad)} → ${esc(agentInfo(last.target_agent_id).ad)} (${esc(last.status)})<br><span class="muted">${esc(last.payload_summary)}</span>` : '<span class="none">bu oturumda aktarım yok</span>'}</span></div>
  <div class="h">Son mesajlar (hassas bilgiden arındırılmış)</div>${msgs.slice(-6).reverse().map((e) => `<div class="ev"><span>${tm(e.timestamp)}</span> ${esc(agentInfo(e.source_agent_id).ad)} → ${esc(agentInfo(e.target_agent_id).ad)}: ${esc((e.payload_summary || '').slice(0, 110))}</div>`).join('') || '<div class="muted">Mesaj yok.</div>'}`;
}
function showVein(chId) {
  const d = $('#detail');
  d.hidden = false; d.dataset.id = ''; d.dataset.ch = chId; d.dataset.core = '';
  d.innerHTML = veinHTML(chId);
  $('#dx').onclick = () => { d.hidden = true; S.selCh = null; refreshVisual(); };
}

// ------------------------------------------------------------------ sekmeler
let tabArg = null;
document.querySelectorAll('#tabs button').forEach((b) => { b.onclick = () => showTab(b.dataset.tab); });
function showTab(tab, arg = null) { S.tab = tab; tabArg = arg; document.querySelectorAll('#tabs button').forEach((b) => b.classList.toggle('on', b.dataset.tab === tab)); renderTab(true); }
const tbody = $('#tabbody');
async function renderTab(force = false) {
  const st = vis(), tab = S.tab;
  if (tab === 'ajan') {
    if (!S.sel) {
      const ids = S.yapi.agents.filter((a) => !S.dept || a.dept === S.dept || (S.dept && a.id === 'core' && false));
      tbody.innerHTML = `<div class="agrid">${ids.map((a) => { const s = st.agents[a.id] || {}; return `<div class="acard" data-a="${a.id}"><span class="dot" style="background:${CSS[STATUS[s.status] || 'idle']}"></span><b>${String(a.no).padStart(2, '0')}</b> ${esc(a.ad)}<div class="muted">${esc(STATUS_TR[s.status] || 'bekliyor')}${s.step ? ' · ' + esc(s.step).slice(0, 40) : ''}</div></div>`; }).join('')}</div>`;
      tbody.querySelectorAll('.acard').forEach((el) => { el.onclick = () => { S.sel = el.dataset.a; showDetail(S.sel); renderTab(); refreshVisual(); }; });
      return;
    }
    const a = agentInfo(S.sel), s = st.agents[S.sel] || {}, u = (S.real.budget.ajanlar || {})[S.sel] || {};
    const t = [...(st.tasks || []), ...(st.hist || [])].find((x) => x.id === s.task_id);
    tbody.innerHTML = `<div class="kv"><span>Ad / kimlik</span><span>${esc(a.ad)} · <code>${esc(a.id)}</code> · #${a.no}</span><span>Uzmanlık</span><span>${esc(a.uzmanlik)}</span>
      <span>Durum</span><span style="color:${CSS[STATUS[s.status] || 'idle']}">${esc(STATUS_TR[s.status] || 'bekliyor')}</span><span>Mevcut görev</span><span>${t ? esc(t.title) + ' · ' + esc(s.step || '') : '–'}</span>
      <span>Model</span><span>${a.model === 'deterministik' ? 'deterministik (Gemini çağırmaz)' : 'Gemini (lite önce, bütçeli) · görev başına en fazla ' + a.max_llm}</span>
      <span>Araçlar / yetki</span><span>${a.araclar.map(esc).join(', ') || '–'}</span><span>Aktif bağlantılar (60 sn)</span><span>${(s.links || []).map(esc).join(', ') || 'yok'}</span>
      <span>API tüketimi (bugün, ölçülen)</span><span>Gemini çağrısı ${u.llm ?? 0}${u.jeton ? ' · ' + u.jeton + ' jeton' : ''} · araç çağrısı ${s.tool_calls ?? 0} (oturum)</span>
      <span>Çalışma süresi (oturum)</span><span>${dur(s.busy_ms)} · ${s.done ?? 0} başarılı / ${s.failed ?? 0} hatalı adım</span>
      <span>Son hata</span><span style="color:${s.last_error ? CSS.err : ''}">${esc(s.last_error || '–')}</span><span>Son sonuç</span><span>${esc(s.last_result || '–')}</span>
      <span>Sistem talimatı</span><span class="muted">${esc(a.talimat)}</span></div><button id="ag-all" style="margin-top:6px">Tüm ajanlar</button>`;
    $('#ag-all').onclick = () => { S.sel = null; $('#detail').hidden = true; renderTab(); refreshVisual(); };
  } else if (tab === 'iletisim') {
    let ms = st.events.filter((e) => e.event_type === 'message.sent');
    if (S.selCh) ms = ms.filter((e) => [e.source_agent_id, e.target_agent_id].sort().join('~') === S.selCh);
    if (S.sel) ms = ms.filter((e) => e.source_agent_id === S.sel || e.target_agent_id === S.sel);
    const rec = new Set(st.events.filter((e) => e.event_type === 'message.received').map((e) => e.source_agent_id + e.target_agent_id + e.task_id + e.payload_summary));
    tbody.innerHTML = (S.selCh ? `<div class="muted">Kanal filtresi: ${esc(S.selCh)} <button id="chx">kaldır</button></div>` : '') +
      `<table><tr><th>Zaman</th><th>Kimden → kime</th><th>Tür</th><th>Durum</th><th>Görev</th><th>Özet (hassas bilgiden arındırılmış)</th></tr>${ms.slice(-200).reverse().map((e) => `<tr><td>${tm(e.timestamp)}</td><td>${esc(agentInfo(e.source_agent_id).ad)} → ${esc(agentInfo(e.target_agent_id).ad)}</td><td>${esc(e.status)}</td><td>${rec.has(e.source_agent_id + e.target_agent_id + e.task_id + e.payload_summary) ? 'alındı' : 'gönderildi'}</td><td><code>${esc(e.task_id || '')}</code></td><td>${esc(e.payload_summary)}</td></tr>`).join('') || '<tr><td colspan=6 class="none">Bu oturumda mesaj yok.</td></tr>'}</table>`;
    $('#chx')?.addEventListener('click', () => { S.selCh = null; renderTab(); refreshVisual(); });
  } else if (tab === 'hafiza') {
    if (!force && tbody.dataset.tab === 'hafiza') return;
    const q = tabArg || '';
    const m = S.mode === 'gercek' ? await api('/api/memory' + (q ? '?q=' + encodeURIComponent(q) : '')) : { kayitlar: [], istatistik: {}, kullanici: '', izinler: {} };
    tbody.innerHTML = `<form id="mq" style="display:flex;gap:6px;margin-bottom:6px"><input id="mqi" placeholder="Ortak hafızada ara" value="${esc(q)}" style="flex:1"><button>Ara</button></form>
      <div class="muted">${Object.entries(m.istatistik).map(([k, v]) => `${k}: ${v.kayit} kayıt, ${v.yeniden_kullanim} yeniden kullanım`).join(' · ') || 'Ortak hafıza boş.'}</div>
      <table><tr><th>Tür</th><th>İçerik</th><th>Kaynak</th><th>Doğrulama</th><th>Güncellik</th><th>Kapsam / izin</th><th>Ajan</th></tr>${m.kayitlar.map((r) => `<tr><td>${esc(r.kind)}</td><td>${esc(String(r.value).slice(0, 220))}</td><td>${esc(r.source)}</td><td>${r.verified ? '✔ doğrulanmış' : '–'}</td><td>${tm(r.updated)}${r.expires ? ' · bitiş ' + tm(r.expires) : ''}</td><td>${esc(r.scope)}</td><td>${esc(r.agent)}</td></tr>`).join('')}</table>
      <div class="h">Kullanıcı tercihleri ve proje bilgileri (JARVIS kalıcı hafızası, salt okunur)</div><pre>${esc(m.kullanici || 'kayıt yok')}</pre>
      <div class="muted">Erişim izinleri: ${Object.entries(m.izinler).map(([k, v]) => `${k} → ${v}`).join(' · ')}. API anahtarı/parola/kart gibi hassas bilgi hafızaya maskelenmeden yazılmaz.</div>`;
    $('#mq').onsubmit = (e) => { e.preventDefault(); tabArg = $('#mqi').value; renderTab(true); };
  } else if (tab === 'gecmis') {
    if (!force && tbody.dataset.tab === 'gecmis') return;
    if (S.mode !== 'gercek') { tbody.innerHTML = '<div class="none">Geçmiş yalnız gerçek modda.</div>'; }
    else {
      const h = await api('/api/history');
      const sel = tabArg ? await api('/api/task/' + encodeURIComponent(tabArg)) : null;
      tbody.innerHTML = `<table><tr><th>Görev</th><th>Durum</th><th>Mod</th><th>Süre</th><th>Hata / yeniden deneme</th><th></th></tr>${h.gorevler.map((t) => { const errs = t.steps.filter((s) => s.state === 'hata').length, rt = t.steps.reduce((n, s) => n + Math.max(0, s.attempts - 1), 0); return `<tr><td><a href="#" data-t="${t.id}">${esc(t.title)}</a></td><td class="st-${t.state}">${t.state}</td><td title="${esc(t.v9_neden || '')}">${esc((t.v9_ad ? t.v9_ad + ' · ' : '') + t.mode_ad)}</td><td>${t.ended ? dur((t.ended - (t.started || t.created)) * 1000) : '…'}</td><td>${errs} hata · ${rt} yeniden</td><td><button data-rp="${t.id}">Ağda tekrar oynat</button></td></tr>`; }).join('') || '<tr><td colspan=6 class="none">Geçmiş görev yok.</td></tr>'}</table>
        ${sel?.task ? `<div class="h">Zaman çizelgesi: ${esc(sel.task.title)}</div><table><tr><th>Zaman</th><th>Olay</th><th>Ajan</th><th>Özet</th></tr>${sel.events.filter((e) => !e.event_type.startsWith('message.')).map((e) => `<tr><td>${tm(e.timestamp)}</td><td>${esc(e.event_type)}</td><td>${esc(agentInfo(e.agent_id).ad || '')}</td><td>${esc(e.payload_summary)}</td></tr>`).join('')}</table>${sel.task.report ? '<div class="h">Rapor</div><pre>' + esc(sel.task.report) + '</pre>' : ''}` : ''}
        <div class="h">Onaylar</div><table>${h.onaylar.map((a) => `<tr><td>${tm(a.created)}</td><td>${esc(a.summary)}</td><td>${esc(a.state)}${a.by ? ' (' + (a.by === 'arayuz' ? 'Sistem ekranı' : 'sesli') + ')' : ''}</td></tr>`).join('') || '<tr><td class="none">Onay kaydı yok.</td></tr>'}</table>
        <div class="h">Hata kayıtları (kendini onarma)</div><table>${h.olaylar.map((i) => `<tr><td>${tm(i.ts)}</td><td>${esc(i.signature)}</td><td>${esc(i.state)}</td><td>${esc(i.branch || '')}</td></tr>`).join('') || '<tr><td class="none">Hata kaydı yok.</td></tr>'}</table>`;
      tbody.querySelectorAll('[data-t]').forEach((a) => { a.onclick = (e) => { e.preventDefault(); showTab('gecmis', a.dataset.t); }; });
      tbody.querySelectorAll('[data-rp]').forEach((b) => { b.onclick = () => replay(b.dataset.rp); });
    }
  } else if (tab === 'araclar') {
    if (!force && tbody.dataset.tab === 'araclar') return;
    const r = S.mode === 'gercek' ? await api('/api/tools') : { araclar: [], butce: {} }, u = r.butce || {};
    tbody.innerHTML = `<div class="muted">Bugün ölçülen Gemini metin çağrısı: tüm JARVIS ${u.gemini_tum ?? 0} · Neural ${u.gemini_neural ?? 0}/${u.gunluk_sinir ?? '–'} (görev başına ≤${u.gorev_sinir ?? '–'}) · ücretli bütçe ${u.ucretli_tl ?? 0} TL, harcanan 0 TL${u.kota_bekleme_s ? ' · KOTA BEKLEMESİ ' + u.kota_bekleme_s + ' sn' : ''}. ${esc(u.olculmeyen || '')}</div>
      <table><tr><th>Araç / API</th><th>İzin</th><th>Kullanan ajanlar</th><th>Son kullanım</th><th>Başarılı / hatalı (7 gün)</th><th>Ort. süre</th><th>Sağlık</th></tr>${r.araclar.map((t) => `<tr><td>${esc(t.ad)}</td><td>${esc(t.izin)}</td><td>${t.ajanlar.map((x) => esc(agentInfo(x).no || x)).join(', ') || '–'}</td><td>${tm(t.son)}</td><td>${t.basari} / ${t.hata}</td><td>${t.ort_ms == null ? '–' : dur(t.ort_ms)}</td><td>${t.saglik || '<span class="none">veri yok</span>'}</td></tr>`).join('')}</table>
      <div class="h">Bağlı araçlar ve servisler (yerel tespit; yalnız gerçekten bağlı/kullanılan aktif sayılır)</div>
      <table><tr><th>Servis</th><th>Durum</th><th>Ayrıntı</th><th>Son gerçek kullanım</th></tr>${(r.baglantilar || []).map((c) => `<tr><td>${esc(c.ad)}</td><td><i class="cd ${c.bagli === true ? 'on' : c.bagli === false ? 'off' : 'na'}">${c.bagli === true ? 'bağlı' : c.bagli === false ? 'bağlı değil' : 'internet servisi'}</i></td><td>${esc(c.ayrinti)}</td><td>${c.son_kullanim ? tm(c.son_kullanim) + (c.son_basarili ? ' · başarılı' : ' · hata') : '<span class="none">kullanılmadı</span>'}</td></tr>`).join('')}</table>
      <div class="h">Model bazında (bugün)</div><div class="muted">${Object.entries(u.modeller || {}).map(([k, v]) => `${esc(k)}: ${v.ok} başarılı, ${v.hata} hatalı`).join(' · ') || 'Bugün Gemini çağrısı yok.'}</div>`;
  } else if (tab === 'saglik') {
    if (!force && tbody.dataset.tab === 'saglik') return;
    const h = S.mode === 'gercek' ? await api('/api/health') : null;
    if (S.tab !== 'saglik') return;
    const info = renderer ? renderer.info.render : null, g = h?.gpu;
    const n = (v, suf = '') => v == null ? '<span class="none">ölçülmüyor</span>' : v + suf;
    tbody.innerHTML = h ? `<div class="kv"><span>CPU (sistem)</span><span>${n(h.cpu, ' %')}</span><span>RAM (sistem)</span><span>${n(h.ram, ' %')} · JARVIS süreci ${n(h.ram_jarvis_mb, ' MB')}</span>
      <span>GPU / VRAM</span><span>${g ? `${esc(g.ad)} · %${g.kullanim} · ${g.vram_mb}/${g.vram_toplam_mb} MB` : '<span class="none">ölçülmüyor (nvidia-smi yok)</span>'}</span>
      <span>Ajan hata oranı (24 sa)</span><span>${h.ajan_hata_orani == null ? '<span class="none">henüz adım yok</span>' : (h.ajan_hata_orani * 100).toFixed(1) + ' %'} · ${h.adim_basarili} başarılı / ${h.adim_hatali} hatalı adım</span>
      <span>Görevler (24 sa)</span><span>${h.gorev_tamam} tamamlandı · ${h.gorev_hata} başarısız</span>
      <span>Araç gecikmesi (1 sa)</span><span>${h.arac_gecikme_ms == null ? '<span class="none">ölçüm yok</span>' : h.arac_gecikme_ms + ' ms ort. (' + h.arac_gecikme_ornek + ' çağrı)'}</span>
      <span>API kotası</span><span>Neural ${h.butce.gemini_neural}/${h.butce.gunluk_sinir} · ${h.butce.kota_bekleme_s ? 'KOTA BEKLEMESİ ' + h.butce.kota_bekleme_s + ' sn' : 'kota beklemesi yok'}</span>
      <span>Bileşenler</span><span>zamanlayıcı ${h.bilesenler.zamanlayici ? '✔' : '✘'} · olay veritabanı ✔ · Gemini son başarı ${tm(h.bilesenler.gemini_son_basari)} · bağlı Sistem ekranı ${h.bilesenler.sistem_ekrani_baglanti} · acil durdurma ${h.bilesenler.acil_durdurma ? 'ETKİN' : 'kapalı'}</span>
      <span>V9 bileşenleri</span><span>${h.v9 ? `${h.v9.bilesenler.filter((b) => b.calisiyor).length}/${h.v9.bilesenler.length} çalışıyor` + (h.v9.bilesenler.filter((b) => !b.calisiyor).length ? ' · sorunlu: ' + h.v9.bilesenler.filter((b) => !b.calisiyor).map((b) => esc(b.ad)).join(', ') : '') : '<span class="none">veri yok</span>'}</span>
      <span>Ücretsiz API ağı</span><span>${h.v9 && h.v9.api_ag.api_sayisi ? `${h.v9.api_ag.api_sayisi} API · son canlı test ${h.v9.api_ag.son_test_basarili}/${h.v9.api_ag.son_test_toplam} · bugün ${h.v9.api_ag.bugun_cagri} çağrı · ücretli ${h.v9.api_ag.ucretli}` : '<span class="none">veri yok</span>'}</span>
      <span>Denetim günlüğü</span><span>${h.v9 ? (h.v9.denetim.ok ? `zincir sağlam · ${h.v9.denetim.kayit} kayıt` : `ZİNCİR KOPUK (satır ${h.v9.denetim.kopuk_satir})`) : '–'}</span>
      <span>Proaktif uyarılar</span><span>${h.v9 && h.v9.uyarilar.length ? h.v9.uyarilar.map(esc).join('<br>') : 'yok'}</span>
      <span>Bu ekranın çizimi</span><span>${renderer ? 'WebGL' : '2D tuval'} · ${S.fps} kare/sn (yalnız hareket varken çizilir) · ${info ? info.calls + ' çizim çağrısı, ' + info.triangles + ' üçgen' : ''} · kalite ${esc(S.quality)}</span></div>` : '<div class="none">Sağlık verisi yalnız gerçek modda.</div>';
  }
  tbody.dataset.tab = tab;
}
setInterval(() => { if (S.tab === 'saglik' && !document.hidden) renderTab(true); }, 5000);

// ------------------------------------------------------------------ simülasyon ve tekrar oynatma (gerçekten ayrı)
$('#b-mode').onclick = async () => {
  S.mode = S.mode === 'gercek' ? 'sim' : 'gercek'; S.replay = null;
  const sim = S.mode === 'sim'; $('#simbar').hidden = !sim; $('#modebadge').className = 'badge ' + (sim ? 'sim' : 'real');
  $('#modebadge').textContent = sim ? 'SİMÜLASYON' : 'GERÇEK'; $('#b-mode').textContent = sim ? 'Gerçek moda dön' : 'Simülasyon';
  if (sim) {
    connect('sim'); const info = await api('/api/state?kanal=sim'); S.simInfo = info;
    if (!Object.keys(S.sim.agents).length) for (const a of S.yapi.agents) S.sim.agents[a.id] = { id: a.id, status: 'idle' };
    $('#sim-s').innerHTML = Object.entries(info.senaryolar).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('');
  }
  packets.length = 0; for (const v of Object.values(veins)) v.packs.length = 0; refreshVisual(); panels();
};
const simCmd = async (c, extra = {}) => { const r = await api('/api/cmd', { action: 'sim_' + c, ...extra }); $('#sim-info').textContent = r.sonuc || ''; };
$('#sim-play').onclick = () => { simCmd(S.simPlaying ? 'pause' : 'start', { senaryo: $('#sim-s').value, hiz: +$('#sim-speed').value }); S.simPlaying = !S.simPlaying; $('#sim-play').textContent = S.simPlaying ? 'Duraklat' : 'Başlat'; };
$('#sim-next').onclick = () => simCmd('next'); $('#sim-prev').onclick = () => simCmd('prev');
$('#sim-speed').onchange = (e) => simCmd('speed', { hiz: +e.target.value });
$('#sim-err').onclick = () => { simCmd('start', { senaryo: $('#sim-s').value, enjekte: 'hata' }); S.simPlaying = true; $('#sim-play').textContent = 'Duraklat'; };
$('#sim-appr').onclick = () => { simCmd('start', { senaryo: $('#sim-s').value, enjekte: 'onay' }); S.simPlaying = true; $('#sim-play').textContent = 'Duraklat'; };
let rpTimers = [];
async function replay(tid) {
  const r = await api('/api/task/' + encodeURIComponent(tid)); if (!r.events?.length) { toast('Bu görev için olay kaydı yok.'); return; }
  rpTimers.forEach(clearTimeout); rpTimers = [];
  S.replay = blankState(); for (const a of S.yapi.agents) S.replay.agents[a.id] = { id: a.id, status: 'idle' };
  $('#replaybar').hidden = false; $('#modebadge').className = 'badge replay'; $('#modebadge').textContent = 'TEKRAR'; $('#rp-info').textContent = r.task?.title || tid;
  packets.length = 0; refreshVisual(); panels();
  let t = 0; const t0 = r.events[0].timestamp; let prev = t0;
  for (const ev of r.events) { t += Math.min(700, Math.max(60, (ev.timestamp - prev) * 1000 / 4)); prev = ev.timestamp;
    rpTimers.push(setTimeout(() => { if (!S.replay) return; S.replay.events.push(ev); reduce(S.replay, ev, true); panelsSoon(); }, t)); }
  rpTimers.push(setTimeout(() => toast('Tekrar oynatma bitti; "Canlıya dön" ile gerçek duruma geçebilirsin.'), t + 300));
}
$('#rp-stop').onclick = () => { rpTimers.forEach(clearTimeout); S.replay = null; $('#replaybar').hidden = true; $('#modebadge').className = 'badge ' + (S.mode === 'sim' ? 'sim' : 'real'); $('#modebadge').textContent = S.mode === 'sim' ? 'SİMÜLASYON' : 'GERÇEK'; packets.length = 0; for (const v of Object.values(veins)) v.packs.length = 0; refreshVisual(); panels(); };

function applyFocus(f) {   // sesli/URL odak: dept:<id> | ajan:<id> | hatalar | gecmis
  if (!f || !S.yapi) return;
  if (f.startsWith('dept:')) { $('#c-dept').value = f.slice(5); $('#c-dept').onchange({ target: $('#c-dept') }); }
  else if (f.startsWith('ajan:')) { S.sel = f.slice(5); showTab('ajan'); showDetail(S.sel); refreshVisual(); }
  else if (f === 'hatalar') { S.dim = true; $('#c-dim').classList.add('on'); $('#c-focus').onclick(); }
  else if (f === 'gecmis') showTab('gecmis');
}

// ------------------------------------------------------------------ JARVIS'e gömülü kip
// Tarayıcının kendi çizdiği başlık çubuğu, JARVIS penceresinde görünmesin diye ölçülüp JARVIS'e bildirilir (pencere o kadar yukarı kayar).
function reportFrame() {
  const dpr = devicePixelRatio || 1, side = Math.max(0, (outerWidth - innerWidth) / 2), top = Math.max(0, outerHeight - innerHeight - side);
  api('/api/cmd', { action: 'cerceve', ust: Math.round(top * dpr), yan: Math.round(side * dpr) }).catch(() => {});
}
if (EMBED) {
  document.body.classList.add('gomulu'); $('#b-full').hidden = true;
  $('#b-home').title = 'JARVIS çekirdek ekranına dön (ajanlar çalışmaya devam eder)';
  setTimeout(reportFrame, 300); setTimeout(reportFrame, 1500);
  let rf = 0; addEventListener('resize', () => { clearTimeout(rf); rf = setTimeout(reportFrame, 400); });
}

// ------------------------------------------------------------------ açılış
if (S.quality === '2d') webgl = false;
(async () => {
  await loadState(); connect('gercek'); showTab('ajan'); refreshConn(); setInterval(refreshConn, 60000);
  if (GIRIS) startIntro();
  applyFocus(FOCUS);
  refreshVisual();
})();
window.__neural = { S, packets, veins: () => Object.keys(veins).length, segs: () => segs.length, gl: () => !!renderer,
  draw: () => { const now = performance.now(); update(now, 0.016); if (renderer) { controls.update(); renderScene(); placeLabels(proj3); } else draw2d(now); },
  lit: () => [...activeChannels().keys()].sort(), pulsed: () => Object.entries(veins).filter(([, v]) => v.onT > 0).map(([k]) => k).sort(),
  glow: () => Object.fromEntries(Object.entries(veins).filter(([, v]) => v.on > 0.01).map(([k, v]) => [k, +v.on.toFixed(2)])),
  bloom: () => !!composer, ring: () => ({ on: +ring.on.toFixed(2), prog: +ring.prog.toFixed(2), ind: +ring.ind.toFixed(2), grup: ring.group.size }),
  intro: () => !!introEnd, sync: () => panels(), kisa: () => Object.fromEntries(Object.entries(labels).map(([k, el]) => [k, el.textContent])), taskCh: () => Object.fromEntries([...vis().taskCh].map(([k, v]) => [k, [...v]])),
  info: () => renderer ? { calls: renderer.info.render.calls, tri: renderer.info.render.triangles, geo: renderer.info.memory.geometries, tex: renderer.info.memory.textures } : null };
