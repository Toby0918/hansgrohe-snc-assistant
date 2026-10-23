'use strict';
// JSON-lines protocol. Only a validated Due List's Excel export is clicked.
const { chromium } = require(process.argv[2]);
const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const readline = require('node:readline');
let context = null;
let target = null;

function trustedFrame(frame) {
  let candidate = frame;
  while (candidate && ['about:blank', 'about:srcdoc'].includes(candidate.url())) candidate = candidate.parentFrame();
  if (!candidate || !target) return false;
  try {
    const url = new URL(candidate.url());
    return url.protocol === target.protocol && url.host === target.host;
  } catch { return false; }
}

async function visible(locator) {
  const result = [];
  for (const item of await locator.all()) if (await item.isVisible()) result.push(item);
  return result;
}

async function openBrowser(args) {
  if (context) {
    const pages = context.pages();
    if (pages.length) { await pages.at(-1).bringToFront(); return true; }
    await context.close();
    context = null;
  }
  target = new URL(args.url);
  context = await chromium.launchPersistentContext(args.profile, {
    channel: args.channel || undefined, headless: args.headless,
    acceptDownloads: true, viewport: null, timeout: 20000,
  });
  const page = context.pages()[0] || await context.newPage();
  try { await page.goto(args.url, { waitUntil: 'domcontentloaded', timeout: 30000 }); }
  catch { throw new Error('SNC 页面暂时无法打开，请在已打开的窗口检查网络或登录地址后重试。'); }
  return true;
}

async function exportList(args) {
  if (!context) throw new Error('请先打开 SNC 窗口，登录并查询计划收货到期清单。');
  const matches = [];
  for (const page of context.pages()) {
    for (const frame of page.frames()) {
      if (!trustedFrame(frame)) continue;
      const titles = await visible(frame.getByText(/^Due List for Planned Receipts\s*\(SMI\)$/i));
      if (titles.length) matches.push({ page, frame });
    }
  }
  if (matches.length !== 1) throw new Error('请在助手打开的窗口登录并进入唯一的 Due List for Planned Receipts (SMI) 清单页，完成查询后再运行。');
  const { page, frame } = matches[0];
  if ((await visible(frame.locator('[aria-busy="true"]'))).length) throw new Error('清单仍在加载，请等查询完成后再运行。');
  let controls = await visible(frame.getByRole('button', { name: /^Export\s*$/i }));
  if (!controls.length) controls = await visible(frame.getByText('Export', { exact: true }));
  if (controls.length !== 1) throw new Error('无法唯一定位清单的 Export 控件，页面布局需要适配。');
  const folder = path.join(args.incoming, randomUUID());
  await fs.mkdir(folder, { recursive: true });
  try {
    const pending = page.waitForEvent('download', { timeout: 45000 });
    pending.catch(() => {});
    await controls[0].click({ timeout: 10000 });
    for (const menuFrame of [frame, ...page.frames().filter(item => item !== frame)]) {
      if (!trustedFrame(menuFrame)) continue;
      const menu = menuFrame.getByText('Export to Microsoft Excel', { exact: true });
      try { await menu.first().waitFor({ state: 'visible', timeout: 1000 }); }
      catch { continue; }
      const choices = await visible(menu);
      if (choices.length !== 1) throw new Error('导出菜单有多个匹配项，无法确定本次导出。');
      await choices[0].click({ timeout: 10000 });
      break;
    }
    const download = await pending;
    if (await download.failure()) throw new Error('本次下载失败。');
    const name = path.basename(download.suggestedFilename()) || 'export.xlsx';
    const filename = path.join(folder, name);
    await download.saveAs(filename);
    if (!(await fs.stat(filename)).size) throw new Error('本次下载为空。');
    return filename;
  } catch (error) {
    if (error.name === 'TimeoutError') throw new Error('清单导出超时，未取得本次完整下载。请检查查询结果及导出菜单。');
    throw error;
  }
}

async function execute(args) {
  if (args.action === 'open') return openBrowser(args);
  if (args.action === 'export') return exportList(args);
  if (args.action === 'close') { if (context) await context.close(); context = null; return true; }
  throw new Error('未知浏览器任务。');
}

const input = readline.createInterface({ input: process.stdin });
let serial = Promise.resolve();
input.on('line', line => {
  serial = serial.then(async () => {
    try {
      const result = await execute(JSON.parse(line));
      process.stdout.write(JSON.stringify({ result }) + '\n');
    } catch (error) {
      process.stdout.write(JSON.stringify({ error: String(error.message || '浏览器操作失败。') }) + '\n');
    }
  });
});
input.on('close', () => { serial.finally(async () => { if (context) await context.close(); }); });
