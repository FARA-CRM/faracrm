import { expect, test } from '../../fixtures';

test('a customer chat opens its lead and the lead creates a linked order', async ({
  api,
  adminSession,
  page,
}) => {
  const name = `CRM navigation ${crypto.randomUUID()}`;
  const partner = await api.createRecord(adminSession, 'partners', { name });
  const stages = await api.searchRecords(adminSession, 'lead_stage', { fields: ['id'], limit: 1 });
  expect(stages.data).toHaveLength(1);
  const lead = await api.createRecord(adminSession, 'leads', {
    name,
    partner_id: partner.id,
    stage_id: stages.data[0].id,
  });
  const chatResponse = await api.request(adminSession, 'POST', '/chats', {
    name,
    chat_type: 'group',
    partner_ids: [partner.id],
    user_ids: [],
  });
  expect(chatResponse.ok).toBe(true);
  const chat = await chatResponse.json();
  await page.goto(`/chat?open=${chat.data?.id ?? chat.id}`);
  await page.getByRole('button', { name: /^(Лиды клиента|Customer leads)$/ }).click();
  await page.getByRole('menuitem', { name, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/leads/${lead.id}(?:[?#]|$)`));

  const returnToChat = page.getByRole('link', { name: /^(Открыть чат клиента|Open customer chat)$/ });
  await expect(returnToChat).toHaveAttribute('href', `/chat?open=${chat.data?.id ?? chat.id}`);
  await returnToChat.click();
  await expect(page).toHaveURL(/\/chat\?open=\d+/);
  await page.getByRole('button', { name: /^(Лиды клиента|Customer leads)$/ }).click();
  await page.getByRole('menuitem', { name, exact: true }).click();

  const create = page.getByRole('button', { name: /^(Создать заказ|Create order)$/ });
  await create.click();
  await expect(page).toHaveURL(/\/sales\/\d+/);
  const saleId = Number(new URL(page.url()).pathname.split('/').pop());
  const sales = await api.searchRecords(adminSession, 'sales', {
    fields: ['id', 'lead_id', 'partner_id'],
    filter: [['id', '=', saleId]],
  });
  expect(sales.data[0]?.lead_id?.id).toBe(lead.id);
  expect(sales.data[0]?.partner_id?.id).toBe(partner.id);
});
