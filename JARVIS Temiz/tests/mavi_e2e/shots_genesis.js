const { startHarness, ctl, launch, sleep } = require('./lib');
(async () => {
  const out = process.argv[2];
  const h = await startHarness();
  const { browser, page, errors } = await launch(h);
  const t0 = Date.now();
  const marks = [0.3, 0.9, 1.5, 2.6, 3.4, 4.1, 5.0, 6.2, 7.4, 9.5];
  for (const m of marks) {
    const wait = m * 1000 - (Date.now() - t0); if (wait > 0) await sleep(wait);
    await page.screenshot({ path: `${out}/g_${String(m).replace('.', '_')}.png` });
    const d = await page.evaluate(() => window.__mavi && window.__mavi.debug && window.__mavi.debug());
    console.log(m, JSON.stringify(d && { count: Math.round(d.count), fps: d.fps && +d.fps.toFixed(1), ring: d.ringDrawn && +d.ringDrawn.toFixed(2), done: d.genesisDone }));
  }
  console.log('errors', JSON.stringify(errors));
  await browser.close(); h.proc.kill();
})();
