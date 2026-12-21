'use strict';
// JSON-lines protocol. Only a validated view's Excel export is clicked.
const { chromium } = require(process.argv[2]);
const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const readline = require('node:readline');
let context = null;
let target = null;
let manualDownloads;
let automatedDownloads;
let downloadSession;
let downloadSessionPage;

async function downloadBehavior(page, automated) {
  if (!downloadSessionPage || downloadSessionPage.isClosed()) {
    downloadSession = await context.newCDPSession(page);
    downloadSessionPage = page;
  }
  await downloadSession.send('Browser.setDownloadBehavior', {
    behavior: automated ? 'allowAndName' : 'allow',
    downloadPath: automated ? automatedDownloads : manualDownloads,
    eventsEnabled: automated,
  });
}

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

async function confirmExcelExport(page) {
  const confirmations = [];
  for (const frame of page.frames().filter(trustedFrame)) {
    const warnings = await visible(frame.getByText(/\btable cells are to be exported\b/i));
    for (const warning of warnings) {
      // SAP renders this prompt in the page. Scope OK to the warning's own container.
      const dialog = warning.locator('xpath=ancestor-or-self::*[contains(., "Do you want to continue?") and contains(., "Export to Microsoft Excel")][1]');
      if (!await dialog.getByText('Export to Microsoft Excel', { exact: true }).first().isVisible()) continue;
      const ok = await visible(dialog.getByText('OK', { exact: true }));
      const cancel = await visible(dialog.getByText('Cancel', { exact: true }));
      if (ok.length === 1 && cancel.length === 1) confirmations.push(ok[0]);
    }
  }
  if (confirmations.length !== 1) return false;
  await confirmations[0].click({ timeout: 3000 });
  return true;
}

async function openBrowser(args) {
  if (context) {
    const pages = context.pages();
    if (pages.length) { await pages.at(-1).bringToFront(); return true; }
    await context.close();
    context = null;
  }
  target = new URL(args.url);
  manualDownloads = args.downloads;
  automatedDownloads = path.join(args.profile, 'automation-downloads');
  await fs.mkdir(automatedDownloads, { recursive: true });
  downloadSessionPage = null;
  context = await chromium.launchPersistentContext(args.profile, {
    channel: args.channel || undefined, headless: args.headless,
    acceptDownloads: true, downloadsPath: automatedDownloads, viewport: null, timeout: 20000,
  });
  const page = context.pages()[0] || await context.newPage();
  try { await downloadBehavior(page, false); }
  catch (error) { await context.close(); context = null; throw error; }
  try { await page.goto(args.url, { waitUntil: 'domcontentloaded', timeout: 30000 }); }
  catch { throw new Error('SNC 页面暂时无法打开，请在已打开的窗口检查网络或登录地址后重试。'); }
  return true;
}

async function exportList(args) {
  const detail = args.mode === 'detail';
  const title = detail ? /^Min\/Max Replenishment Details(?:\s*-\s*(?:Product|Location) View)?$/i : /^Due List for Planned Receipts\s*\(SMI\)$/i;
  const view = detail ? 'Detail/Grid 补货详情' : 'Due List 计划收货到期清单';
  if (!context) throw new Error(`请先打开 SNC 窗口，登录并查询${view}。`);
  const matches = [];
  for (const page of context.pages()) {
    for (const frame of page.frames()) {
      if (!trustedFrame(frame)) continue;
      const titles = await visible(frame.getByText(title, { exact: true }));
      if (titles.length) matches.push({ page, frame });
    }
  }
  if (matches.length !== 1) throw new Error(`请在助手窗口登录并进入唯一的${view}页，完成查询后再运行。`);
  const { page, frame } = matches[0];
  if ((await visible(frame.locator('[aria-busy="true"]'))).length) throw new Error('清单仍在加载，请等查询完成后再运行。');
  const exportCandidates = frame.getByRole('button', { name: /^Export\s*$/i })
    .or(frame.getByTitle('Export', { exact: true }))
    .or(frame.getByText('Export', { exact: true })).filter({ visible: true });
  // The union deduplicates the same DOM element. A caption nested inside its
  // own export button is one control; distinct controls remain ambiguous.
  const roots = await exportCandidates.evaluateAll(nodes => nodes.map(node =>
    !nodes.some(other => other !== node && other.contains(node))));
  const controls = (await exportCandidates.all()).filter((_, index) => roots[index]);
  if (controls.length !== 1) throw new Error(`无法唯一定位${view}的 Export 控件，页面布局需要适配。`);
  const folder = path.join(args.incoming, randomUUID());
  await fs.mkdir(folder, { recursive: true });
  try {
    await controls[0].click({ timeout: 10000 });
    // SAP menus may render asynchronously in a parent frame. Wait for the
    // observed Excel item, not a fixed one-second delay or a column menu.
    const deadline = Date.now() + 10000;
    let choices = [];
    while (Date.now() < deadline) {
      choices = [];
      for (const menuFrame of page.frames()) {
        if (trustedFrame(menuFrame)) choices.push(...await visible(menuFrame.getByText('Export to Microsoft Excel', { exact: true })));
      }
      if (choices.length) break;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    if (choices.length !== 1) throw new Error(choices.length ? 'Excel 导出菜单有多个匹配项，无法确定本次导出。' : 'Export 菜单未出现 Export to Microsoft Excel；未点击其他操作，请检查页面。');
    try {
      // Only an assistant-triggered export needs Playwright's temporary UUID file.
      await downloadBehavior(page, true);
      const pending = page.waitForEvent('download', { timeout: 150000 });
      pending.catch(() => {});
      await choices[0].click({ timeout: 10000 });
      let download;
      while (!download) {
        download = await Promise.race([pending, new Promise(resolve => setTimeout(resolve, 300))]);
        if (!download && await confirmExcelExport(page)) {
          download = await pending;
        }
      }
      if (await download.failure()) throw new Error('本次下载失败。');
      const name = path.basename(download.suggestedFilename()) || 'export.xlsx';
      const filename = path.join(folder, name);
      await download.saveAs(filename);
      if (!(await fs.stat(filename)).size) throw new Error('本次下载为空。');
      return filename;
    } finally {
      // The user may export manually after an automatic attempt, including a failed one.
      const [remainingPage] = context.pages();
      if (remainingPage) await downloadBehavior(remainingPage, false);
    }
  } catch (error) {
    if (error.name === 'TimeoutError') throw new Error(`${view}导出超时，未取得本次完整下载。请检查 SNC 是否仍显示 Excel 导出确认框；可在 SNC 手动导出并导入本地文件。`);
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
