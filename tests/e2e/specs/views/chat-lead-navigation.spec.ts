import { expect, test } from "../../fixtures";

test("a customer chat opens its lead, whose chat panel and order use the same customer", async ({
  api,
  adminSession,
  page,
}) => {
  const openChatMoreMenu = async () => {
    const dotsBtn = page.locator("button:has(svg.tabler-icon-dots)").last();
    await expect(dotsBtn).toBeVisible();
    await dotsBtn.click();
  };

  const name = `CRM navigation ${crypto.randomUUID()}`;
  const partner = await api.createRecord(adminSession, "partners", { name });
  const stages = await api.searchRecords(adminSession, "lead_stage", {
    fields: ["id"],
    limit: 1,
  });
  expect(stages.data).toHaveLength(1);
  const archivedLead = await api.createRecord(adminSession, "leads", {
    name: name + " (archived)",
    active: false,
    partner_id: partner.id,
    stage_id: stages.data[0].id,
  });
  const chatResponse = await api.request(adminSession, "POST", "/chats", {
    name,
    chat_type: "group",
    partner_ids: [partner.id],
    user_ids: [],
  });
  expect(chatResponse.ok).toBe(true);
  const chat = await chatResponse.json();
  const chatId = chat.data?.id ?? chat.id;
  const message = "Chat history for " + name;
  await api.sendMessage(adminSession, chatId, message);

  await page.goto(`/chat?open=${chatId}`);
  await openChatMoreMenu();
  const createLead = page.getByRole("menuitem", {
    name: /^(Создать лид|Create lead)$/,
  });
  await createLead.click({ timeout: 5000 });
  await expect(page).toHaveURL(/\/leads\/create$/);
  await expect(page.getByRole("button", { name, exact: true })).toBeVisible();

  await page.locator('input[data-path="name"]').fill(name);
  const stageField = page.getByText(/^Стадия\s*\*?$/).locator("xpath=../..");
  await stageField.getByRole("button", { name: "Выбрать..." }).click();
  await page.getByRole("option").first().click();
  await page.getByRole("button", { name: /^(Создать|Create)$/ }).click();
  await expect(page).toHaveURL(/\/leads\/\d+$/);
  const leadId = Number(new URL(page.url()).pathname.split("/").pop());
  expect(leadId).not.toBe(archivedLead.id);

  await page.goto(`/chat?open=${chatId}`);
  await openChatMoreMenu();
  await page
    .getByRole("menuitem", {
      name: /^(Открыть лид клиента|Open customer lead)$/,
    })
    .click();
  await expect(page).toHaveURL(new RegExp(`/leads/${leadId}(?:[?#]|$)`));

  await expect(
    page.getByRole("button", { name: /^(Создать заказ|Create order)$/ }),
  ).toBeVisible();

  const sidePanelHeader = page
    .getByText(/^(Чат|Chat)$/, { exact: true })
    .last();
  if (!(await sidePanelHeader.isVisible())) {
    await page
      .getByTitle(/^(Чат|Chat)$/)
      .last()
      .click();
  }

  const fullChat = page.getByRole("link", {
    name: /^(Открыть полный чат|Open full chat)$/,
  });
  await expect(fullChat).toBeVisible();
  await expect(page.getByText(message, { exact: true }).last()).toBeVisible();
  await expect(fullChat).toHaveAttribute("href", `/chat?open=${chatId}`);
  await fullChat.click();
  await expect(page).toHaveURL(/\/chat\?section=clients$/);
  await expect(page.getByText(name, { exact: true })).toHaveCount(2);
  await expect(page.getByText(message, { exact: true }).last()).toBeVisible();

  await openChatMoreMenu();
  await page
    .getByRole("menuitem", {
      name: /^(Открыть лид клиента|Open customer lead)$/,
    })
    .click();
  await expect(page).toHaveURL(new RegExp(`/leads/${leadId}(?:[?#]|$)`));

  const create = page.getByRole("button", {
    name: /^(Создать заказ|Create order)$/,
  });
  await create.click();

  const funnelMenu = page.getByRole("menu", {
    name: /^(Создать заказ|Create order)$/,
  });
  await Promise.race([
    funnelMenu.waitFor({ state: "visible", timeout: 5000 }).catch(() => {}),
    page.waitForURL(/\/sales\/\d+/, { timeout: 5000 }).catch(() => {}),
  ]);
  if (await funnelMenu.isVisible()) {
    await funnelMenu.getByRole("menuitem").first().click();
  }

  await expect(page).toHaveURL(/\/sales\/\d+/);
  const saleId = Number(new URL(page.url()).pathname.split("/").pop());
  const sales = await api.searchRecords(adminSession, "sales", {
    fields: ["id", "lead_id", "partner_id"],
    filter: [["id", "=", saleId]],
  });
  expect(sales.data[0]?.lead_id?.id).toBe(leadId);
  expect(sales.data[0]?.partner_id?.id).toBe(partner.id);

  const secondName = `${name} (second lead)`;
  const secondLead = await api.createRecord(adminSession, "leads", {
    name: secondName,
    partner_id: partner.id,
    stage_id: stages.data[0].id,
  });
  await page.goto(`/chat?open=${chatId}`);
  await openChatMoreMenu();
  await expect(page.getByRole("menuitem", { name, exact: true })).toBeVisible();
  await page.getByRole("menuitem", { name: secondName, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/leads/${secondLead.id}(?:[?#]|$)`));
});
