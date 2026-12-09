import { expect, test } from '../../fixtures';

test('merge duplicate leads, move orders and archive the duplicate', async ({
  api,
  adminSession,
  user2Session,
  page,
}) => {
  const name = `Lead merge ${crypto.randomUUID().slice(0, 8)}`;
  const partner = await api.createRecord(adminSession, 'partners', { name });
  const stages = await api.searchRecords(adminSession, 'lead_stage', { fields: ['id'], limit: 1 });
  expect(stages.data).toHaveLength(1);
  const primaryName = name + ' Primary';
  const duplicateName = name + ' Duplicate';
  const primary = await api.createRecord(adminSession, 'leads', {
    name: primaryName,
    partner_id: partner.id,
    stage_id: stages.data[0].id,
  });
  const duplicate = await api.createRecord(adminSession, 'leads', {
    name: duplicateName,
    partner_id: partner.id,
    stage_id: stages.data[0].id,
  });
  const createOrder = () => api.request(adminSession, 'POST', `/leads/${duplicate.id}/create_sale`);
  const orderResponse = await createOrder();
  expect(orderResponse.ok).toBe(true);
  const { sale_id: saleId } = await orderResponse.json();
  const url = `/leads/${primary.id}/merge`;
  const selection = { duplicate_lead_ids: [duplicate.id] };

  const forbidden = await api.request(user2Session, 'POST', url + '/preview', selection);
  expect(forbidden.status).toBe(403);
  const preview = await api.request(adminSession, 'POST', url + '/preview', selection);
  expect(preview.ok).toBe(true);
  const { revision } = await preview.json();
  const extraOrder = await createOrder();
  expect(extraOrder.ok).toBe(true);
  const stale = await api.request(adminSession, 'POST', url, { ...selection, revision });
  expect(stale.status).toBe(409);

  await page.addInitScript(() => localStorage.setItem('viewType_leads', 'list'));
  await page.goto('/leads');
  for (const leadName of [primaryName, duplicateName]) {
    const row = page.getByRole('row').filter({ hasText: leadName });
    await row.getByRole('checkbox').check();
  }
  await page.getByRole('button', { name: /^(Actions|Действия)$/ }).click();
  const mergeAction = page.getByRole('menuitem', { name: 'Объединить лиды' });
  await expect(mergeAction.locator('svg')).toBeVisible();
  await mergeAction.click();
  const dialog = page.getByRole('dialog', { name: 'Объединить лиды' });
  await dialog.getByLabel('Основной лид').click();
  await page.getByRole('option', { name: new RegExp(primaryName) }).click();
  await dialog.getByRole('button', { name: 'Проверить' }).click();
  await expect(dialog.getByText('Лидов будет архивировано: 1')).toBeVisible();
  await expect(dialog.getByText('Заказов будет перенесено: 2')).toBeVisible();
  await dialog.getByRole('button', { name: 'Объединить', exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/leads/${primary.id}$`));

  const orders = await api.searchRecords(adminSession, 'sales', {
    fields: ['id', 'lead_id', 'partner_id'],
    filter: [['id', '=', saleId]],
  });
  expect(orders.data[0]?.lead_id?.id).toBe(primary.id);
  expect(orders.data[0]?.partner_id?.id).toBe(partner.id);
  const leads = await api.searchRecords(adminSession, 'leads', {
    fields: ['id', 'active'],
    filter: [['id', '=', duplicate.id], ['active', '=', false]],
  });
  expect(leads.data).toEqual([{ id: duplicate.id, active: false }]);

  const aliasOrder = await createOrder();
  expect(aliasOrder.ok).toBe(true);
  const { sale_id: aliasId } = await aliasOrder.json();
  const newOrders = await api.searchRecords(adminSession, 'sales', {
    fields: ['id', 'lead_id'],
    filter: [['id', '=', aliasId]],
  });
  expect(newOrders.data[0]?.lead_id?.id).toBe(primary.id);
});
