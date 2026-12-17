import { expect, test } from '../../fixtures';

test('customer chat labels and source filter use linked connectors', async ({
  api,
  adminSession,
  page,
}) => {
  const suffix = crypto.randomUUID().slice(0, 8);
  const telegramName = `Telegram E2E ${suffix}`;
  const maxName = `MAX E2E ${suffix}`;
  const telegram = await api.createRecord(adminSession, 'chat_connector', {
    name: telegramName,
    type: 'telegram',
    category: 'messenger',
  });
  const max = await api.createRecord(adminSession, 'chat_connector', {
    name: maxName,
    type: 'max_bot',
    category: 'messenger',
    active: false,
  });
  const chats: string[] = [];
  for (const [connector, connectorName] of [[telegram, telegramName], [max, maxName]] as const) {
    const name = `Клиент ${connectorName}`;
    const partner = await api.createRecord(adminSession, 'partners', { name });
    const response = await api.request(adminSession, 'POST', '/chats', {
      name,
      chat_type: 'group',
      partner_ids: [partner.id],
      user_ids: [],
    });
    expect(response.ok).toBe(true);
    const chat = await response.json();
    await api.createRecord(adminSession, 'chat_external_chat', {
      external_id: `e2e-${suffix}-${connector.id}`,
      chat_id: chat.data?.id ?? chat.id,
      connector_id: connector.id,
    });
    chats.push(name);
  }

  await page.goto('/chat?section=clients');
  await expect(page.getByText(chats[0], { exact: true })).toBeVisible();
  await expect(page.getByText(chats[1], { exact: true })).toBeVisible();
  const listTitle = page.getByText(chats[0], { exact: true });
  await expect(listTitle.locator('..').getByRole('img', { name: telegramName })).toBeVisible();
  await expect(page.getByText(chats[1], { exact: true }).locator('..').getByRole('img', { name: maxName })).toBeVisible();

  await page.getByRole('button', { name: 'Источник' }).click();
  await page.getByRole('menuitem', { name: telegramName }).click();
  await expect(page).toHaveURL(new RegExp(`connector_id=${telegram.id}(?:&|$)`));
  await expect(page.getByText(chats[1], { exact: true })).toHaveCount(0);

  await page.getByText(chats[0], { exact: true }).click();
  await expect(page.getByRole('img', { name: telegramName })).toHaveCount(2);
  const titleRows = page.getByText(chats[0], { exact: true }).locator('..')
    .filter({ has: page.getByRole('img', { name: telegramName }) });
  await expect(titleRows).toHaveCount(2);
  await page.getByTitle('Опции', { exact: true }).and(page.locator('[data-size=lg]')).click();
  await page.getByRole('menuitem', { name: 'Значки каналов в шапке чата' }).click();
  await expect(page.getByRole('img', { name: telegramName })).toHaveCount(1);
  await page.keyboard.press('Escape');
  await page.reload();
  await expect(page.getByText(chats[1], { exact: true })).toHaveCount(0);

  await expect(page.getByRole('img', { name: telegramName })).toHaveCount(1);

  await page.getByTitle('Меню', { exact: true }).click();
  await page.getByRole('switch', { name: 'Значки каналов в списке чатов' }).press('Space');
  await expect(page.getByRole('img', { name: telegramName })).toHaveCount(0);
  await page.keyboard.press('Escape');

  await page.getByRole('button', { name: telegramName }).click();
  await page.getByRole('menuitem', { name: 'Все источники' }).click();
  await page.getByText(chats[1], { exact: true }).click();
  await page.getByTitle('Опции', { exact: true }).and(page.locator('[data-size=lg]')).click();
  await page.getByRole('menuitem', { name: 'Значки каналов в шапке чата' }).click();
  await expect(page.getByRole('img', { name: maxName })).toHaveCount(1);
});
