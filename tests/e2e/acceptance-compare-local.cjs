const { chromium, expect } = require('@playwright/test');

const stands = [
  { label: 'master', origin: 'http://127.0.0.1:5184' },
  { label: 'integration', origin: 'http://127.0.0.1:5183' },
];
const login = process.env.FARA_ACCEPTANCE_LOGIN || 'admin';
const password = process.env.FARA_ACCEPTANCE_PASSWORD || 'admin';

async function run(browser, stand) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  try {
    const signIn = await context.request.post(stand.origin + '/api/signin', { data: { login, password } });
    expect(signIn.ok()).toBeTruthy();
    const session = await signIn.json();
    const headers = { Authorization: 'Bearer ' + session.token };
    const api = (path, data) => context.request.post(stand.origin + '/api' + path, { headers, data });
    const check = (async (path, data) => {
      const result = await api(path, data);
      if (!result.ok()) throw new Error(stand.label + ' ' + path + ': ' + result.status() + ' ' + await result.text());
      return result.json();
    });
    const name = 'Acceptance comparison task';
    const tasks = await check('/auto/tasks/search', { fields: ['id'], filter: [['name', '=', name]], limit: 1 });
    if (!tasks.data.length) {
      const today = new Date();
      const tomorrow = new Date(today.getTime() + 86400000);
      const project = await check('/auto/project', { name: 'Acceptance comparison project' });
      await check('/auto/tasks', { name, project_id: project.id, stage_id: 1, user_id: session.user_id.id, date_start: today.toISOString(), date_end: tomorrow.toISOString() });
    }

    await context.addInitScript(s => {
      localStorage.setItem('session', JSON.stringify(s));
      localStorage.setItem('mantine-color-scheme-value', 'light');
    }, session);
    const page = await context.newPage();
    const task = page.getByText(name, { exact: true }).first();
    await page.goto(stand.origin + '/tasks');
    await expect(task).toBeVisible();
    await page.getByRole('checkbox').nth(1).click();
    await expect(page.getByRole('button', { name: /Actions|Действия/i }).first()).toBeVisible();
    await page.getByRole('checkbox').nth(1).click();
    await task.click();
    await expect(page).toHaveURL(/\/tasks\/\d+$/);
    await page.goBack();
    await expect(task).toBeVisible();
    for (const [view, icon] of [['kanban', 'layout-kanban'], ['gantt', 'timeline']]) {
      const button = page.locator('button').filter({ has: page.locator('.tabler-icon-' + icon) }).first();
      await button.click();
      await expect(button).toHaveAttribute('data-variant', 'filled');
      await expect(task).toBeVisible();
      console.log(stand.label, view, 'passed');
    }

    for (const [route, model] of [['/sales', 'sales'], ['/leads', 'leads']]) {
      const records = await check('/auto/' + model + '/search', { fields: ['id', 'name'], limit: 1, sort: 'id', order: 'asc' });
      expect(records.data).toHaveLength(1);
      const record = records.data[0];
      await page.goto(stand.origin + route + '/' + record.id);
      await expect(page.locator('main input').first()).toHaveValue(record.name);
    }
    await page.goto(stand.origin + '/chat');
    await expect(page.getByRole('button', { name: 'Open app launcher' }).filter({ visible: true }).first()).toBeVisible();
    await page.setViewportSize({ width: 390, height: 850 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    console.log(stand.label, 'list selection, detail and back, sales and leads, chat and 390 px passed');
  } finally { await context.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try { for (const stand of stands) await run(browser, stand); }
  finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
