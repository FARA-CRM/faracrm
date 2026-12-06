import { expect, test } from '../../fixtures';

for (const mergeLeads of [false, true]) {
  test(mergeLeads ? 'merge clients and selected duplicate leads' : 'merge clients and keep their leads separate', async ({
    api,
    adminSession,
    user2Session,
    page,
  }) => {
    const suffix = crypto.randomUUID().slice(0, 8);
    const targetName = `CRM ${suffix} Основной клиент`;
    const sourceName = `CRM ${suffix} Дубль клиента`;
    const target = await api.createRecord(adminSession, 'partners', { name: targetName });
    const source = await api.createRecord(adminSession, 'partners', { name: sourceName });
    const stages = await api.searchRecords(adminSession, 'lead_stage', { fields: ['id'], limit: 1 });
    expect(stages.data).toHaveLength(1);
    const primaryName = `Заявка ${suffix} основная`;
    const duplicateName = `Заявка ${suffix} повторная`;
    const primary = await api.createRecord(adminSession, 'leads', {
      name: primaryName, partner_id: target.id, stage_id: stages.data[0].id,
    });
    const duplicate = await api.createRecord(adminSession, 'leads', {
      name: duplicateName, partner_id: source.id, stage_id: stages.data[0].id,
    });
    const order = await api.request(adminSession, 'POST', `/leads/${duplicate.id}/create_sale`);
    expect(order.ok).toBe(true);
    const { sale_id: saleId } = await order.json();

    const chatIds: number[] = [];
    for (const [partner, type] of [[target, 'telegram'], [source, 'max_bot']] as const) {
      const connector = await api.createRecord(adminSession, 'chat_connector', {
        name: `CRM ${suffix} ${type}`, type, category: 'messenger',
      });
      const response = await api.request(adminSession, 'POST', '/chats', {
        name: `Chat ${suffix} ${type}`, chat_type: 'group', partner_ids: [partner.id], user_ids: [],
      });
      expect(response.ok).toBe(true);
      const chat = await response.json();
      const chatId = chat.data?.id ?? chat.id;
      chatIds.push(chatId);
      await api.createRecord(adminSession, 'chat_external_chat', {
        external_id: `crm-${suffix}-${type}`, chat_id: chatId, connector_id: connector.id,
      });
    }
    const message = `Сообщение из второго чата ${suffix}`;
    await api.sendMessage(adminSession, chatIds[1], message);

    const email = await api.searchRecords(adminSession, 'contact_type', {
      fields: ['id'], filter: [['name', '=', 'email']], limit: 1,
    });
    expect(email.data).toHaveLength(1);
    const contact = await api.createRecord(adminSession, 'contact', {
      name: 'Email', value: `customer-${suffix}@example.test`, contact_type_id: email.data[0].id,
      partner_id: source.id,
    });

    const forbidden = await api.request(user2Session, 'POST', '/partners/merge/preview', {
      target_id: target.id, source_id: source.id,
    });
    expect(forbidden.status).toBe(403);

    await page.goto(`/partners/${target.id}`);
    await page.getByRole('button', { name: 'Объединить клиентов', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Объединить клиентов' });
    await dialog.getByLabel('Карточка, которую нужно присоединить').fill(sourceName);
    await page.getByRole('option', { name: new RegExp(sourceName) }).click();
    await dialog.getByRole('button', { name: 'Проверить' }).click();
    await expect(dialog.getByText('Контактов: 1. Сообщений: 1. Заказов: 1.')).toBeVisible();
    await expect(dialog.getByText('MAX · Telegram')).toBeVisible();

    if (mergeLeads) {
      await dialog.getByLabel('Основной лид').click();
      await page.getByRole('option', { name: new RegExp(primaryName) }).click();
      await dialog.getByRole('checkbox', { name: new RegExp(duplicateName) }).check();
    }
    await dialog.getByRole('button', { name: 'Подтвердить объединение' }).click();
    await expect(dialog).toBeHidden();

    const partners = await api.searchRecords(adminSession, 'partners', {
      fields: ['id', 'active'], filter: [['id', '=', source.id], ['active', '=', false]],
    });
    expect(partners.data).toEqual([{ id: source.id, active: false }]);

    const contacts = await api.searchRecords(adminSession, 'contact', {
      fields: ['id', 'partner_id'], filter: [['id', '=', contact.id]],
    });
    expect(contacts.data[0]?.partner_id?.id).toBe(target.id);

    const leads = await api.searchRecords(adminSession, 'leads', {
      fields: ['id', 'active', 'partner_id'],
      filter: [['id', '=', duplicate.id], ['active', '=', !mergeLeads]],
    });
    expect(leads.data[0]?.partner_id?.id).toBe(target.id);
    expect(leads.data[0]?.active).toBe(!mergeLeads);

    const sales = await api.searchRecords(adminSession, 'sales', {
      fields: ['id', 'partner_id', 'lead_id'], filter: [['id', '=', saleId]],
    });
    expect(sales.data[0]?.partner_id?.id).toBe(target.id);
    expect(sales.data[0]?.lead_id?.id).toBe(mergeLeads ? primary.id : duplicate.id);

    const links = await api.searchRecords(adminSession, 'chat_external_chat', {
      fields: ['id'], filter: [['chat_id', '=', chatIds[0]]],
    });
    expect(links.data).toHaveLength(2);
    await page.goto(`/chat?open=${chatIds[0]}`);
    await expect(page.getByText(message, { exact: true }).last()).toBeVisible();
  });
}
