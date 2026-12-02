// ORGANİK BEYİN — JARVIS'in gerçek ajan ağı: merkezi çekirdek + 22 uzman ajan + 6 departman, organik damarlar ve kılcal damarlar.
// Veri GERÇEKTİR (Neural motoru: /api/neural + SSE ajan olayları). Olmayan ajan çalışıyormuş gibi gösterilmez; aktif bağlantıda
// elektrik mavisi ışık hareket eder, pasif bağlantı düşük parlaklıktadır. Görev ilerlemesi yalnız merkezi çekirdeğin çemberindedir.
import * as THREE from 'three';
import { api, cmd, on } from './api.js';
import { esc } from './hud.js';

const $ = (s, r = document) => r.querySelector(s);
// Şartnamedeki görsel organizasyon → gerçek ajan kimlikleri (gerçek yapı silinmez, eşlenir; kartta gerçek ad görünür)
export const DEPTS = [
  { id: 'arastirma', ad: 'Araştırma', ang: 150, slots: [['Web', 'a01'], ['Kaynak', 'a03'], ['Trend', 'a02'], ['Analiz', 'a04']] },
  { id: 'studyo', ad: 'Stüdyo', ang: 90, slots: [['Senaryo', 'a06'], ['Görsel', 'a09'], ['Ses', 'a08'], ['Montaj', 'a07']] },
  { id: 'finans', ad: 'Finans', ang: 30, slots: [['Piyasa', 'a10'], ['Kripto', 'a11'], ['Risk', 'a12']] },
  { id: 'yazilim', ad: 'Yazılım', ang: -30, slots: [['Mimar', 'a15'], ['Kod', 'a14'], ['Hata', 'a13'], ['Araç', 'a16']] },
  { id: 'kalite', ad: 'Kalite', ang: -90, slots: [['Test', 'a18'], ['Denetim', 'a19'], ['Performans', 'a17']] },
  { id: 'operasyon', ad: 'Operasyon', ang: -150, slots: [['Plan', 'a20'], ['Yürütme', 'a21'], ['Hafıza', 'a22'], ['Yayın', 'a05']] },
];
const STATUS_TR = { idle: 'Boşta', active: 'Çalışıyor', waiting: 'Bekliyor', error: 'Hata', retrying: 'Yeniden deniyor', approval: 'Onay bekliyor', done: 'Tamamlandı' };
const NODE_ID = (i) => i;
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = (t + Math.imul(t ^ t >>> 7, 61 | t)) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
const ease = (x) => { x = Math.max(0, Math.min(1, x)); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const ago = (t) => { if (!t) return 'veri yok'; const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? `${Math.round(s)} sn önce` : s < 3600 ? `${Math.round(s / 60)} dk önce` : `${Math.round(s / 3600)} sa önce`; };

const VEIN_V = /* glsl */`
uniform float uTime, uSeed, uAct;
varying vec2 vUv; varying float vRim;
void main(){
  vUv = uv;
  vec3 p = position + normal*(0.012*sin(uv.x*26.0 + uTime*1.4 + uSeed)*(0.6+uAct));   // organik, nefes alan damar
  vec4 mv = modelViewMatrix*vec4(p,1.0);
  vec3 nv = normalize(normalMatrix*normal);
  vRim = 1.0 - abs(nv.z);
  gl_Position = projectionMatrix*mv;
}`;
const VEIN_F = /* glsl */`
precision highp float;
uniform float uTime, uSeed, uAct, uErr, uMix, uGrow;
varying vec2 vUv; varying float vRim;
void main(){
  float u = vUv.x;
  float g = smoothstep(uGrow, uGrow - 0.06, u);                                          // merkezden dışa doğru büyüme
  float ends = smoothstep(0.0, 0.05, u)*smoothstep(1.0, 0.93, u);
  float rim = 0.35 + 0.65*pow(vRim, 1.2);
  float pk = fract(u*1.6 - uTime*0.5 + uSeed);                                           // damar içinde ilerleyen ışık paketi
  float flow = exp(-pow(pk - 0.5, 2.0)*46.0) + 0.6*exp(-pow(fract(pk+0.5) - 0.5, 2.0)*46.0);
  vec3 dimC = vec3(0.0, 0.30, 0.58);
  vec3 litC = mix(vec3(0.0, 0.549, 1.0), vec3(0.72, 0.92, 1.0), clamp(flow, 0.0, 1.0));
  vec3 c = mix(dimC, litC, uAct);
  c = mix(c, vec3(1.0, 0.25, 0.37), uErr);
  float a = (0.22 + 0.08*sin(u*9.0 + uTime*0.6 + uSeed*3.0) + uAct*(0.40 + 0.9*flow))*rim*ends*g*uMix;
  gl_FragColor = vec4(c, a);
}`;
const CAP_V = /* glsl */`
attribute float aTip; attribute float aVein;
uniform float uAct[40]; uniform float uMix, uGrow;
varying float vA;
void main(){
  float act = uAct[int(aVein)];
  vA = (0.11 + 0.32*act)*pow(1.0 - aTip, 1.3)*uMix*clamp((uGrow - aTip*0.5)*3.0, 0.0, 1.0);
  gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0);
}`;
const CAP_F = /* glsl */`
precision highp float; varying float vA;
void main(){ gl_FragColor = vec4(0.0, 0.62, 1.0, vA); }`;
const NODE_V = /* glsl */`
attribute vec3 aCol; attribute float aSize; attribute float aA;
uniform float uPx, uMix;
varying vec3 vC; varying float vAA;
void main(){ vC = aCol; vAA = aA*uMix; gl_PointSize = aSize*uPx; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }`;
const NODE_F = /* glsl */`
precision highp float; varying vec3 vC; varying float vAA;
void main(){
  float r = length(gl_PointCoord - 0.5)*2.0;
  float core = smoothstep(0.34, 0.12, r), halo = exp(-r*r*5.5)*0.55;
  float a = clamp(core + halo, 0.0, 1.0)*vAA;
  if (r > 1.0 || a < 0.01) discard;
  gl_FragColor = vec4(mix(vC, vec3(1.0), core*0.35), a);
}`;

class Brain {
  constructor(app) {
    this.app = app; this.el = $('#brain'); this.core = app.core;
    this.scene = new THREE.Scene(); this.camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    this.root = new THREE.Group(); this.scene.add(this.root);
    this.mix = 0; this.grow = 0; this.yaw = 0; this.pitch = 0; this.vyaw = 0; this.zoom = 1; this.t = 0;
    this.sel = null; this.hov = null; this.built = false; this.snap = null; this.yapi = null;
    this.nodes = []; this.veins = []; this.vmap = new Map(); this.pulses = new Map(); this.flash = new Map();
    this.lastPoll = 0; this.drag = null; this.sys = false; this.labels = [];
  }

  async build() {
    const r = rng(0xBEEF);
    this.snap = await api('/api/neural').catch(() => ({ hata: 'bağlantı yok' }));
    this.yapi = this.snap.yapi || null;
    const agentsInfo = {}; (this.yapi?.agents || []).forEach((a) => (agentsInfo[a.id] = a));
    this.info = agentsInfo;
    this.channels = this.yapi?.channels || [];
    // --- düğüm yerleşimi (3B, organik)
    const P = []; const nodes = [];
    DEPTS.forEach((d, di) => {
      const th = d.ang * Math.PI / 180, dir = new THREE.Vector3(Math.cos(th), Math.sin(th) * 0.78, 0);
      const hub = dir.clone().multiplyScalar(1.12).add(new THREE.Vector3(0, 0, (r() - 0.5) * 0.5));
      const dn = { kind: 'hub', dept: d.id, ad: d.ad, pos: hub, idx: nodes.length }; nodes.push(dn); d.hub = dn;
      const C = dir.clone().multiplyScalar(2.3).add(new THREE.Vector3(0, 0, (r() - 0.5) * 0.9));
      const tan = new THREE.Vector3(-Math.sin(th), Math.cos(th) * 0.78, 0).normalize();
      const n = d.slots.length, off = r() * 6.28;
      d.slots.forEach(([slot, id], k) => {
        if (!agentsInfo[id] && this.yapi) return;                 // kayıtlı olmayan ajan çizilmez
        const ph = off + (k / n) * 6.2832;
        const p = C.clone().add(tan.clone().multiplyScalar(Math.cos(ph) * 0.78)).add(new THREE.Vector3(0, 0, Math.sin(ph) * 0.78))
          .add(dir.clone().multiplyScalar((r() - 0.35) * 0.55)).add(new THREE.Vector3((r() - 0.5) * 0.18, (r() - 0.5) * 0.18, 0));
        const nd = { kind: 'agent', id, slot, dept: d.id, deptAd: d.ad, pos: p, idx: nodes.length, hubNode: dn }; nodes.push(nd);
        this.nodeById = this.nodeById || {}; this.nodeById[id] = nd;
      });
    });
    this.nodes = nodes; this.nodeById = this.nodeById || {};
    // --- damarlar: gövde (çekirdek→hub), dal (hub→ajan), çapraz (gerçek kanallar)
    const veinDefs = [];
    DEPTS.forEach((d) => {
      veinDefs.push({ key: `T:${d.id}`, type: 'trunk', a: new THREE.Vector3(0, 0, 0).add(d.hub.pos.clone().normalize().multiplyScalar(0.14)), b: d.hub.pos, rad: 0.022, bend: 0.28 });
      nodes.filter((n) => n.kind === 'agent' && n.dept === d.id).forEach((n) => veinDefs.push({ key: `B:${n.id}`, type: 'branch', a: d.hub.pos, b: n.pos, rad: 0.011, bend: 0.32, agent: n.id, dept: d.id }));
    });
    this.channels.filter((c) => c.tur === 'capraz').forEach((c) => {
      const A = this.nodeById[c.a], B = this.nodeById[c.b]; if (!A || !B) return;
      veinDefs.push({ key: `X:${c.a}:${c.b}`, type: 'cross', a: A.pos, b: B.pos, rad: 0.0055, bend: 0.55, ch: c });
    });
    const caps = [], capTip = [], capVein = [];
    veinDefs.slice(0, 39).forEach((vd, vi) => {
      const rr = rng(1000 + vi * 17);
      const a = vd.a.clone(), b = vd.b.clone(), perp = new THREE.Vector3(rr() - 0.5, rr() - 0.5, rr() - 0.5).normalize();
      const mid = a.clone().lerp(b, 0.5), towardC = mid.clone().multiplyScalar(vd.type === 'cross' ? -0.35 : 0.0);
      const c1 = a.clone().lerp(b, 0.33).add(perp.clone().multiplyScalar(vd.bend * (rr() - 0.3))).add(towardC.clone().multiplyScalar(0.5));
      const c2 = a.clone().lerp(b, 0.68).add(perp.clone().multiplyScalar(-vd.bend * (rr() - 0.3))).add(towardC.clone().multiplyScalar(0.5));
      const curve = new THREE.CatmullRomCurve3([a, c1, c2, b]);
      const geo = new THREE.TubeGeometry(curve, 56, vd.rad, 5, false);
      const mat = new THREE.ShaderMaterial({ vertexShader: VEIN_V, fragmentShader: VEIN_F, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
        uniforms: { uTime: { value: 0 }, uSeed: { value: rr() * 6 }, uAct: { value: 0 }, uErr: { value: 0 }, uMix: { value: 0 }, uGrow: { value: 0 } } });
      const mesh = new THREE.Mesh(geo, mat); mesh.frustumCulled = false; this.root.add(mesh);
      const v = { ...vd, curve, mesh, mat, act: 0, tgt: 0, err: 0, index: vi }; this.veins.push(v); this.vmap.set(vd.key, v);
      // kılcal damarlar: gövde ve dallardan ince, ağaç gibi dallanan çıkıntılar
      if (vd.type !== 'cross' || true) {
        const n = vd.type === 'trunk' ? 9 : vd.type === 'branch' ? 6 : 3;
        for (let i = 0; i < n; i++) {
          const t = 0.08 + 0.84 * rr(); let p = curve.getPoint(t); const tg = curve.getTangent(t);
          let dir = new THREE.Vector3(rr() - 0.5, rr() - 0.5, rr() - 0.5).normalize().add(tg.clone().multiplyScalar(0.5)).normalize();
          const len = 0.16 + rr() * 0.32, segs = 3; let tip = 0;
          for (let s = 0; s < segs; s++) {
            const q = p.clone().add(dir.clone().multiplyScalar(len / segs));
            caps.push(p.x, p.y, p.z, q.x, q.y, q.z); capTip.push(tip, tip + 1 / segs); capVein.push(vi, vi); tip += 1 / segs;
            if (s === 1 && rr() > 0.35) {                                   // ikinci düzey dal
              const d2 = dir.clone().add(new THREE.Vector3(rr() - 0.5, rr() - 0.5, rr() - 0.5).multiplyScalar(1.1)).normalize();
              const q2 = q.clone().add(d2.multiplyScalar(len * 0.45));
              caps.push(q.x, q.y, q.z, q2.x, q2.y, q2.z); capTip.push(0.5, 1); capVein.push(vi, vi);
            }
            p = q; dir = dir.add(new THREE.Vector3(rr() - 0.5, rr() - 0.5, rr() - 0.5).multiplyScalar(0.7)).normalize();
          }
        }
      }
    });
    const cg = new THREE.BufferGeometry();
    cg.setAttribute('position', new THREE.Float32BufferAttribute(caps, 3));
    cg.setAttribute('aTip', new THREE.Float32BufferAttribute(capTip, 1));
    cg.setAttribute('aVein', new THREE.Float32BufferAttribute(capVein, 1));
    this.capMat = new THREE.ShaderMaterial({ vertexShader: CAP_V, fragmentShader: CAP_F, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uAct: { value: new Float32Array(40) }, uMix: { value: 0 }, uGrow: { value: 0 } } });
    this.caps = new THREE.LineSegments(cg, this.capMat); this.caps.frustumCulled = false; this.root.add(this.caps);
    // --- düğümler (hücre gövdesi gibi parlayan noktalar)
    const N = nodes.length;
    const pos = new Float32Array(N * 3), col = new Float32Array(N * 3), size = new Float32Array(N), al = new Float32Array(N);
    nodes.forEach((n, i) => { pos.set([n.pos.x, n.pos.y, n.pos.z], i * 3); });
    const ng = new THREE.BufferGeometry();
    ng.setAttribute('position', new THREE.BufferAttribute(pos, 3)); ng.setAttribute('aCol', new THREE.BufferAttribute(col, 3));
    ng.setAttribute('aSize', new THREE.BufferAttribute(size, 1)); ng.setAttribute('aA', new THREE.BufferAttribute(al, 1));
    this.nodeMat = new THREE.ShaderMaterial({ vertexShader: NODE_V, fragmentShader: NODE_F, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending,
      uniforms: { uPx: { value: 1 }, uMix: { value: 0 } } });
    this.nodePts = new THREE.Points(ng, this.nodeMat); this.nodePts.frustumCulled = false; this.root.add(this.nodePts);
    // --- etiketler
    const L = $('#brain-labels'); L.innerHTML = '';
    nodes.forEach((n) => {
      const e = document.createElement('div'); e.className = 'bl' + (n.kind === 'hub' ? ' dept' : ''); e.textContent = n.kind === 'hub' ? n.ad : n.slot; L.appendChild(e); n.label = e;
    });
    this.built = true;
    this.resize();
    this.applySnapshot(this.snap);
  }

  resize() {
    const W = innerWidth, H = innerHeight, fov = 45;
    const Rpx = Math.min(H * 0.49, W * 0.34), ppu = Rpx / 3.3;
    this.camD = (H / 2) / (ppu * Math.tan(fov * Math.PI / 360));
    this.camera.fov = fov; this.camera.aspect = W / H; this.camera.position.set(0, 0, this.camD * this.zoom); this.camera.updateProjectionMatrix();
    if (this.nodeMat) this.nodeMat.uniforms.uPx.value = Math.min(devicePixelRatio || 1, 2);
  }

  // ------------------------------------------------------------------ gerçek veri
  applySnapshot(s) {
    if (!s || s.hata) { this.snap = s; this.showNoEngine(s?.hata); return; }
    this.snap = s; this.showNoEngine(null);
    const lit = new Set(); const active = new Set();
    for (const [id, st] of Object.entries(s.ajanlar || {})) if (st.status === 'active' || st.status === 'retrying') active.add(id);
    for (const cid of (Array.isArray(s.kanal_aktif) ? s.kanal_aktif : Object.keys(s.kanal_aktif || {}))) lit.add(cid);
    this.activeAgents = active; this.litCh = lit;
    for (const v of this.veins) { v.err = 0; }
    for (const id of Object.keys(s.ajanlar || {})) if (s.ajanlar[id].status === 'error') { const v = this.vmap.get(`B:${id}`); if (v) v.err = 1; }
    this.renderCard(); if (this.sys) this.renderSys();
  }
  showNoEngine(msg) {
    let e = $('#brain-noeng'); if (!e) { e = document.createElement('div'); e.id = 'brain-noeng'; e.className = 'empty'; e.style.cssText = 'position:absolute;left:50%;top:70%;transform:translateX(-50%);text-align:center'; this.el.appendChild(e); }
    e.textContent = msg ? `Ajan ağı verisi alınamadı: ${msg}` : ''; e.hidden = !msg;
  }
  onNeural(ev) {
    const e = ev.e || {}, t = e.event_type || '';
    if (t === 'message.sent') {
      const a = e.source_agent_id, b = e.target_agent_id, now = performance.now();
      for (const c of this.channels) if ((c.a === a && c.b === b) || (c.a === b && c.b === a)) this.pulseChannel(c, now + 3500);
    } else if (t.startsWith('agent.')) {
      const ag = this.snap?.ajanlar?.[e.agent_id];
      if (ag) { ag.status = { 'agent.activated': 'active', 'agent.idle': 'idle', 'agent.failed': 'error', 'agent.retrying': 'retrying', 'agent.completed': 'done' }[t] || ag.status; if (t === 'agent.completed') this.flash.set(e.agent_id, performance.now() + 1300); }
      this.applySnapshot(this.snap); this.pollSoon = true;
    } else if (t.startsWith('task.') || t.startsWith('approval.') || t.startsWith('system.')) this.pollSoon = true;
  }
  pulseChannel(c, until) {
    const ids = [];
    if (c.tur === 'ana') { const d = DEPTS.find((x) => x.slots.some(([, id]) => id === c.b) || x.slots.some(([, id]) => id === c.a)); if (d) ids.push(`T:${d.id}`); ids.push(`B:${c.a === 'core' ? c.b : c.a}`); }
    else if (c.tur === 'dal') ids.push(`B:${c.b}`);
    else ids.push(`X:${c.a}:${c.b}`);
    ids.forEach((k) => this.pulses.set(k, until));
  }

  // ------------------------------------------------------------------ geçiş (dalış)
  async enter(prev) {
    const app = this.app; document.body.classList.add('inview'); this.el.hidden = false;
    if (!this.built) await this.build(); else { const s = await api('/api/neural').catch(() => null); if (s) this.applySnapshot(s); }
    this.resize();
    app.diving = true; const Rh = Math.min(innerWidth, innerHeight) * 0.215, Rb = Math.min(innerWidth, innerHeight) * 0.032;
    const t0 = performance.now(), DUR = 1400, L = app.lay;
    app.core.setState('thinking');
    await new Promise((res) => {
      const step = () => {
        const x = (performance.now() - t0) / DUR;
        if (x < 0.55) {                                                  // çekirdek kameranın içine girer
          const e = ease(x / 0.55);
          app.lay = { cx: L.cx + (innerWidth / 2 - L.cx) * e, cy: L.cy + (innerHeight / 2 - L.cy) * e, r: Rh * (1 + 9 * e), D: 5 - 4.1 * e };
          this.mix = 0; this.grow = 0;
        } else {                                                          // ağ içeriden dışa organik büyür, çekirdek merkezde küçülür
          const e = ease((x - 0.55) / 0.45);
          app.lay = { cx: innerWidth / 2, cy: innerHeight / 2, r: Rh * 10 - (Rh * 10 - Rb) * e, D: 0.9 + 4.1 * e };
          this.mix = Math.min(1, e * 1.5); this.grow = Math.min(1.15, e * 1.2);
        }
        app.applyLayout(app.lay);
        if (x < 1) requestAnimationFrame(step); else res();
      };
      step();
    });
    this.mix = 1; this.grow = 1.2; app.diving = false; app.layT = { cx: innerWidth / 2, cy: innerHeight / 2, r: Rb, D: 5 }; app.lay = app.layT; app.applyLayout(app.lay);
    this.el.classList.add('show'); this.bind(); this.pollSoon = true; app.core.setState(app.s.durum || 'idle');
  }
  async leave(next) {
    const app = this.app; this.unbind(); this.el.classList.remove('show'); this.hideCard();
    app.diving = true; const Rh = Math.min(innerWidth, innerHeight) * 0.215, Rb = Math.min(innerWidth, innerHeight) * 0.032;
    const t0 = performance.now(), DUR = 1000, tgt = { cx: innerWidth / 2, cy: innerHeight * 0.46, r: Rh };
    document.body.classList.remove('inview');
    await new Promise((res) => {
      const step = () => {
        const x = Math.min(1, (performance.now() - t0) / DUR), e = ease(x);
        this.mix = 1 - Math.min(1, e * 1.6); this.grow = 1.2 - e * 1.2;
        app.lay = { cx: innerWidth / 2 + (tgt.cx - innerWidth / 2) * e, cy: innerHeight / 2 + (tgt.cy - innerHeight / 2) * e, r: Rb + (tgt.r - Rb) * e, D: 5 };
        app.applyLayout(app.lay);
        if (x < 1) requestAnimationFrame(step); else res();
      };
      step();
    });
    this.mix = 0; app.diving = false; app.lay = { ...tgt, D: 5 }; app.layT = app.lay; app.applyLayout(app.lay); this.el.hidden = true;
  }

  // ------------------------------------------------------------------ etkileşim
  bind() {
    if (this._b) return; this._b = true;
    this._md = (e) => { if (e.target.closest('#agentCard,#brain-sys,.chip')) return; this.drag = { x: e.clientX, y: e.clientY, moved: 0 }; };
    this._mm = (e) => {
      if (this.drag) { const dx = e.clientX - this.drag.x, dy = e.clientY - this.drag.y; this.drag.moved += Math.abs(dx) + Math.abs(dy); this.yaw += dx * 0.004; this.pitch = Math.max(-0.7, Math.min(0.7, this.pitch + dy * 0.003)); this.drag.x = e.clientX; this.drag.y = e.clientY; }
      this.hov = this.pick(e.clientX, e.clientY, 22);
    };
    this._mu = (e) => { if (this.drag && this.drag.moved < 6) { const n = this.pick(e.clientX, e.clientY, 24); if (n && n.kind === 'agent') this.select(n.id); else if (!e.target.closest('#agentCard')) this.select(null); } this.drag = null; };
    this._wh = (e) => { this.zoom = Math.max(0.6, Math.min(1.6, this.zoom * (1 + e.deltaY * 0.0008))); this.resize(); };
    this.el.addEventListener('mousedown', this._md); addEventListener('mousemove', this._mm); addEventListener('mouseup', this._mu); this.el.addEventListener('wheel', this._wh, { passive: true });
    $('#brain-back').onclick = () => this.app.go('home');
    $('#brain-sysbtn').onclick = () => { this.sys = !this.sys; this.renderSys(); };
    this._neural = (ev) => this.onNeural(ev); on('neural', this._neural);
  }
  unbind() { this._b = false; this.el.removeEventListener('mousedown', this._md); removeEventListener('mousemove', this._mm); removeEventListener('mouseup', this._mu); this.el.removeEventListener('wheel', this._wh); }
  pick(x, y, rad) {
    let best = null, bd = rad;
    for (const n of this.nodes) { if (!n.sx) continue; const d = Math.hypot(n.sx - x, n.sy - y); if (d < bd) { bd = d; best = n; } }
    return best;
  }
  select(id) { this.sel = id; if (id) { this.card = id; this.renderCard(); } else this.hideCard(); }
  hideCard() { $('#agentCard').hidden = true; this.sel = null; this.card = null; }

  renderCard() {
    const id = this.card; if (!id) return;
    const s = this.snap, st = s?.ajanlar?.[id] || {}, info = this.info?.[id] || {}, node = this.nodeById?.[id];
    const task = (s?.gorevler || []).find((t) => t.id === st.task_id);
    const el = $('#agentCard'); el.hidden = false;
    const row = (k, v, err) => `<div class="row${err ? ' err' : ''}"><i>${k}</i><b>${esc(v || 'veri yok')}</b></div>`;
    el.innerHTML = `<h3>${esc(node?.slot || id)}</h3><h4>${esc(node?.deptAd || '')} · ${esc(info.ad || id)}</h4>`
      + row('Durum', STATUS_TR[st.status] || st.status, st.status === 'error')
      + row('Uzmanlık', info.uzmanlik)
      + row('Mevcut görev', task ? task.title : (st.task_id ? 'görev ' + st.task_id : 'yok'))
      + row('Adım', st.step) + row('Şu an', [st.tool, st.api].filter(Boolean).join(' · '))
      + row('Son işlem', st.last_result ? `${st.last_result} (${ago(st.last_at)})` : '')
      + row('Hata', st.last_error || 'yok', !!st.last_error)
      + row('Tamamlanan / başarısız', `${st.done || 0} / ${st.failed || 0}`);
  }

  async renderSys() {
    const box = $('#brain-sys'); box.hidden = !this.sys; if (!this.sys) return;
    const s = this.snap || {};
    const T = { calisiyor: 'çalışıyor', bekliyor: 'bekliyor', duraklatildi: 'duraklatıldı', tamamlandi: 'tamamlandı', basarisiz: 'başarısız', iptal: 'iptal', kota: 'kota bekliyor', onay: 'onay bekliyor' };
    const tasks = (s.gorevler || []).map((t) => `<div class="row" style="flex-direction:column;align-items:stretch;gap:3px"><div style="display:flex;justify-content:space-between;gap:8px"><span>${esc(t.title)}</span><i>${esc(T[t.state] || t.state)}</i></div>`
      + `<div style="display:flex;gap:6px;margin:3px 0 2px"><button class="btn" data-a="${t.state === 'duraklatildi' ? 'resume' : 'pause'}" data-t="${esc(t.id)}">${t.state === 'duraklatildi' ? 'Devam' : 'Duraklat'}</button><button class="btn warn" data-a="cancel" data-t="${esc(t.id)}">İptal</button></div></div>`).join('') || '<div class="empty">Çalışan görev yok.</div>';
    const appr = (s.onaylar || []).map((a) => `<div class="row" style="flex-direction:column;align-items:stretch"><span>${esc(a.title || a.action || a.id)}</span><div style="display:flex;gap:6px;margin:4px 0"><button class="btn ok" data-a="approve" data-i="${esc(a.id)}">Onayla</button><button class="btn warn" data-a="deny" data-i="${esc(a.id)}">Reddet</button></div></div>`).join('');
    const inc = (s.olaylar || []).slice(0, 6).map((o) => `<div class="row"><span>${esc(o.func || o.signature || 'olay')}</span><i>${esc(o.state || '')}</i></div>`).join('') || '<div class="empty">Kayıtlı hata olayı yok.</div>';
    const b = s.butce || {}, sy = s.sayaclar || {};
    box.innerHTML = `<h3>Genel</h3><div class="row"><i>Durum</i><span>${esc(sy.genel_durum || 'veri yok')}</span></div><div class="row"><i>Aktif ajan</i><span>${sy.aktif_ajan ?? 'veri yok'}</span></div>`
      + `<h3>Görev kuyruğu</h3>${tasks}<div style="display:flex;gap:6px;margin:8px 0"><button class="btn" data-a="pause_all">Hepsini duraklat</button><button class="btn warn" data-a="estop">Acil durdur</button><button class="btn" data-a="release">Serbest bırak</button></div>`
      + (appr ? `<h3>Onay bekleyen</h3>${appr}` : '') + `<h3>Hata olayları</h3>${inc}`
      + `<h3>Kota</h3><div class="row"><i>Gemini (Neural) bugün</i><span>${b.gemini_neural ?? 'veri yok'} / ${b.gunluk_sinir ?? '—'}</span></div>`
      + (b.kota_bekleme_s ? `<div class="row err"><i>Kota beklemesi</i><span>${b.kota_bekleme_s} sn</span></div>` : '')
      + `<div class="empty" style="font-size:11px">${esc(b.olculmeyen || '')}</div>`;
    box.querySelectorAll('[data-a]').forEach((x) => (x.onclick = async () => { const r = await cmd(x.dataset.a, { task_id: x.dataset.t, id: x.dataset.i }); if (r.mesaj) this.app.hud.flash(r.mesaj); this.pollSoon = true; }));
  }

  // ------------------------------------------------------------------ çizim
  frame(dt, now) {
    if (this.mix < 0.002 && this.app.view !== 'brain') return;
    this.t += dt;
    if (!this.built) return;
    if (!this.drag) { this.yaw += dt * 0.035; }
    this.root.rotation.y = Math.sin(this.yaw) * 0.45; this.root.rotation.x = this.pitch;
    this.root.updateMatrixWorld(true);
    const pnow = performance.now();
    // gerçek aktiflik → damar hedefleri
    for (const v of this.veins) {
      let tg = 0;
      const until = this.pulses.get(v.key); if (until && until > pnow) tg = 1;
      if (v.type === 'trunk') { const d = DEPTS.find((x) => `T:${x.id}` === v.key); if (d && d.slots.some(([, id]) => this.activeAgents?.has(id))) tg = 1; }
      if (v.type === 'branch' && this.activeAgents?.has(v.agent)) tg = 1;
      if (v.ch && this.litCh?.has(v.ch.id)) tg = 1;
      v.tgt = tg; v.act += (tg - v.act) * (1 - Math.exp(-dt / (tg ? 0.18 : 0.6)));
      const U = v.mat.uniforms; U.uTime.value = this.t; U.uAct.value = v.act; U.uErr.value += (v.err - U.uErr.value) * 0.1; U.uMix.value = this.mix; U.uGrow.value = this.grow;
      this.capMat.uniforms.uAct.value[v.index] = v.act;
    }
    this.capMat.uniforms.uMix.value = this.mix; this.capMat.uniforms.uGrow.value = this.grow; this.nodeMat.uniforms.uMix.value = this.mix;
    // düğüm görünümü (gerçek durum)
    const g = this.nodePts.geometry, C = g.getAttribute('aCol'), S = g.getAttribute('aSize'), A = g.getAttribute('aA');
    this.nodes.forEach((n, i) => {
      let col = [0.17, 0.5, 0.82], size = 20, a = 0.6;
      if (n.kind === 'hub') { col = [0.0, 0.4, 0.8]; size = 9; a = 0.5; }
      else {
        const st = this.snap?.ajanlar?.[n.id]?.status || 'idle';
        const ph = 0.5 + 0.5 * Math.sin(this.t * 3.2 + i);
        if (st === 'active' || st === 'retrying') { col = [0.21, 0.78, 1.0]; size = 28 + 5 * ph; a = 1.0; }
        else if (st === 'waiting' || st === 'approval') { col = [0.72, 0.92, 1.0]; size = 22 + 3 * ph; a = 0.6 + 0.3 * ph; }
        else if (st === 'error') { col = [1.0, 0.25, 0.37]; size = 26 + 3 * ph; a = 0.95; }
        if ((this.flash.get(n.id) || 0) > pnow) { col = [0.19, 1.0, 0.65]; size = 30; a = 1; }
        if (this.sel === n.id) { size += 7; a = 1; }
        if (this.hov === n) size += 4;
      }
      C.setXYZ(i, ...col); S.setX(i, size); A.setX(i, a);
    });
    C.needsUpdate = S.needsUpdate = A.needsUpdate = true;
    // etiketler
    const v3 = new THREE.Vector3(), W = innerWidth, H = innerHeight;
    for (const n of this.nodes) {
      v3.copy(n.pos).applyMatrix4(this.root.matrixWorld).project(this.camera);
      n.sx = (v3.x * 0.5 + 0.5) * W; n.sy = (-v3.y * 0.5 + 0.5) * H;
      const off = n.kind === 'hub' ? -20 : 20;
      n.label.style.transform = `translate(${n.sx}px,${n.sy + off}px) translate(-50%,-50%)`; n.label.style.left = '0'; n.label.style.top = '0';
      n.label.style.opacity = this.mix;
      n.label.classList.toggle('sel', this.sel === n.id); n.label.classList.toggle('hov', this.hov === n);
    }
    if ((this.pollSoon && now - this.lastPoll > 700) || now - this.lastPoll > 4000) {
      if (this.app.view === 'brain') { this.lastPoll = now; this.pollSoon = false; api('/api/neural').then((s) => this.applySnapshot(s)).catch(() => {}); }
    }
    this.app.core.renderer.render(this.scene, this.camera);
  }
}
export default (app) => new Brain(app);
