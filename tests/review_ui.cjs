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
    page.setDefaultTimeout(5000);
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
        if (submitted.mode === 'detail') {
          state = { ...state, stage: 'success', message: 'Detail 文件核对完成。', result: { mode: 'detail', product_count: 2, bucket_count: 53, issue_count: 1, risk_count: 5, changed_count: 3, output_file: 'D:\\SNC-results\\detail-example\\detail-review.xlsx' } };
          return reply({ accepted: true }, 202);
        }
        if (submitted.start > submitted.end) return reply({ error: '开始日期不得晚于结束日期。' }, 400);
        state = { ...state, stage: 'success', message: '已完成：4 条来源记录，匹配 2 条。', result: { source_count: 4, matched_count: 2, output_file: 'D:\\SNC-results\\snc-example\\shipping-list.xlsx' } };
        return reply({ accepted: true }, 202);
      }
      return reply({ accepted: true }, 202);
    });
    await page.goto('http://snc.test/');
    await page.locator('#output').waitFor();
    await page.waitForFunction(() => document.getElementById('output').value.length > 0);
    assert.equal(await page.locator('#mode').inputValue(), 'detail');
    await page.locator('#source-kind').selectOption('local');
    await page.locator('#source-path').fill('D:\\Sources\\grid.xlsx');
    assert.equal(await page.locator('#check-date').inputValue(), '');
    await page.locator('#check-date').fill('2026-10-26');
    await page.locator('#run').click();
    await page.locator('#result').waitFor({ state: 'visible' });
    assert.equal(submitted.source, 'D:\\Sources\\grid.xlsx');
    assert.equal(submitted.check_date, '2026-10-26');
    assert.equal(submitted.expected_products, null);
    assert.equal(await page.locator('#source-count').textContent(), '2');
    assert.equal(await page.locator('#match-count').textContent(), '53');
    assert.match(await page.locator('#result-note').textContent(), /1.*问题/);
    await page.screenshot({ path: '.local/ui-detail-desktop.png', fullPage: true });
    await page.locator('#expected-products').fill('0');
    await page.locator('#location').fill('INVALID');
    await page.locator('#mode').selectOption('due_list');
    await page.locator('#source-kind').selectOption('browser');
    await page.locator('#start').fill('2026-10-26');
    await page.locator('#end').fill('2026-10-26');
    await page.locator('#run').click();
    await page.locator('#result').waitFor({ state: 'visible' });
    await page.waitForFunction(() => document.getElementById('match-count').textContent === '2');
    assert.equal(await page.locator('#match-count').textContent(), '2');
    assert.equal(submitted.start, '2026-10-26');
    assert.equal(submitted.end, '2026-10-26');
    assert.equal(submitted.mode, 'due_list');
    assert.equal(submitted.source, '');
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
    console.log('PASS UI: Detail import, Due List export, result explanation, persistent error, mobile overflow; simulated API only.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
