// Düşük donanımda otomatik kalite azaltma: yazılım GL + 2560x1440 DPR2 yavaş kare üretir → kalite kademeli düşmeli.
const { startHarness, launch, sleep } = require('./lib');
(async () => {
  const H = await startHarness();
  const { browser, page } = await launch(H, { w: 2560, h: 1440, dsf: 2, query: '&hiz=10' });
  await page.waitForFunction(() => window.__mavi && window.__mavi.debug().genesisDone, null, { timeout: 60000 });
  const seq = [];
  for (let i = 0; i < 14; i++) { await sleep(1500); const d = await page.evaluate(() => window.__mavi.debug()); seq.push(`${d.quality}:${d.fps ? d.fps.toFixed(0) : '?'}fps/${d.drawRange}`); }
  console.log(seq.join('  '));
  await browser.close(); H.proc.kill();
})();
