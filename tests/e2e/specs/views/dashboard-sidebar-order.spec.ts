import { expect, test } from '../../fixtures';

test('sidebar apps can be reordered and hidden without moving Home', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard');
  const sidebar = page.getByRole('navigation', { name: 'Боковое меню' });
  await expect(sidebar.getByRole('link').first()).toHaveAccessibleName('Главная');
  const first = await sidebar.getByRole('link').nth(1).getAttribute('aria-label');
  const second = await sidebar.getByRole('link').nth(2).getAttribute('aria-label');
  const third = await sidebar.getByRole('link').nth(3).getAttribute('aria-label');
  expect(first).toBeTruthy();
  expect(second).toBeTruthy();
  expect(third).toBeTruthy();

  await page.getByRole('button', { name: 'Боковое меню', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Изменить приложения' }).click();
  const dialog = page.getByRole('dialog', { name: 'Приложения в боковом меню' });
  const drag = dialog.getByRole('button', { name: 'Перетащить: ' + second, exact: true });
  const destination = dialog.getByRole('button', { name: 'Перетащить: ' + first, exact: true });
  const from = (await drag.boundingBox())!;
  const to = (await destination.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 12 });
  await page.mouse.up();
  await expect(dialog.getByRole('button', { name: /^Перетащить:/ }).first())
    .toHaveAccessibleName('Перетащить: ' + second);
  await page.waitForTimeout(100);
  await dialog.getByRole('switch', { name: 'Показывать: ' + third, exact: true }).press('Space');
  await dialog.getByRole('button', { name: 'Сохранить', exact: true }).click();
  await expect(dialog).toBeHidden();

  await page.reload();
  await expect(sidebar.getByRole('link').first()).toHaveAccessibleName('Главная');
  await expect(sidebar.getByRole('link').nth(1)).toHaveAccessibleName(second!);
  await expect(sidebar.getByRole('link', { name: third!, exact: true })).toHaveCount(0);
  await expect(page).toHaveURL(/\/dashboard$/);
});
