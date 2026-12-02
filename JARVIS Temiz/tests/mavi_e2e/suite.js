// Electric Blue OS uçtan uca testleri: GERÇEK Python sunucusu + GERÇEK Chromium (WebGL2, WebAudio, SSE).
// Kullanım: node tests/mavi_e2e/suite.js [çıktıKlasörü]   (NODE_PATH playwright'ı göstermeli)
// Not: bu ortamda GPU yok (SwiftShader yazılım GL): FPS/CPU değerleri gerçek donanımı TEMSİL ETMEZ.
const { startHarness, ctl, launch, sleep } = require('./lib');
const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');
const OUT = process.argv[2] || '/tmp/mavi_out';
fs.mkdirSync(OUT, { recursive: true });
const results = [];
const T = (name, ok, detail = '') => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? 'GEÇTİ ' : 'KALDI '} ${name}${detail ? ' — ' + detail : ''}`); };
const st = (fn, ...args) => ctl(H, { obj: 'state', fn, args });
let H;

const mx = (a) => { let m = 0; for (let i = 0; i < a.length; i++) { const v = Math.abs(a[i]); if (v > m) m = v; } return m; };
async function goertzel(samples, rate, f) {
  let re = 0, im = 0; const w = 2 * Math.PI * f / rate;
  for (let i = 0; i < samples.length; i++) { const win = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / (samples.length - 1)); re += samples[i] * win * Math.cos(w * i); im -= samples[i] * win * Math.sin(w * i); }
  return Math.sqrt(re * re + im * im) * 2 / (samples.length * 0.5);
}

(async () => {
  H = await startHarness({ MAVI_ENGINE: '1' });
  let { browser, page, errors } = await launch(H, { w: 1600, h: 900 });
  const dbg = () => page.evaluate(() => window.__mavi.debug());

  // ------------------------------------------------------------ A. Fluid Genesis zamanlaması (gerçek zamanlı)
  const tStart = Date.now();
  await page.waitForFunction(() => window.__mavi && window.__mavi.debug().genesisDone, null, { timeout: 40000 });
  const log = await page.evaluate(() => { const g = window.__mavi.genesisLog; return { marks: g.particleMarks, ringStart: g.ringStart, ringDone: g.ringDone, chime: g.chime && { target: g.chime.targetPerf, rec: g.chime.rec }, frames: g.frames, t0: window.__mavi.genesis.t0 }; });
  const mark = (n) => (log.marks.find((m) => m.n === n) || {}).t;
  const spec = { 1: 0.55, 3: 0.87, 7: 1.16, 10: 1.43, 20: 1.71, 30: 1.98, 40000: 4.18 };
  const bad = Object.entries(spec).filter(([n, t]) => mark(+n) === undefined || Math.abs(mark(+n) - t) > 0.22);
  T('Açılış: parçacık kilometre taşları şartname zamanlarına ±0,22 sn', bad.length === 0, JSON.stringify(log.marks.map((m) => `${m.n}@${m.t}`)));
  const ringStartS = (log.ringStart - log.t0) / 1000, ringDoneS = (log.ringDone - log.t0) / 1000;
  T('Açılış: çember 4,40 sn\'de başlar, 6,55 sn\'de tamamlanır', Math.abs(ringStartS - 4.40) < 0.12 && Math.abs(ringDoneS - 6.55) < 0.12, `başlangıç ${ringStartS.toFixed(2)} bitiş ${ringDoneS.toFixed(2)}`);
  const f = log.frames.slice(5); const worst = Math.max(...f), avg = f.reduce((a, b) => a + b, 0) / f.length;
  const over = f.filter((x) => x > 100).length;
  T('Açılış akıcılığı: 100 ms üstü takılma yok (yazılım GL)', over === 0, `ort ${avg.toFixed(1)} ms, en kötü ${worst.toFixed(0)} ms, ${f.length} kare`);
  const lat = log.chime.rec;
  // çing planı: hedef an ile çember tamamlanma karesi farkı + çıkış gecikmesi telafisi
  const delta = log.chime.target - log.ringDone;
  T('Çing, çember 360°\'ye ulaştığı anda planlanır (hedef − tamamlanma karesi)', Math.abs(delta) < 40, `${delta.toFixed(1)} ms (kare aralığı dahil)`);
  console.log('   ses gecikmesi telafisi: outputLatency+baseLatency =', (lat.latency * 1000).toFixed(1), 'ms (headless: sanal çıkış)');
  const ctxState = await page.evaluate(() => window.__mavi.audio.ctx && window.__mavi.audio.ctx.state);
  T('WebAudio bağlamı çalışıyor (autoplay izinli)', ctxState === 'running', ctxState);
  await page.screenshot({ path: path.join(OUT, 'home_1600x900.png') });
  await sleep(500);

  // ------------------------------------------------------------ B. Parçacık boyutu ve sayısı
  const d0 = await dbg();
  T('Yüksek kalitede TAM 40.000 parçacık çiziliyor', d0.drawRange === 40000 && d0.totalParticles === 40000 && d0.attrCount === 40000, `drawRange ${d0.drawRange}`);
  T('Parçacık yarıçapı 0,46 CSS px', Math.abs(d0.radiusCss - 0.46) < 1e-6, `${d0.radiusCss}`);

  // ------------------------------------------------------------ C. 13 çekirdek durumu (gerçek olaylardan)
  const fing = {}; const sizes = new Set(); const shots = [];
  const settle = async (ms = 1700) => sleep(ms);
  const rec = async (name) => { await settle(); const d = await dbg(); fing[name] = { state: d.state, swirl: +d.swirl.toFixed(2), noise: +d.noise.toFixed(3), spin: +d.spin.toFixed(2), multi: +d.multi.toFixed(2), scan: +d.scan.toFixed(2), cam: +d.cam.toFixed(2), jit: +d.jitter.toFixed(2), tint: +d.tint.toFixed(2), scat: +d.scatter.toFixed(2), contract: +d.contract.toFixed(2), voice: +d.voice.toFixed(2) }; sizes.add(d.pointPx); await page.screenshot({ path: path.join(OUT, `state_${name}.png`), clip: { x: 520, y: 150, width: 560, height: 520 } }); };
  await st('feed', 'status', 'DİNLİYOR'); await rec('idle');
  await st('levels', 0.5, 0.0); await sleep(300); await st('levels', 0.5, 0.0); await rec('listening');
  await st('levels', 0.0, 0.0);
  await st('feed', 'status', 'KONUŞUYOR');
  const speakTimer = setInterval(() => st('levels', 0.0, 0.2 + 0.5 * Math.abs(Math.sin(Date.now() / 120))), 60);
  await rec('speaking'); clearInterval(speakTimer); await st('levels', 0, 0);
  await st('feed', 'status', 'DÜŞÜNÜYOR'); await rec('thinking');
  await st('feed', 'status', 'DİNLİYOR');
  await st('set_deep', 't1', true); await rec('deep'); await st('set_deep', 't1', false);
  await ctl(H, { obj: 'ring', fn: 'start', args: ['x1', 'Görev'], kw: { known: false } }); await rec('task'); await ctl(H, { obj: 'ring', fn: 'cancel', args: ['x1'] });
  await st('set', 'kamera', true) .catch(() => {}); await ctl(H, { obj: 'state', fn: 'set', args: [], kw: { kamera: true } }); await st('refresh'); await rec('camera'); await ctl(H, { obj: 'state', fn: 'set', args: [], kw: { kamera: false } });
  await st('tool_event', 'screen_look', 'start'); await sleep(200); await st('tool_event', 'screen_look', 'start'); await rec('screen'); await st('tool_event', 'screen_look', 'end');
  await st('feed', 'status', 'ANAHTAR GEÇERSİZ'); await rec('error'); await st('feed', 'status', 'DİNLİYOR');
  await st('feed', 'status', 'YENİDEN BAĞLANIYOR'); await rec('repair'); await st('feed', 'status', 'DİNLİYOR');
  await ctl(H, { obj: 'ring', fn: 'start', args: ['x2', 'İş'], kw: { known: true } }); await ctl(H, { obj: 'ring', fn: 'finish', args: ['x2'] }); await sleep(250);
  const dsucc = await dbg(); fing.success = { state: dsucc.state, tint: +dsucc.tint.toFixed(2) }; await sleep(900); await page.screenshot({ path: path.join(OUT, 'state_success.png'), clip: { x: 520, y: 150, width: 560, height: 520 } });
  await sleep(2200);
  const names = ['idle', 'listening', 'speaking', 'thinking', 'deep', 'task', 'camera', 'screen', 'error', 'repair'];
  const wrong = names.filter((n) => fing[n].state !== n);
  T('Çekirdek durumları gerçek olaylara tepki veriyor (idle…repair)', wrong.length === 0, wrong.length ? 'yanlış: ' + wrong.join(',') : names.join(' '));
  T('Başarı durumu görev bitince yeşile geçiyor', fing.success.state === 'success' && fing.success.tint > 0.2, JSON.stringify(fing.success));
  T('Hata durumu kırmızı tonlu ve titreşimli', fing.error.tint > 0.5 && fing.error.jit > 0.5, JSON.stringify(fing.error));
  T('Ekran analizi taraması / kamera diyaframı / derin burgu ayrışıyor', fing.screen.scan > 0.5 && fing.camera.cam > 0.5 && fing.deep.multi > 0.5 && fing.deep.swirl > fing.thinking.swirl, `scan ${fing.screen.scan} cam ${fing.camera.cam} multi ${fing.deep.multi}`);
  T('Dinleme merkeze yönelir; konuşma gerçek genlikle hareket eder', fing.listening.contract > 0.04 && fing.speaking.voice > 0.05, `contract ${fing.listening.contract} voice ${fing.speaking.voice}`);
  const sig = (o) => JSON.stringify([o.swirl, o.noise, o.spin, o.multi, o.scan, o.cam, o.jit, o.tint, o.scat, o.contract]);
  const sigs = names.map((n) => sig(fing[n])); T('Durumların parçacık hareketi birbirinden farklı', new Set(sigs).size === names.length, `${new Set(sigs).size}/${names.length} farklı`);
  T('Parçacık boyutu hiçbir durumda değişmedi', sizes.size === 1, [...sizes].join(','));
  fs.writeFileSync(path.join(OUT, 'durum_parmak_izi.json'), JSON.stringify(fing, null, 1));

  // ------------------------------------------------------------ D. Pure Ring Progress
  const C = await page.evaluate(() => window.__mavi.ring.C);
  const dash = (id) => page.evaluate((i) => parseFloat(document.getElementById(i).style.strokeDasharray), id);
  await ctl(H, { obj: 'ring', fn: 'start', args: ['a', 'Video üretimi'], kw: { known: true } });
  await ctl(H, { obj: 'ring', fn: 'start', args: ['b', 'Araştırma'], kw: { known: true } });
  await ctl(H, { obj: 'ring', fn: 'progress', args: ['a', 0.5] }); await ctl(H, { obj: 'ring', fn: 'progress', args: ['b', 0.5] });
  await sleep(1500);
  let fill = (await dash('ring-prog')) / C;
  T('Halka: gerçek ilerleme çember üzerinde dolar (≈0,5)', Math.abs(fill - 0.5) < 0.04, `${fill.toFixed(3)}`);
  const col = await page.evaluate(() => getComputedStyle(document.getElementById('ring-prog')).stroke);
  T('Halka ilerlemesi buz mavisi yarı saydam', col.includes('184, 234, 255'), col);
  await ctl(H, { obj: 'ring', fn: 'finish', args: ['a'] }); await sleep(1500);
  fill = (await dash('ring-prog')) / C;
  T('Çoklu görev: biri bitince diğerinin ilerlemesi sıfırlanmaz (≈0,75)', fill > 0.7 && fill < 0.8, `${fill.toFixed(3)}`);
  const txt = await page.evaluate(() => document.body.innerText);
  const dom = await page.evaluate(() => ({ progress: document.querySelectorAll('progress,meter,[role=progressbar]').length, rings: document.querySelectorAll('svg#ring').length, circles: [...document.querySelectorAll('#ring circle')].map((c) => c.id) }));
  T('Hiçbir yerde görev yüzdesi yazısı / ayrı ilerleme çubuğu yok', !/\d\s*%/.test(txt) && dom.progress === 0 && dom.rings === 1, JSON.stringify(dom));
  await page.click('#ring-hit', { force: true, position: { x: 1, y: 1 } }).catch(() => {});
  await page.mouse.click(800, 414 - (await page.evaluate(() => window.__mavi.ring.r)) ); await sleep(500);
  const hasPanel = await page.evaluate(() => !!document.querySelector('.hp'));
  const ptxt = await page.evaluate(() => document.querySelector('.hp')?.textContent || '');
  T('Çembere tıklayınca görev ayrıntıları (duraklat/devam/iptal), yüzde/çubuk yok', hasPanel && /Duraklat/i.test(ptxt) && !/\d\s*%/.test(ptxt), ptxt.replace(/\s+/g, ' ').slice(0, 80));
  await ctl(H, { obj: 'ring', fn: 'finish', args: ['b'] });
  await page.waitForFunction(() => document.getElementById('ring').classList.contains('ok'), null, { timeout: 4000 }).then(() => T('Görev bitince çember yeşile döner', true)).catch(() => T('Görev bitince çember yeşile döner', false));
  const chimes = await page.evaluate(() => window.__mavi.audio.log.filter((x) => x.type === 'chime').length);
  T('Görev bitince kristal çing çalındı (genesis çingi + görev çingi)', chimes >= 2, `${chimes} çing`);
  await sleep(2200);
  T('Çember tekrar elektrik mavisine döndü', !(await page.evaluate(() => document.getElementById('ring').classList.contains('ok'))));
  await page.evaluate(() => document.querySelectorAll('.hp').forEach((e) => e.remove()));
  await ctl(H, { obj: 'ring', fn: 'start', args: ['c', 'Belirsiz iş'], kw: { known: false } }); await sleep(1500);
  const indet = await page.evaluate(() => ({ op: parseFloat(getComputedStyle(document.getElementById('ring-spin')).opacity), prog: window.__mavi.ring.disp }));
  T('İlerleme bilinmiyorsa sahte yüzde yok: yumuşak hareketli ışık', indet.op > 0.2 && indet.prog < 0.01, JSON.stringify(indet));
  await ctl(H, { obj: 'ring', fn: 'cancel', args: ['c'] }); await sleep(800);

  // ------------------------------------------------------------ E. Paneller, odak, mesaj
  await st('panel', 'hava', 'Hava durumu', [['Şehir', 'Ankara'], ['Sıcaklık', '12°']], 'liste', 3); await sleep(700);
  const hp = await page.evaluate(() => document.querySelectorAll('.hp').length);
  await page.click('.hp [data-a=min]'); const minned = await page.evaluate(() => document.querySelector('.hp').classList.contains('min'));
  T('Holografik panel açılır ve küçültülebilir', hp === 1 && minned);
  await sleep(3800); T('Panel kendiliğinden kapanır (otomatik)', (await page.evaluate(() => document.querySelectorAll('.hp').length)) === 0);
  await st('panel', 'x', 'Kapatılacak', 'Metin'); await sleep(500); await page.click('.hp [data-a=x]'); await sleep(900);
  const gone = await ctl(H, { obj: 'state', fn: 'snapshot' });
  T('Panel kapatılınca sunucu bilgilendirilir', Object.keys(gone.r.paneller).length === 0);
  await st('set', ...[]).catch(() => {}); await ctl(H, { obj: 'state', fn: 'set', args: [], kw: { odak: true } }); await sleep(1300);
  const lop = await page.evaluate(() => [getComputedStyle(document.getElementById('left')).opacity, getComputedStyle(document.getElementById('right')).opacity]);
  T('Odak modunda yan göstergeler gizli', lop[0] === '0' && lop[1] === '0', lop.join(','));
  await ctl(H, { obj: 'state', fn: 'set', args: [], kw: { odak: false } });
  await page.fill('#msg', 'Merhaba JARVIS'); await page.press('#msg', 'Enter'); await sleep(500);
  const sent = (await ctl(H, { obj: 'state', fn: 'snapshot' })).sent;
  T('Mesaj kutusu → mevcut Gemini oturumuna gönderim', sent && sent.includes('Merhaba JARVIS'), JSON.stringify(sent));
  await st('add_line', 'jarvis', 'Selam efendim, size nasıl yardımcı olabilirim?'); await sleep(600);
  const nLines = await page.evaluate(() => document.querySelectorAll('.line:not(.fade)').length);
  await sleep(9500);
  const nAfter = await page.evaluate(() => document.querySelectorAll('.line').length);
  T('Konuşma metni geçici: birkaç sn sonra yumuşakça kaybolur', nLines >= 1 && nAfter === 0, `önce ${nLines} sonra ${nAfter}`);
  const tips = await page.evaluate(() => ({ hidden: document.getElementById('tip').hidden }));
  await page.hover('#bCam'); await sleep(200);
  const tipTxt = await page.evaluate(() => (document.getElementById('tip').hidden ? '' : document.getElementById('tip').textContent));
  T('Simge açıklaması yalnız fare üzerindeyken görünür', tips.hidden && tipTxt.length > 0, tipTxt);
  await page.mouse.move(10, 400);
  const dockBtns = await page.evaluate(() => document.querySelectorAll('#dock button').length);
  T('Sağ altta yalnız kamera, mikrofon ve aç/kapa simgesi', dockBtns === 3);

  // ------------------------------------------------------------ F. Beyin
  await page.mouse.dblclick(800, 414); await page.waitForFunction(() => window.__mavi.view === 'brain' && window.__mavi.views.brain.mix >= 0.99, null, { timeout: 5000 }).catch(() => {});
  await sleep(600);
  const bi = await page.evaluate(() => { const b = window.__mavi.views.brain; return { view: window.__mavi.view, agents: b.nodes.filter((n) => n.kind === 'agent').length, hubs: b.nodes.filter((n) => n.kind === 'hub').length, veins: b.veins.length, mix: b.mix }; });
  T('Organik beyin: 22 ajan + 6 departman, damarlar', bi.view === 'brain' && bi.agents === 22 && bi.hubs === 6 && bi.veins >= 28, JSON.stringify(bi));
  await ctl(H, { obj: 't', fn: 'set_agent', args: ['a07', 'active', 'Kurgu', 'reels.Renderer'] }); await sleep(1500);
  const lit = await page.evaluate(() => { const b = window.__mavi.views.brain; return { act: b.vmap.get('B:a07')?.act, other: b.vmap.get('B:a11')?.act }; });
  T('Çalışan ajana giden damar aktif, boştakiler pasif', lit.act > 0.8 && lit.other < 0.1, JSON.stringify(lit));
  await page.screenshot({ path: path.join(OUT, 'brain_1600x900.png') });
  await ctl(H, { obj: 'ring', fn: 'start', args: ['d', 'Beyinde görev'], kw: { known: true } }); await ctl(H, { obj: 'ring', fn: 'progress', args: ['d', 0.6] }); await sleep(1500);
  const rinfo = await page.evaluate(() => { const r = window.__mavi.ring; return { cx: r.cx, cy: r.cy, fill: r.disp, rings: document.querySelectorAll('svg#ring').length }; });
  T('Beyinde görev ilerlemesi yalnız merkezi çekirdeğin çemberinde', Math.abs(rinfo.cx - 800) < 3 && Math.abs(rinfo.cy - 450) < 3 && rinfo.fill > 0.5 && rinfo.rings === 1, JSON.stringify(rinfo));
  await ctl(H, { obj: 'ring', fn: 'cancel', args: ['d'] });
  const pos = await page.evaluate(() => { const n = window.__mavi.views.brain.nodeById['a07']; return [n.sx, n.sy]; });
  await page.mouse.move(pos[0], pos[1]); await page.mouse.down(); await page.mouse.up(); await sleep(500);
  const card = await page.evaluate(() => document.getElementById('agentCard').textContent.replace(/\s+/g, ' '));
  T('Ajan kartı gerçek durum/uzmanlık/görev/hata bilgisi gösterir', /Çalışıyor/.test(card) && /Uzmanlık/.test(card) && /Hata/.test(card), card.slice(0, 120));
  await page.click('#brain-sysbtn'); await sleep(600);
  const sys = await page.evaluate(() => document.getElementById('brain-sys').textContent.replace(/\s+/g, ' '));
  T('Sistem paneli: görev kuyruğu, acil durdur, hata olayları, kota', /Görev kuyruğu/.test(sys) && /Acil durdur/.test(sys) && /Hata olayları/.test(sys) && /Kota/.test(sys), sys.slice(0, 100));
  await page.click('#brain-sysbtn');
  await page.mouse.dblclick(800, 450); await page.waitForFunction(() => window.__mavi.view === 'home', null, { timeout: 5000 }).then(() => T('Çekirdeğe tekrar çift tık → ana ekran', true)).catch(() => T('Çekirdeğe tekrar çift tık → ana ekran', false));
  await sleep(1500);

  // ------------------------------------------------------------ G. Stüdyo, menü, ayarlar
  await page.click('#settingsBtn'); const menu = await page.$$eval('#menu button', (b) => b.map((x) => x.textContent));
  T('Ayarlar menüsünde yalnız 3 seçenek', menu.length === 3 && menu[0] === 'Video Stüdyosu' && menu[2] === 'Ayarlar', menu.join(' | '));
  let mp4 = path.join(OUT, 'test.mp4');
  try { execSync(`ffmpeg -y -loglevel error -f lavfi -i testsrc=duration=2:size=320x568:rate=15 -pix_fmt yuv420p ${mp4}`); } catch { mp4 = null; }
  await ctl(H, { obj: 't', fn: 'set_studio', args: [{ is: { id: 't1', baslik: 'Test işi', durum: 'calisiyor' }, asamalar: [{ ad: 'Araştırma', durum: 'bitti' }, { ad: 'Senaryo', durum: 'calisiyor', detay: 'yazılıyor' }, { ad: 'Montaj', durum: 'bekliyor' }], sahneler: [{ no: 1, baslik: 'Açılış', metin: 'kanca' }, { no: 2, baslik: 'Gelişme' }], ajanlar: [{ ad: 'Hikâye ve Senaryo Uzmanı', is: 'senaryo' }], zaman: { sure_sn: 10, video: [{ bas: 0, son: 4, ad: 'S1' }], ses: [{ bas: 0, son: 10, ad: 'Ses' }], altyazi: [{ bas: 1, son: 3, ad: 'Alt' }] } }, mp4] });
  await page.click('#menu button[data-go=studio]'); await sleep(3200);
  const stu = await page.evaluate(() => ({ stages: document.querySelectorAll('#st-stages .stage-row').length, scenes: document.querySelectorAll('#st-scenes .scene').length, video: !!document.querySelector('#st-prev video'), tl: document.querySelectorAll('#st-tl .clip').length, text: document.getElementById('st-stages').textContent }));
  T('Stüdyo: 9 aşama (✓/çalışıyor işaretli), sahne listesi, zaman çizelgesi', stu.stages === 9 && stu.scenes === 2 && stu.tl === 3 && /✓/.test(stu.text), JSON.stringify({ ...stu, text: undefined }));
  if (mp4) {
    await sleep(1000);
    const vid = await page.evaluate(() => { const v = document.querySelector('#st-prev video'); return v ? { ready: v.readyState, dur: v.duration, w: v.videoWidth } : null; });
    T('Stüdyo: gerçek video önizlemesi oynatılabilir (Range destekli sunucu)', vid && vid.ready >= 1 && vid.dur > 1.5 && vid.w === 320, JSON.stringify(vid));
  }
  await page.selectOption('#f-tip', 'uzun_video').catch(() => {});
  await page.selectOption('#f-tip', 'shorts'); await page.fill('#f-konu', 'uzay'); await page.click('#f-go'); await sleep(600);
  const s2 = (await ctl(H, { obj: 'state', fn: 'snapshot' })).sent;
  T('Stüdyo üretim isteği mevcut Gemini araç akışına (onay kurallarıyla) iletilir', s2.some((t) => /Shorts/.test(t) && /uzay/.test(t)), JSON.stringify(s2.slice(-1)));
  const coreSmall = await page.evaluate(() => ({ r: window.__mavi.core.layout.r, cy: window.__mavi.core.layout.cy }));
  T('Stüdyoda küçültülmüş canlı çekirdek görünür kalır', coreSmall.r < 40 && coreSmall.r > 10, JSON.stringify(coreSmall));
  await page.screenshot({ path: path.join(OUT, 'studio_1600x900.png') });
  await page.keyboard.press('Escape'); await sleep(1600);
  await page.click('#settingsBtn'); await page.click('#menu button[data-go=settings]'); await sleep(1500);
  await page.selectOption('select[data-k=mavi_kalite]', 'orta'); await sleep(500);
  const set1 = await (await fetch(H.url.replace('/?t=', '/api/settings?t='))).json();
  T('Ayarlar: animasyon kalitesi kalıcı yazılır ve çekirdeğe uygulanır', set1.ayarlar.find((a) => a.anahtar === 'mavi_kalite').deger === 'orta' && (await dbg()).drawRange === 20000, 'orta → 20.000');
  await page.selectOption('select[data-k=mavi_kalite]', 'auto'); await sleep(300);
  const sw = await page.$$eval('.sw[data-k]', (b) => b.length);
  const keysHtml = await (async () => { await page.click('[data-tab=api]'); await sleep(500); return page.evaluate(() => document.body.textContent); })();
  T('Ayarlar: ses/araya girme/uyanma/kalite/izinler + API anahtarları sekmesi', sw >= 6 && /API anahtarları/.test(keysHtml) && !/AIza/.test(keysHtml));
  await page.screenshot({ path: path.join(OUT, 'settings_api_1600x900.png') });
  await page.keyboard.press('Escape'); await sleep(1500);

  // ------------------------------------------------------------ H. Uyku / uyanma / kapanış
  const r0 = await page.evaluate(() => window.__mavi.renders);
  await ctl(H, { obj: 'hub', fn: 'dispatch', args: [{ action: 'uyku' }] }); await sleep(2800);
  const dz = await dbg();
  const px = await page.evaluate(() => { const c = document.createElement('canvas'); return null; });
  await page.screenshot({ path: path.join(OUT, 'sleep.png') });
  const shot = fs.readFileSync(path.join(OUT, 'sleep.png'));
  const hud = await page.evaluate(() => ['left', 'right', 'lines', 'brand'].map((i) => getComputedStyle(document.getElementById(i)).opacity));
  const r1 = await page.evaluate(() => window.__mavi.renders); await sleep(1500); const r2 = await page.evaluate(() => window.__mavi.renders);
  T('Uyku: tüm parçacıklar kayboldu, yalnız çember kaldı', dz.count < 5 && hud.every((o) => o === '0'), `parçacık ${dz.count.toFixed(0)} hud ${hud}`);
  T('Uykuda GPU çizimi durur (kare sayısı artmıyor)', r2 === r1, `${r1}→${r2}`);
  const ringVis = await page.evaluate(() => getComputedStyle(document.getElementById('ring-base')).opacity);
  T('Uykuda çember görünür', parseFloat(ringVis) > 0.5, ringVis);
  await ctl(H, { obj: 'hub', fn: 'dispatch', args: [{ action: 'uyan' }] }); await sleep(3200);
  const dw = await dbg();
  T('Uyanma: parçacıklar yeniden oluştu', dw.count > 30000, `${dw.count.toFixed(0)}`);
  const said = (await ctl(H, { obj: 'state', fn: 'snapshot' })).said;
  T('Uyanınca "Dinliyorum, efendim." söylenir', said.includes('Dinliyorum, efendim.'));

  // ------------------------------------------------------------ I. Çok çözünürlük
  for (const [w, h] of [[1280, 720], [1920, 1080], [2560, 1440]]) { await page.setViewportSize({ width: w, height: h }); await sleep(1200); await page.screenshot({ path: path.join(OUT, `home_${w}x${h}.png`) }); const d = await dbg(); console.log(`   ${w}x${h}: fps ${d.fps && d.fps.toFixed(1)} kalite ${d.quality} radius ${d.radiusCss}`); }
  await page.setViewportSize({ width: 1600, height: 900 }); await sleep(800);

  // ------------------------------------------------------------ J. Kapanış
  await ctl(H, { obj: 'hub', fn: 'dispatch', args: [{ action: 'kapat' }] }); await sleep(3800);
  await page.screenshot({ path: path.join(OUT, 'closed.png') });
  const bodyBlack = await page.evaluate(() => ({ closing: document.body.classList.contains('closing'), ring: window.__mavi.ring.drawn, count: window.__mavi.core.uniforms.uCount.value }));
  T('Kapanış: arayüz kayboldu, çember ters yönde söndü, parçacıklar dağıldı', bodyBlack.closing && bodyBlack.ring < 0.01 && bodyBlack.count < 5, JSON.stringify(bodyBlack));
  const said2 = (await ctl(H, { obj: 'state', fn: 'snapshot' })).said; T('Kapanışta "İyi geceler, efendim." söylenir', said2.includes('İyi geceler, efendim.'));
  T('Sayfa konsolunda hata yok', errors.length === 0, errors.slice(0, 2).join(' | '));
  await browser.close();

  // ------------------------------------------------------------ K. Ses sentezi (OfflineAudioContext → Goertzel)
  ({ browser, page, errors } = await launch(H, { w: 800, h: 600, query: '&hiz=50' }));
  await page.waitForFunction(() => window.__mavi, null, { timeout: 15000 });
  const wav = await page.evaluate(async () => {
    const m = await import('/static/js/audio.js');
    const sr = 44100, ctx = new OfflineAudioContext(1, Math.ceil(sr * 1.0), sr);
    m.scheduleChime(ctx, 0.0, 0.4); const buf = await ctx.startRendering(); return Array.from(buf.getChannelData(0));
  });
  const sr = 44100, seg = (a, b) => wav.slice(Math.floor(a * sr), Math.floor(b * sr));
  const amps = []; for (const fq of [523.25, 784, 1046.5]) amps.push([await goertzel(seg(0.02, 0.06), sr, fq), await goertzel(seg(0.20, 0.24), sr, fq)]);
  const taus = amps.map(([a, b]) => 0.18 / Math.log(a / b));
  const wantTau = [0.16, 0.11, 0.075];
  T('Çing sönüm sabitleri 0,16 / 0,11 / 0,075 sn (±%25)', taus.every((t, i) => Math.abs(t - wantTau[i]) / wantTau[i] < 0.25), taus.map((t) => t.toFixed(3)).join(' / '));
  const ratio = [amps[1][0] / amps[0][0], amps[2][0] / amps[0][0]]; const wantRatio = [0.065 / 0.22 * Math.exp(-0.04 / 0.11 + 0.04 / 0.16), 0.018 / 0.22 * Math.exp(-0.04 / 0.075 + 0.04 / 0.16)];
  T('Çing göreli genlikleri 0,22 / 0,065 / 0,018 (±%25)', ratio.every((r, i) => Math.abs(r - wantRatio[i]) / wantRatio[i] < 0.25), ratio.map((r) => r.toFixed(3)).join(' / '));
  const peak = mx(wav); const end = mx(wav.slice(Math.floor(0.66 * sr)));
  T('Çing: tepe düzeyi ≈%40 ölçekli, 0,65 sn sonra sessiz, ilk örnek sıfır', peak < 0.31 * 0.4 + 0.01 && peak > 0.05 && end < 1e-4 && Math.abs(wav[0]) < 1e-4, `tepe ${peak.toFixed(3)}`);
  let att = 0; for (let i = 0; i < wav.length; i++) if (Math.abs(wav[i]) > peak * 0.9) { att = i / sr; break; }
  T('Çing yükselme süresi ≈12 ms (tık yok)', att < 0.03, `${(att * 1000).toFixed(1)} ms`);
  const hum = await page.evaluate(async () => { const m = await import('/static/js/audio.js'); const sr = 44100, ctx = new OfflineAudioContext(1, sr * 4, sr); m.scheduleEnergy(ctx, 0, 4, 0.12); const b = await ctx.startRendering(); return Array.from(b.getChannelData(0)); });
  let jump = 0; for (let i = 1; i < hum.length; i++) jump = Math.max(jump, Math.abs(hum[i] - hum[i - 1]));
  const e1 = mx(hum.slice(0, sr * 0.5)), e2 = mx(hum.slice(sr * 1.8, sr * 2.8));
  const g48 = await goertzel(hum.slice(0, sr), sr, 50), g500 = await goertzel(hum.slice(0, sr), sr, 800);
  T('Enerji sesi: düşük frekans ağırlıklı, yumuşak zarf, sürekli güçlenir, ani sıçrama yok', e2 > e1 * 2 && jump < 0.02 && g48 > g500 * 20, `e1 ${e1.toFixed(3)} e2 ${e2.toFixed(3)} sıçrama ${jump.toFixed(4)}`);
  await browser.close();

  H.proc.kill();
  const fail = results.filter((r) => !r.ok);
  fs.writeFileSync(path.join(OUT, 'sonuclar.json'), JSON.stringify(results, null, 1));
  console.log(`\nSONUÇ: ${results.length - fail.length}/${results.length} geçti`);
  process.exit(fail.length ? 1 : 0);
})().catch((e) => { console.error('SUITE HATASI', e); if (H) H.proc.kill(); process.exit(2); });
