const { startHarness, ctl, launch, sleep } = require('./lib');
(async () => {
  const out = process.argv[2];
  const h = await startHarness({ MAVI_ENGINE: '1' });
  const { browser, page, errors } = await launch(h, { query: '&hiz=6' });
  await page.waitForFunction(() => window.__mavi && window.__mavi.debug().genesisDone, null, { timeout: 30000 });
  await sleep(500);
  await ctl(h, { obj: 't', fn: 'set_agent', args: ['a06', 'active', 'Senaryo yaz', 'reels.write_script'] });
  await ctl(h, { obj: 't', fn: 'set_agent', args: ['a09', 'active', 'Görsel', 'reels_foto'] });
  const t0 = Date.now();
  await page.mouse.dblclick(800, 414);
  for (const [i, ms] of [[0, 450], [1, 900], [2, 1800]]) {
    const w = ms - (Date.now() - t0); if (w > 0) await sleep(w);
    await page.screenshot({ path: `${out}/b_${i}.png` });
  }
  await sleep(1500);
  await page.screenshot({ path: `${out}/b_full.png` });
  const info = await page.evaluate(() => { const b = window.__mavi.views.brain; return { view: window.__mavi.view, nodes: b.nodes.filter(n => n.kind === 'agent').length, hubs: b.nodes.filter(n => n.kind === 'hub').length, veins: b.veins.length, labels: document.querySelectorAll('.bl').length, mix: b.mix }; });
  console.log(JSON.stringify(info));
  // ajana tıkla
  const pos = await page.evaluate(() => { const n = window.__mavi.views.brain.nodeById['a06']; return [n.sx, n.sy]; });
  await page.mouse.move(pos[0], pos[1]); await page.mouse.down(); await page.mouse.up();
  await sleep(500);
  await page.screenshot({ path: `${out}/b_card.png` });
  console.log('card:', (await page.textContent('#agentCard')).replace(/\s+/g, ' ').slice(0, 300));
  console.log('errors', JSON.stringify(errors));
  await browser.close(); h.proc.kill();
})();
