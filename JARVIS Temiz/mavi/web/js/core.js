// LIVING CORE — GPU hızlandırmalı parçacık çekirdeği (WebGL, three.js Points + özel shader).
// * Yüksek kalitede TAM 40.000 parçacık; her parçacığın gerçek 3B koordinatı ve bağımsız hareketi vardır.
// * Parçacık BOYUTU sabittir: yarıçap 0.46 CSS pikseli (cihaz piksel oranına göre ölçeklenir). Hiçbir durumda büyümez;
//   görünürlük yalnız parlaklık/renk/opaklıkla artırılır.
// * Küre içinde çizgi/şerit/enerji bandı YOK; yalnız parçacıklar. Dışta yalnız ince çember (ring.js, SVG).
// * 13 durum fiziksel parçacık hareketiyle ayrışır ve YUMUŞAK geçilir (her uniform üstel yumuşatılır).
import * as THREE from 'three';

export const N_MAX = 40000;
export const POINT_RADIUS_CSS = 0.46;
export const QUALITY = { yuksek: 40000, orta: 20000, dusuk: 8000 };
export const TINT = { error: [1.0, 0.251, 0.373], success: [0.188, 1.0, 0.647], none: [1, 1, 1] };

const VERT = /* glsl */`
precision highp float;
attribute vec4 aRnd; attribute float aIndex;
uniform float uTime, uCount, uTotal, uSpread, uRotY, uBreath, uBreathPh, uNoise, uNoiseT, uContract, uVoice, uSwirlA, uMultiA, uMulti,
              uScan, uScanC, uCam, uJitter, uScatter, uPointPx, uCamD, uGain, uTintAmt, uAlpha;
uniform vec3 uScanDir, uTint;
varying vec3 vCol; varying float vA;
float h11(float x){ return fract(sin(x*127.1)*43758.5453); }
vec3 rotAxis(vec3 v, vec3 k, float a){ float c=cos(a), s=sin(a); return v*c + cross(k,v)*s + k*dot(k,v)*(1.0-c); }
void main(){
  vec3 aDir = position;
  float vis = clamp(uCount - aIndex, 0.0, 1.0);
  float ph = aRnd.y*6.2831853;
  float h2 = h11(aRnd.y*91.7 + 1.3);
  float rad = (h2 < 0.72) ? (1.0 - 0.055*aRnd.x*aRnd.x) : (0.18 + 0.78*pow(aRnd.x, 0.45));   // ince kabuk + iç hacim = derinlik
  vec3 p = aDir*rad;
  p = rotAxis(p, vec3(0.0,1.0,0.0), uSwirlA*(1.15-rad)*1.6);                                   // iç burgu (içte daha hızlı)
  if (uMulti > 0.001) {                                                                          // çok yönlü dönüşler
    vec3 ax = normalize(vec3(h11(aRnd.y*3.1)-0.5, h11(aRnd.y*7.7)-0.5, h11(aRnd.y*5.3)-0.5) + vec3(0.001));
    p = rotAxis(p, ax, uMultiA*(aRnd.z-0.35)*2.2*uMulti);
  }
  p = rotAxis(p, vec3(0.0,1.0,0.0), uRotY);                                                      // genel yumuşak dönüş
  float t = uTime*uNoiseT;
  p += uNoise*vec3(sin(p.y*5.0+t+ph), sin(p.z*5.0+t*1.13+ph*1.7), sin(p.x*5.0+t*0.87+ph*2.3)); // organik akış
  p *= 1.0 + uBreath*sin(uBreathPh) - uContract*(0.4+0.6*aRnd.x);                                // nefes / merkeze yönelme
  float lat = dot(aDir, vec3(0.0,1.0,0.0));
  p += aDir*uVoice*(0.06*sin(ph*7.0+uTime*13.0) + 0.05*sin(lat*7.0 - uTime*9.0 + aRnd.z*3.0))*rad; // ses genliği
  float sd = dot(aDir, uScanDir);
  float band = exp(-pow((sd-uScanC)*3.2, 2.0));
  p += aDir*uScan*band*0.07;                                                                     // ekran taraması (çizgi yok)
  p.xy *= 1.0 + uCam*0.03*sin(uTime*2.6 + length(aDir.xy)*7.0);                                  // kamera algısı: diyafram
  float jt = floor(uTime*28.0);
  p += uJitter*0.028*(vec3(h11(aRnd.y*13.7+jt), h11(aRnd.y*29.1+jt*1.7), h11(aRnd.y*7.3+jt*2.3)) - 0.5); // hata titremesi
  vec3 sp = aDir*(1.6+1.2*aRnd.z) + 0.4*vec3(sin(ph), cos(ph*1.3), sin(ph*0.7));
  p = mix(p, sp, uScatter);                                                                      // dağılma / toparlanma
  float rank = aIndex/uTotal;                                                                    // doğuş: merkezden yayılma
  float ex = clamp(uSpread*1.35 - rank*0.35, 0.0, 1.0);
  ex = ex*ex*(3.0-2.0*ex);
  vec3 cl = aDir*(0.012 + 0.07*aRnd.z);
  cl = rotAxis(cl, vec3(0.0,1.0,0.0), uTime*(0.9+aRnd.z*1.6) + ph);
  p = mix(cl, rotAxis(p, vec3(0.0,1.0,0.0), (1.0-ex)*2.4), ex);
  vec4 mv = modelViewMatrix*vec4(p, 1.0);
  gl_Position = projectionMatrix*mv;
  float dn = clamp((-mv.z - (uCamD-1.0))/2.0, 0.0, 1.0);
  float sz = max(uPointPx, 1.0);
  gl_PointSize = sz;                                    // SABİT boyut (durumdan bağımsız)
  float cov = (uPointPx*uPointPx)/(sz*sz);
  vec3 cE = vec3(0.0,0.549,1.0), cN = vec3(0.208,0.776,1.0), cI = vec3(0.722,0.918,1.0);
  float cr = aRnd.w;
  vec3 c = cr < 0.5 ? cE : (cr < 0.93 ? mix(cE, cN, (cr-0.5)/0.43) : cI);
  float focus = uCam*smoothstep(0.55, 1.0, aDir.z)*0.8;
  float boost = uGain*mix(1.0, 0.5, dn)*(1.0 + uScan*band*0.9)*(1.0 + focus);   // parlaklık opaklıkla artar; renk tonu (#008CFF) bozulmaz
  c = mix(c, uTint*(0.4 + 0.6*dot(c, vec3(0.333))), uTintAmt);
  vCol = c;
  vA = min(1.0, vis*uAlpha*cov*boost);
}`;
const FRAG = /* glsl */`
precision highp float;
varying vec3 vCol; varying float vA;
void main(){
  float r = length(gl_PointCoord - 0.5)*2.0;
  float a = smoothstep(1.25, 0.45, r)*vA;
  if (a < 0.004) discard;
  gl_FragColor = vec4(vCol, a);
}`;

function mulberry32(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

// Durum başına hedef parametreler (Gemini ve JARVIS olaylarından gelir; rastgele zamanlayıcı yok)
export const STATE_PARAMS = {
  idle:      { spin: 0.10, breath: 0.012, rate: 1.1, noise: 0.008, nt: 0.35, contract: 0.00, swirl: 0.00, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.00 },
  listening: { spin: 0.14, breath: 0.020, rate: 1.9, noise: 0.010, nt: 0.55, contract: 0.07, swirl: 0.15, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.10 },
  speaking:  { spin: 0.18, breath: 0.008, rate: 1.4, noise: 0.012, nt: 0.70, contract: 0.00, swirl: 0.10, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.15 },
  thinking:  { spin: 0.45, breath: 0.010, rate: 2.2, noise: 0.020, nt: 1.10, contract: 0.03, swirl: 1.30, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.10 },
  deep:      { spin: 0.65, breath: 0.012, rate: 2.6, noise: 0.030, nt: 1.60, contract: 0.05, swirl: 2.10, multi: 1, scan: 0, cam: 0, jitter: 0, gain: 1.20 },
  task:      { spin: 0.32, breath: 0.022, rate: 3.2, noise: 0.015, nt: 0.90, contract: 0.02, swirl: 0.50, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.15 },
  camera:    { spin: 0.08, breath: 0.010, rate: 1.2, noise: 0.006, nt: 0.45, contract: 0.00, swirl: 0.00, multi: 0, scan: 0, cam: 1, jitter: 0, gain: 1.10 },
  screen:    { spin: 0.06, breath: 0.008, rate: 1.0, noise: 0.007, nt: 0.45, contract: 0.00, swirl: 0.00, multi: 0, scan: 1, cam: 0, jitter: 0, gain: 1.10 },
  error:     { spin: 0.04, breath: 0.006, rate: 1.0, noise: 0.018, nt: 1.40, contract: 0.00, swirl: 0.00, multi: 0, scan: 0, cam: 0, jitter: 1, gain: 1.00 },
  repair:    { spin: 0.22, breath: 0.014, rate: 1.6, noise: 0.014, nt: 0.90, contract: 0.00, swirl: 1.00, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.10 },
  success:   { spin: 0.14, breath: 0.030, rate: 4.0, noise: 0.008, nt: 0.50, contract: 0.00, swirl: 0.20, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.25 },
  sleep:     { spin: 0.04, breath: 0.004, rate: 0.6, noise: 0.004, nt: 0.20, contract: 0.00, swirl: 0.00, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 0.9 },
  waking:    { spin: 0.30, breath: 0.020, rate: 2.0, noise: 0.012, nt: 0.80, contract: 0.00, swirl: 0.80, multi: 0, scan: 0, cam: 0, jitter: 0, gain: 1.10 },
};
const TINT_OF = { error: 'error', success: 'success' };

export class Core {
  constructor(canvas) {
    this.canvas = canvas;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false, powerPreference: 'high-performance', stencil: false, depth: false });
    this.renderer.setClearColor(0x000000, 1);
    this.renderer.autoClear = false;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(30, 1, 0.01, 50);
    this.layout = { cx: 0, cy: 0, r: 200, D: 5 };
    this.state = 'idle';
    this.cur = { ...STATE_PARAMS.idle, scatter: 0, tint: 0 };
    this.rotY = 0; this.swirlA = 0; this.multiA = 0; this.breathPh = 0;
    this.voice = 0; this.voiceT = 0;
    this.maxCount = N_MAX; this.quality = 'yuksek'; this.qualityMode = 'auto';
    this.visK = 1; this.visT = 1;                     // uyku/uyanma görünürlüğü (0 = tüm parçacıklar yok)
    this.genesis = null;                              // {count, spread} verilirse doğrudan kullanılır
    this.scanDir = new THREE.Vector3(1, 0, 0); this._scanTo = new THREE.Vector3(1, 0, 0); this._scanAt = 0;
    this.time = 0;
    this.frameMs = 16; this.slowFrames = 0; this.onQuality = null;
    this._build();
    this.resize();
  }

  _build() {
    const rnd = mulberry32(0xA11CE5);
    const dir = new Float32Array(N_MAX * 3), r4 = new Float32Array(N_MAX * 4), idx = new Float32Array(N_MAX);
    for (let i = 0; i < N_MAX; i++) {
      // eşit dağılımlı yön (Marsaglia): her alt küme de küreyi eşit kaplar → kalite azaltma ve doğuş düzgün olur
      let x, y, z, s;
      do { x = rnd() * 2 - 1; y = rnd() * 2 - 1; s = x * x + y * y; } while (s >= 1 || s === 0);
      const k = 2 * Math.sqrt(1 - s); x *= k; y *= k; z = 1 - 2 * s;
      dir[i * 3] = x; dir[i * 3 + 1] = y; dir[i * 3 + 2] = z;
      r4[i * 4] = rnd(); r4[i * 4 + 1] = rnd(); r4[i * 4 + 2] = rnd(); r4[i * 4 + 3] = rnd();
      idx[i] = i;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(dir, 3));
    g.setAttribute('aRnd', new THREE.BufferAttribute(r4, 4));
    g.setAttribute('aIndex', new THREE.BufferAttribute(idx, 1));
    this.geometry = g;
    const U = (v) => ({ value: v });
    this.uniforms = {
      uTime: U(0), uCount: U(0), uTotal: U(N_MAX), uSpread: U(1), uRotY: U(0), uBreath: U(0), uBreathPh: U(0), uNoise: U(0), uNoiseT: U(0.4),
      uContract: U(0), uVoice: U(0), uSwirlA: U(0), uMultiA: U(0), uMulti: U(0), uScan: U(0), uScanC: U(0), uCam: U(0), uJitter: U(0),
      uScatter: U(0), uPointPx: U(1), uCamD: U(5), uGain: U(1.3), uTintAmt: U(0), uAlpha: U(1),
      uScanDir: U(new THREE.Vector3(1, 0, 0)), uTint: U(new THREE.Vector3(1, 1, 1)),
    };
    this.material = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: FRAG, uniforms: this.uniforms, transparent: true, depthTest: false, depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    this.points = new THREE.Points(g, this.material);
    this.points.frustumCulled = false;
    this.scene.add(this.points);
    this.setQuality('auto');
  }

  /** Parçacık sayısı: kalite sınırı ve görünürlük uygulanır; yalnız çizilen aralık (drawRange) değişir. */
  setQuality(mode) {
    const wasAuto = this.qualityMode === 'auto';
    this.qualityMode = mode;
    if (mode !== 'auto') this.quality = QUALITY[mode] ? mode : 'yuksek';
    else if (!wasAuto || !this.quality) this.quality = 'yuksek';                 // otomatiğe dönünce yüksekten başlar (otomatik düşüş sürer)
    this.maxCount = QUALITY[this.quality];
    this.geometry.setDrawRange(0, this.maxCount);
    this.slowFrames = 0;
  }

  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.dpr = dpr;
    this.renderer.setPixelRatio(dpr);
    const w = window.innerWidth, h = window.innerHeight;
    this.renderer.setSize(w, h, false);
    this.W = w; this.H = h;
    // Parçacık yarıçapı 0.46 CSS px → çap cihaz pikseli = 2 × 0.46 × dpr (her ölçekte AYNI)
    this.uniforms.uPointPx.value = 2 * POINT_RADIUS_CSS * dpr;
    this._applyLayout();
  }

  /** Kürenin ekran konumu ve yarıçapı (CSS px). D: kamera mesafesi (dalış geçişinde küçülür). */
  setLayout(cx, cy, r, D = 5) {
    this.layout = { cx, cy, r, D };
    this._applyLayout();
  }
  _applyLayout() {
    const { cx, cy, r, D } = this.layout, W = this.W || 1, H = this.H || 1;
    const cam = this.camera;
    cam.aspect = W / H;
    cam.position.set(0, 0, D);
    cam.fov = 2 * Math.atan((H / 2) / (Math.max(r, 1) * D)) * 180 / Math.PI;
    cam.near = 0.01; cam.far = D + 3;
    cam.setViewOffset(W, H, W / 2 - cx, H / 2 - cy, W, H);
    cam.updateProjectionMatrix();
    this.uniforms.uCamD.value = D;
    // küçük küre (beyin/stüdyo) aynı 40.000 parçacığı barındırır: parçacık boyutu SABİT kalır, yoğunluk beyaz lekeye dönmesin diye parlaklık alanla orantılı azalır
    const Rh = Math.min(W, H) * 0.215;
    this.uniforms.uAlpha.value = Math.max(0.02, Math.min(1, 2.5 * Math.pow(r / Rh, 2)));
  }

  setState(name) { if (STATE_PARAMS[name]) this.state = name; }
  setVoice(level) { this.voiceT = Math.max(0, Math.min(1, level)); }
  setVisible(on) { this.visT = on ? 1 : 0; }

  update(dt) {
    dt = Math.min(dt, 0.1);
    this.time += dt;
    const P = STATE_PARAMS[this.state] || STATE_PARAMS.idle, c = this.cur, U = this.uniforms;
    const k = 1 - Math.exp(-dt / 0.45);                                       // geçişler keskin değil, yumuşak
    for (const key of ['spin', 'breath', 'rate', 'noise', 'nt', 'contract', 'swirl', 'multi', 'scan', 'cam', 'jitter', 'gain']) c[key] += (P[key] - c[key]) * k;
    const tintT = TINT_OF[this.state] ? 0.88 : 0;
    c.tint += (tintT - c.tint) * (1 - Math.exp(-dt / 0.3));
    if (TINT_OF[this.state]) U.uTint.value.fromArray(TINT[TINT_OF[this.state]]);
    // durum içi canlı modülasyon (gerçek olaya bağlı; zamanlayıcı yalnız fiziksel salınım içindir)
    let scatterT = 0, jit = c.jitter;
    if (this.state === 'repair') scatterT = 0.28 * (0.5 + 0.5 * Math.sin(this.time * 1.1));      // toparlanan hareketler
    if (this.state === 'error') jit = c.jitter * (0.75 + 0.25 * Math.sin(this.time * 17));
    this.visK += (this.visT - this.visK) * (1 - Math.exp(-dt / (this.visT ? 0.6 : 0.32)));
    if (this.visT === 0 && this.visK < 0.0015) this.visK = 0;                    // uykuda tüm parçacıklar TAMAMEN kaybolur
    if (this.visT === 1 && this.visK > 0.9995) this.visK = 1;
    const sleepScatter = (1 - this.visK) * 1.0;
    c.scatter = scatterT;
    // ses genliği: hızlı atak, yavaş bırakma
    this.voice += (this.voiceT - this.voice) * (1 - Math.exp(-dt / (this.voiceT > this.voice ? 0.04 : 0.16)));
    this.rotY += dt * c.spin; this.swirlA += dt * c.swirl; this.multiA += dt * (0.8 + 1.4 * c.multi); this.breathPh += dt * c.rate;
    if (this.state === 'screen' && this.time - this._scanAt > 1.3) {                                  // farklı yönlerde tarama
      this._scanAt = this.time;
      this._scanTo.set(Math.random() * 2 - 1, Math.random() * 2 - 1, Math.random() * 2 - 1).normalize();
    }
    this.scanDir.lerp(this._scanTo, 1 - Math.exp(-dt / 0.35)).normalize();
    U.uTime.value = this.time; U.uRotY.value = this.rotY; U.uSwirlA.value = this.swirlA; U.uMultiA.value = this.multiA;
    U.uBreath.value = c.breath; U.uBreathPh.value = this.breathPh; U.uNoise.value = c.noise; U.uNoiseT.value = c.nt;
    U.uContract.value = c.contract; U.uVoice.value = this.voice; U.uMulti.value = c.multi;
    U.uScan.value = c.scan; U.uScanC.value = Math.sin(this.time * 1.4) * 0.9; U.uScanDir.value.copy(this.scanDir);
    U.uCam.value = c.cam; U.uJitter.value = jit; U.uGain.value = 1.55 * c.gain;
    U.uTintAmt.value = c.tint; U.uScatter.value = Math.max(c.scatter, sleepScatter);
    if (this.genesis) { U.uCount.value = Math.min(this.maxCount, this.genesis.count); U.uSpread.value = this.genesis.spread; }
    else { U.uCount.value = this.maxCount * this.visK; U.uSpread.value = 1; }
    this._watch(dt);
  }

  /** Düşük donanımda otomatik kalite azaltma (yalnız auto modda; geri yükseltme yok → salınım olmaz). */
  _watch(dt) {
    this.frameMs += (dt * 1000 - this.frameMs) * 0.05;
    if (this.qualityMode !== 'auto' || this.genesis || this.visK < 0.99) return;
    if (this.frameMs > 24) this.slowFrames += dt; else this.slowFrames = Math.max(0, this.slowFrames - dt * 2);   // süre tabanlı: çok yavaşta da ~2,5 sn'de tepki
    if (this.slowFrames > 2.5 && this.quality !== 'dusuk') {
      this.quality = this.quality === 'yuksek' ? 'orta' : 'dusuk';
      this.maxCount = QUALITY[this.quality]; this.geometry.setDrawRange(0, this.maxCount); this.slowFrames = 0;
      if (this.onQuality) this.onQuality(this.quality, this.frameMs);
    }
  }

  render(clear = true) {
    if (clear) this.renderer.clear(true, false, false);
    this.renderer.render(this.scene, this.camera);
  }

  /** Testler için: gerçek uniform değerleri. */
  debug() {
    const U = this.uniforms, gl = this.renderer.getContext();
    return { pointPx: U.uPointPx.value, dpr: this.dpr, radiusCss: U.uPointPx.value / 2 / this.dpr, count: U.uCount.value, drawRange: this.geometry.drawRange.count,
      quality: this.quality, state: this.state, voice: U.uVoice.value, gain: U.uGain.value, tint: U.uTintAmt.value, scatter: U.uScatter.value,
      spread: U.uSpread.value, jitter: U.uJitter.value, scan: U.uScan.value, cam: U.uCam.value, multi: U.uMulti.value, contract: U.uContract.value,
      swirl: this.cur.swirl, noise: U.uNoise.value, spin: this.cur.spin, totalParticles: N_MAX, attrCount: this.geometry.getAttribute('position').count,
      glVersion: gl.getParameter(gl.VERSION), frameMs: this.frameMs };
  }
}
