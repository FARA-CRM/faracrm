import { expect, test } from '@playwright/test';

for (const [width, height] of [[360, 800], [768, 1024], [991, 800], [992, 800], [1280, 800], [1440, 900]]) {
  test(`CRM section navigation at ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/leads');

    if (width < 992) {
      await page.getByRole('button', { name: /^(Приложения|Applications)$/ }).click();
      const apps = page.getByRole('dialog');
      await expect(apps.getByRole('button', { name: /^(Главная|Home)$/ })).toBeVisible();
      await apps.getByRole('button', { name: 'Киоск приложений', exact: true }).click();
      const closeKiosk = page.getByRole('button', { name: 'Close app launcher' });
      await expect(closeKiosk).toBeVisible();
      await closeKiosk.click();
    }

    await page.getByRole('button', { name: 'Open submenu', exact: true }).click();
    const menu = page.getByRole('dialog');
    await expect(menu).toBeVisible();
    await menu.getByText(/^(Заказы|Orders)$/i).click();
    await expect(page).toHaveURL(/\/sales(?:[/?#]|$)/);

    const strip = page.getByTestId('section-menu-strip');
    if (width >= 992) {
      await expect(strip).toBeVisible();
      await expect.poll(() => strip.evaluate(el => {
        const tops = Array.from(el.children, child => child.getBoundingClientRect().top);
        return Math.max(...tops) - Math.min(...tops);
      })).toBeLessThan(12);
    } else {
      await expect(strip).toBeHidden();
    }
  });
}
