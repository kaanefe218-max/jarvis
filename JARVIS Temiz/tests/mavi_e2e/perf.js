// Tarayıcı tarafı ölçüm (yazılım GL: gerçek GPU DEĞİL): kare başı JS süresi, bellek sızıntısı, kalite düşüşü, açılış CPU'su.
const { startHarness, ctl, launch, sleep } = require('./lib');
(async () => {
  const H = await startHarness();
  const { browser, page, errors } = await launch(H, { w: 1600, h: 900, query: '&hiz=8' });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Performance.enable');
  await page.waitForFunction(() => window.__mavi && window.__mavi.debug().genesisDone, null, { timeout: 30000 });
  const metrics = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map((m) => [m.name, m.value]));
  const heap = () => page.evaluate(() => performance.memory.usedJSHeapSize / 1e6);
  await sleep(3000);
  const m0 = await metrics(), h0 = await heap(), r0 = await page.evaluate(() => window.__mavi.renders);
  await sleep(15000);
  const m1 = await metrics(), h1 = await heap(), r1 = await page.evaluate(() => window.__mavi.renders);
  const frames = r1 - r0, dt = m1.Timestamp - m0.Timestamp;
  console.log(`boşta 15 sn: ${frames} kare (${(frames / dt).toFixed(1)} kare/sn), JS/kare ${((m1.ScriptDuration - m0.ScriptDuration) / frames * 1000).toFixed(2)} ms, ana iş parçacığı/kare ${((m1.TaskDuration - m0.TaskDuration) / frames * 1000).toFixed(2)} ms, JS yığını ${h0.toFixed(1)}→${h1.toFixed(1)} MB`);
  // 60 sn konuşma + durum geçişi sızıntı testi
  for (let i = 0; i < 40; i++) { await ctl(H, { obj: 'state', fn: 'feed', args: ['status', i % 2 ? 'KONUŞUYOR' : 'DÜŞÜNÜYOR'] }); await ctl(H, { obj: 'state', fn: 'levels', args: [0.2, 0.5] }); await sleep(400); }
  await page.evaluate(() => (window.gc && window.gc()));
  const h2 = await heap(); console.log(`40 durum geçişi sonrası JS yığını ${h2.toFixed(1)} MB (sızıntı ${(h2 - h1).toFixed(1)} MB)`);
  // GL kaynakları: geometri/doku sayısı
  const info = await page.evaluate(() => { const i = window.__mavi.core.renderer.info; return { geometries: i.memory.geometries, textures: i.memory.textures, programs: i.programs.length, calls: i.render.calls }; });
  console.log('three.js kaynakları:', JSON.stringify(info));
  console.log('hatalar:', JSON.stringify(errors));
  await browser.close(); H.proc.kill();
})();
