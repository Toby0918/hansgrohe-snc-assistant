'use strict';
// UI contract check with an explicitly simulated HTTP boundary, no live SNC data.
const { chromium } = require(process.argv[2]);
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 980 } });
    const failures = [];
    page.on('pageerror', error => failures.push(error.message));
    const html = (await fs.readFile('snc_assistant/web/index.html', 'utf8')).replaceAll('__TOKEN__', 'test-token');
    let state = { stage: 'ready', busy: false, message: '已准备好，请选择日期并运行。', output_dir: 'D:\\SNC-results', result: null };
    let submitted = null;
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      const reply = (value, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(value) });
      if (url.origin !== 'http://snc.test') return route.abort();
      if (url.pathname === '/') return route.fulfill({ contentType: 'text/html; charset=utf-8', body: html });
      if (url.pathname === '/api/state') return reply(state);
      if (url.pathname === '/api/run') {
        submitted = route.request().postDataJSON();
        if (submitted.start > submitted.end) return reply({ error: '开始日期不得晚于结束日期。' }, 400);
        state = { ...state, stage: 'success', message: '已完成：4 条来源记录，匹配 2 条。', result: { source_count: 4, matched_count: 2, output_file: 'D:\\SNC-results\\snc-example\\shipping-list.xlsx' } };
        return reply({ accepted: true }, 202);
      }
      return reply({ accepted: true }, 202);
    });
    await page.goto('http://snc.test/');
    await page.locator('#output').waitFor();
    await page.waitForFunction(() => document.getElementById('output').value.length > 0);
    await page.locator('#start').fill('2026-10-26');
    await page.locator('#end').fill('2026-10-26');
    await page.locator('#run').click();
    await page.locator('#result').waitFor({ state: 'visible' });
    assert.equal(await page.locator('#match-count').textContent(), '2');
    assert.deepEqual(submitted, { start: '2026-10-26', end: '2026-10-26', output_dir: 'D:\\SNC-results' });
    await fs.mkdir('.local', { recursive: true });
    await page.screenshot({ path: '.local/ui-desktop.png', fullPage: true });
    await page.locator('#start').fill('2026-10-27');
    await page.locator('#run').click();
    await page.waitForFunction(() => document.getElementById('status').classList.contains('error'));
    // A status poll must not erase a rejected request's explanation.
    await page.waitForFunction(() => window.refresh !== undefined);
    await page.evaluate(() => refresh());
    assert.match(await page.locator('#status').textContent(), /开始日期/);
    assert.equal(await page.locator('#result').isVisible(), false);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await page.screenshot({ path: '.local/ui-mobile.png', fullPage: true });
    assert.deepEqual(failures, []);
    console.log('PASS UI: inputs, successful result, persistent error, mobile overflow; simulated API only.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
