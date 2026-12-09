import { expect, test, type Page } from '@playwright/test';

async function forceOldCache(page: Page, legacy: boolean) {
  await page.addInitScript(({ legacy }) => {
    const raw = localStorage.getItem('session');
    if (!raw) return;
    const session = JSON.parse(raw);
    if (legacy) delete session.user_id.lang_code;
    else session.user_id.lang_code = 'ru';
    localStorage.setItem('session', JSON.stringify(session));
    localStorage.setItem('i18nextLng', 'en');

    // Keep an audit of visible form labels, including transient renders.
    const seen: string[] = [];
    Object.assign(window, { orderLanguageLabels: seen });
    new MutationObserver(() => {
      const text = document.getElementById('root')?.textContent ?? '';
      if (text.includes('General information')) seen.push('en');
      if (text.includes('Основная информация')) seen.push('ru');
    }).observe(document, { subtree: true, childList: true, characterData: true });
  }, { legacy });
}

for (const legacy of [false, true]) {
  test(`refresh keeps the account language with a ${legacy ? 'legacy' : 'current'} session`, async ({ page }) => {
    await forceOldCache(page, legacy);
    let resolveLanguage: (() => void) | undefined;
    let languageRequested = false;
    await page.route(/\/sessions\/language$/, async route => {
      languageRequested = true;
      await new Promise<void>(resolve => { resolveLanguage = resolve; });
      await route.fulfill({ json: { code: 'ru' } });
    });
    try {
      await page.goto('/sales/create');
      if (legacy) {
        await expect.poll(() => languageRequested).toBe(true);
        await expect(page.getByText('General information', { exact: true })).toHaveCount(0);
        resolveLanguage?.();
      }

      await expect(page.getByText('Основная информация', { exact: true })).toBeVisible();
      await expect(page.locator('html')).toHaveAttribute('lang', 'ru');
      const labels = await page.evaluate(() => (window as Window & { orderLanguageLabels: string[] }).orderLanguageLabels);
      expect(labels).toContain('ru');
      expect(labels).not.toContain('en');
      expect(languageRequested).toBe(legacy);
    } finally {
      resolveLanguage?.();
    }
  });
}
