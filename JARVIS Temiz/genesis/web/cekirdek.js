// Living Core: 40.000 mikro parçacıklı 3B küre (WebGL2, tüm hareket GPU'da; CPU kare başına yalnız ~30 uniform yazar).
// Parçacık yarıçapı ≈0,46 CSS px (DPI'ye göre); görünürlük boyutla değil parlaklık/opaklıkla ayarlanır.
// Durumlar ağırlıklarla karışır (yumuşak geçiş); dönüş/burgu açıları CPU'da integre edilir (hız değişince sıçrama yok).

const VS = `#version 300 es
precision highp float;
in vec4 aSeed;      // 4 bağımsız rastgele [0,1)
in float aBirth;    // açılışta doğduğu an (sn)
uniform float uT, uSpin, uSwirl, uSwirl2, uGen, uGenScale, uDissolve, uZoom;
uniform float uListen, uSpeak, uAmp, uThink, uDeep, uTask, uCam, uScreen, uErr, uRepair, uBreath;
uniform vec3 uScanAxis;
uniform vec2 uRes;      // tuval (aygıt piksel)
uniform vec2 uCenter;   // çekirdek merkezi (aygıt piksel)
uniform float uR;       // küre yarıçapı (aygıt piksel)
uniform float uDpr, uBright;
out float vA;
out float vFront;
out float vHeat;

vec3 rotY(vec3 p, float a){ float c=cos(a), s=sin(a); return vec3(c*p.x+s*p.z, p.y, -s*p.x+c*p.z); }
vec3 rotX(vec3 p, float a){ float c=cos(a), s=sin(a); return vec3(p.x, c*p.y-s*p.z, s*p.y+c*p.z); }
vec3 rotAxis(vec3 p, vec3 k, float a){ float c=cos(a), s=sin(a); return p*c + cross(k,p)*s + k*dot(k,p)*(1.0-c); }
float wave(vec3 p, float t){
  return sin(p.x*2.1+t*1.3)*sin(p.y*2.7-t*1.1)*sin(p.z*2.3+t*0.9)
       + 0.5*sin(p.x*4.3-t*1.7+p.z*3.1)*sin(p.y*3.9+t*1.4);
}

void main(){
  // yön: küre üzerinde düzgün dağılım; yarıçap: yoğun kabuk + seyrek iç (derinlik hissi)
  float z = aSeed.x*2.0-1.0, ph = aSeed.y*6.2831853;
  float rr = sqrt(max(0.0, 1.0-z*z));
  vec3 d = vec3(rr*cos(ph), z, rr*sin(ph));
  float r0 = 1.0 - 0.34*pow(aSeed.z, 2.6);
  float t = uT + aSeed.w*40.0;

  // açılış (Fluid Genesis): doğan parçacık merkezden kendi yerine yayılır
  float age = uGen - aBirth;
  float born = step(0.0, age);
  float grow = clamp(age/1.25, 0.0, 1.0);
  grow = 1.0 - pow(1.0-grow, 3.0);
  float r = r0 * mix(0.05 + 0.10*aSeed.w, 1.0, grow) * uGenScale;

  // bekleme: hafif nefes
  r *= 1.0 + uBreath*0.016*sin(uT*0.85 + aSeed.w*0.6);
  // dinleme: hafifçe merkeze yönelme
  r *= 1.0 - uListen*(0.065 + 0.025*sin(uT*2.6 + aSeed.x*6.28));
  // konuşma: gerçek ses genliğine bağlı organik kabarma
  r *= 1.0 + uSpeak*uAmp*(0.05 + 0.13*wave(d*1.7, uT*1.6));
  // görev: kontrollü, enerjik nabız
  r *= 1.0 + uTask*0.022*sin(uT*3.4 + d.y*5.0);
  // kamera: ön kutupta iris dalgası
  float fz = dot(d, vec3(0.0,0.0,1.0));
  r *= 1.0 + uCam*0.055*sin(acos(clamp(fz,-1.0,1.0))*9.0 - uT*3.2)*smoothstep(-0.2, 0.6, fz);
  // ekran: farklı eksenlerde kayan tarama (çizgi yok, parçacıklar kabarır)
  float sc = fract(uT*0.42)*2.6 - 1.3;
  float band = exp(-pow((dot(d, uScanAxis) - sc)/0.09, 2.0));
  r *= 1.0 + uScreen*0.10*band;

  vec3 p = d * r;
  // düşünme: içe doğru hızlanan burgu (iç kısımlar daha hızlı)
  float inner = 1.15 - r0;
  p = rotY(p, uSwirl*inner*2.4*uThink + uSwirl*inner*1.2*uDeep);
  // derin düşünme: çok yönlü burgu (üç eksen grubu)
  vec3 ax = normalize(vec3(sin(aSeed.w*19.0), cos(aSeed.w*23.0), sin(aSeed.w*7.0+1.0)));
  p = rotAxis(p, ax, uSwirl2*inner*1.8*uDeep);
  // onarım: dağılıp toparlanan parçacıklar
  vec3 jit = normalize(vec3(aSeed.y-0.5, aSeed.z-0.5, aSeed.w-0.5)+1e-3);
  p += jit * uRepair * (0.10 + 0.22*aSeed.x) * (0.5+0.5*sin(uT*1.4 + aSeed.x*3.0));
  // hata: kontrollü titreşim
  p += uErr*0.010*vec3(sin(uT*41.0+aSeed.x*90.0), sin(uT*37.0+aSeed.y*53.0), sin(uT*43.0+aSeed.z*71.0));
  // kapanış/uyku: dışa dağılma
  float dl = clamp(uDissolve*1.7 - aSeed.x*0.7, 0.0, 1.0);
  p *= 1.0 + dl*dl*1.8;

  p = rotY(p, uSpin);
  p = rotX(p, 0.32);

  // perspektif (kamera z=5, z=0 düzleminde ölçek 1); uZoom: beyne geçişte kameranın küreye girmesi
  float cam = mix(5.0, 1.05, uZoom*uZoom);
  float persp = 5.0/max(0.05, cam - p.z);
  if (cam - p.z < 0.08) persp = 0.0;          // kameranın arkasında kalanlar
  vec2 sp = uCenter + vec2(p.x, -p.y)*persp*uR;
  gl_Position = vec4(sp.x/uRes.x*2.0-1.0, 1.0-sp.y/uRes.y*2.0, 0.0, 1.0);

  // 0,46 CSS px yarıçap → çap ≈0,92*dpr aygıt px; nokta en az 1 px, örtü opaklıkla korunur
  // 1 px nokta: Direct3D/ANGLE'da >1 px noktalar pahalı öykünme yoluna gider (ölçüldü: Intel UHD'de GPU süreci ~%93 CPU)
  float diam = 0.92*uDpr;
  float ps = diam < 1.7 ? 1.0 : 2.0;
  gl_PointSize = ps;
  float cover = min(1.0, (diam*diam)/(ps*ps));
  vFront = clamp(p.z*0.5+0.5, 0.0, 1.0);
  // derinlik: arka yarıküre sönük, ön parlak; kenar (silüet) hafif parlar → düz disk değil küre okunur
  float rim = 1.0 - abs(normalize(p + 1e-4).z);
  float depthA = (0.10 + 0.90*pow(vFront, 1.7)) * (0.78 + 0.55*rim*rim*rim);
  float fadeIn = clamp(age/0.35, 0.0, 1.0);
  vA = born * fadeIn * depthA * (1.0-dl) * cover * uBright * step(0.08, cam - p.z);
  vHeat = uSpeak*uAmp*max(0.0, wave(d*1.7, uT*1.6)) + uTask*0.15;
}`;

const FS = `#version 300 es
precision mediump float;
in float vA; in float vFront; in float vHeat;
uniform vec3 uColA, uColB, uColC;   // film JARVIS'i: doygun elektrik mavisi/camgöbeği neon (derin mavi, parlak camgöbeği, açık buz)
uniform vec3 uTint; uniform float uTintW;
out vec4 o;
void main(){
  vec2 q = gl_PointCoord - 0.5;
  float m = 1.0 - smoothstep(0.30, 0.5, length(q));   // 1 px noktada merkez → m=1
  vec3 c = mix(uColA, uColB, smoothstep(0.2, 0.85, vFront));
  c = mix(c, uColC, clamp(pow(vFront, 3.0)*0.6 + vHeat*0.6, 0.0, 1.0));
  c = mix(c, uTint, uTintW);
  float a = vA*m;
  o = vec4(c*a, a);
}`;

const hex = h => [parseInt(h.slice(1,3),16)/255, parseInt(h.slice(3,5),16)/255, parseInt(h.slice(5,7),16)/255];

// açılış kilometre taşları (sn, parçacık sayısı)
export const MILESTONES = [[0.55,1],[0.87,3],[1.16,7],[1.43,10],[1.71,20],[1.98,30],[2.20,65],[2.52,190],
  [2.86,720],[3.20,2500],[3.52,8500],[3.86,22000],[4.18,40000]];

export function birthTimes(n){
  // i. parçacığın doğum anı: kilometre taşları arasında log-sayı ile kesintisiz (sert sıçrama yok)
  const ms = MILESTONES.map(([t,c]) => [t, Math.max(1, Math.round(c*n/40000))]);
  ms[ms.length-1][1] = n;
  const out = new Float32Array(n);
  let k = 0;
  for (let i=0;i<n;i++){
    const c = i+1;
    while (k < ms.length-2 && c > ms[k+1][1]) k++;
    const [t0,c0] = ms[k], [t1,c1] = ms[k+1];
    if (c <= c0) { out[i] = t0; continue; }
    const f = (Math.log(c)-Math.log(c0))/Math.max(1e-6, Math.log(c1)-Math.log(c0));
    out[i] = t0 + (t1-t0)*Math.min(1, Math.max(0, f));
  }
  return out;
}

export class Core {
  constructor(canvas, n){
    this.canvas = canvas;
    const gl = canvas.getContext('webgl2', {antialias:false, alpha:true, premultipliedAlpha:true,
      powerPreference:'high-performance', preserveDrawingBuffer:false});
    if (!gl) throw new Error('WebGL2 yok');
    this.gl = gl;
    this.prog = this._program(VS, FS);
    this.u = {};
    for (const name of ['uT','uSpin','uSwirl','uSwirl2','uGen','uGenScale','uDissolve','uZoom','uListen','uSpeak','uAmp',
      'uThink','uDeep','uTask','uCam','uScreen','uErr','uRepair','uBreath','uScanAxis','uRes','uCenter','uR','uDpr',
      'uBright','uColA','uColB','uColC','uTint','uTintW']) this.u[name] = gl.getUniformLocation(this.prog, name);
    this.vao = gl.createVertexArray();
    this.setCount(n);
    gl.useProgram(this.prog);
    gl.uniform3fv(this.u.uColA, hex('#0A8CFF'));
    gl.uniform3fv(this.u.uColB, hex('#19D8FF'));
    gl.uniform3fv(this.u.uColC, hex('#9EF3FF'));
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);   // toplamsal (ön çarpılmış)
  }

  setCount(n){
    const gl = this.gl;
    this.n = n;
    const seeds = new Float32Array(n*4);
    let s = 1234567;
    const rnd = () => { s = (s*1664525 + 1013904223) >>> 0; return s/4294967296; };
    for (let i=0;i<n*4;i++) seeds[i] = rnd();
    const births = birthTimes(n);
    gl.bindVertexArray(this.vao);
    for (const [name, data, size] of [['aSeed', seeds, 4], ['aBirth', births, 1]]){
      const loc = gl.getAttribLocation(this.prog, name);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
    }
    gl.bindVertexArray(null);
  }

  _program(vs, fs){
    const gl = this.gl;
    const sh = (type, src) => { const x = gl.createShader(type); gl.shaderSource(x, src); gl.compileShader(x);
      if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x)); return x; };
    const p = gl.createProgram();
    gl.attachShader(p, sh(gl.VERTEX_SHADER, vs));
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    return p;
  }

  // v: {t, spin, swirl, swirl2, gen, genScale, dissolve, zoom, w:{...}, amp, scanAxis, cx, cy, R, dpr, bright, tint, tintW}
  draw(v){
    const gl = this.gl, u = this.u, c = this.canvas;
    gl.viewport(0, 0, c.width, c.height);
    gl.clearColor(0, 0, 0, 0);   // saydam: görünümlerde (Ayarlar/Stüdyo) mini çekirdek sayfanın üstünde
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(this.prog);
    gl.uniform1f(u.uT, v.t); gl.uniform1f(u.uSpin, v.spin); gl.uniform1f(u.uSwirl, v.swirl); gl.uniform1f(u.uSwirl2, v.swirl2);
    gl.uniform1f(u.uGen, v.gen); gl.uniform1f(u.uGenScale, v.genScale); gl.uniform1f(u.uDissolve, v.dissolve);
    gl.uniform1f(u.uZoom, v.zoom);
    const w = v.w;
    gl.uniform1f(u.uListen, w.dinleme); gl.uniform1f(u.uSpeak, w.konusma); gl.uniform1f(u.uAmp, v.amp);
    gl.uniform1f(u.uThink, w.dusunme); gl.uniform1f(u.uDeep, w.derin); gl.uniform1f(u.uTask, w.gorev);
    gl.uniform1f(u.uCam, w.kamera); gl.uniform1f(u.uScreen, w.ekran); gl.uniform1f(u.uErr, w.hata);
    gl.uniform1f(u.uRepair, w.onarim); gl.uniform1f(u.uBreath, w.bekleme + 0.4);
    gl.uniform3fv(u.uScanAxis, v.scanAxis);
    gl.uniform2f(u.uRes, c.width, c.height); gl.uniform2f(u.uCenter, v.cx, v.cy); gl.uniform1f(u.uR, v.R);
    gl.uniform1f(u.uDpr, v.dpr); gl.uniform1f(u.uBright, v.bright);
    gl.uniform3fv(u.uTint, v.tint); gl.uniform1f(u.uTintW, v.tintW);
    gl.bindVertexArray(this.vao);
    // küçük çekirdekte (mini) yoğunluk aynı kalsın: alanla orantılı ilk N parçacık (tohumlar rastgele → eşit örnek)
    gl.drawArrays(gl.POINTS, 0, Math.max(1, Math.min(this.n, Math.round(v.count ?? this.n))));
    gl.bindVertexArray(null);
  }
}
