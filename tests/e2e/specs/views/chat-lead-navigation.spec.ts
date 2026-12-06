import { expect, test } from '../../fixtures';

test('a customer chat opens its lead, whose chat panel and order use the same customer', async ({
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
  const chatId = chat.data?.id ?? chat.id;
  const message = 'Chat history for ' + name;
  await api.sendMessage(adminSession, chatId, message);
  await page.goto(`/chat?open=${chatId}`);
  await page.getByRole('link', { name: /^(Открыть лид клиента|Open customer lead)$/ }).click();
  await expect(page).toHaveURL(new RegExp(`/leads/${lead.id}(?:[?#]|$)`));

  await page.getByTitle(/^(Чат|Chat)$/).click();
  await expect(page.getByText(message, { exact: true })).toBeVisible();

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

  const secondName = `${name} (second lead)`;
  const secondLead = await api.createRecord(adminSession, 'leads', {
    name: secondName,
    partner_id: partner.id,
    stage_id: stages.data[0].id,
  });
  await page.goto(`/chat?open=${chatId}`);
  await page.getByRole('button', { name: /^(Лиды клиента|Customer leads)$/ }).click();
  await expect(page.getByRole('menuitem', { name, exact: true })).toBeVisible();
  await page.getByRole('menuitem', { name: secondName, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/leads/${secondLead.id}(?:[?#]|$)`));
});
