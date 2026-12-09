import { expect, test } from '../../fixtures';

test('chat sections can be reordered and the first section becomes the default', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/chat?section=records');
  await page.getByRole('button', { name: 'Изменить порядок разделов', exact: true })
    .click({ timeout: 5000 });

  const dialog = page.getByRole('dialog', { name: 'Порядок разделов чата' });
  const staff = dialog.getByRole('button', { name: 'Перетащить: Сотрудники' });
  const records = dialog.getByRole('button', { name: 'Перетащить: Документы' });
  await expect(staff).toBeVisible();
  await expect(records).toBeVisible();
  const from = (await records.boundingBox())!;
  const to = (await staff.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 12 });
  await page.mouse.up();
  await expect(dialog.getByRole('button', { name: /^Перетащить:/ }).first())
    .toHaveAccessibleName('Перетащить: Документы');
  // dnd-kit suppresses the click immediately following a pointer drop.
  await page.waitForTimeout(100);
  await dialog.getByRole('switch', { name: 'Показывать: Сотрудники', exact: true }).press('Space');
  await expect(dialog.getByRole('switch', { name: 'Показывать: Сотрудники', exact: true })).not.toBeChecked();
  await dialog.getByRole('button', { name: 'Сохранить', exact: true }).click();
  await expect(dialog).toBeHidden();

  await page.goto('/chat');
  await expect(page.getByRole('button', { name: 'Документы', exact: true }))
    .toHaveAttribute('data-active', 'true');
  await expect(page.getByRole('button', { name: 'Сотрудники', exact: true })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('button', { name: 'Документы', exact: true }))
    .toHaveAttribute('data-active', 'true');

  await page.goto('/chat?section=clients');
  await expect(page.getByRole('button', { name: 'Клиенты', exact: true }))
    .toHaveAttribute('data-active', 'true');
});

test('the section order editor is available on mobile and can be cancelled', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto('/chat?section=clients');
  const main = page.getByRole('main');
  await main.getByRole('button', { name: 'Изменить порядок разделов', exact: true }).click();

  const dialog = page.getByRole('dialog', { name: 'Порядок разделов чата' });
  const staffVisibility = dialog.getByRole('switch', { name: 'Показывать: Сотрудники', exact: true });
  await staffVisibility.press('Space');
  await expect(staffVisibility).not.toBeChecked();
  await dialog.getByRole('button', { name: 'Отмена', exact: true }).click();
  await expect(dialog).toBeHidden();

  await page.goto('/chat');
  await expect(main.getByRole('button', { name: 'Сотрудники', exact: true }))
    .toHaveAttribute('data-active', 'true');
});