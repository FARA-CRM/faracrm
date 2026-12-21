import { expect, test } from "../../fixtures";

test("customer chat labels and source filter use linked connectors", async ({
  api,
  adminSession,
  page,
}) => {
  const suffix = crypto.randomUUID().slice(0, 8);
  const telegramName = `Telegram E2E ${suffix}`;
  const maxName = `MAX E2E ${suffix}`;

  const contactTypesRes = await api.searchRecords(
    adminSession,
    "contact_type",
    {
      fields: ["id", "name"],
      filter: [["name", "in", ["telegram", "max_bot"]]],
      limit: 10,
    },
  );

  const telegramContactType = contactTypesRes.data.find(
    (t) => t.name === "telegram",
  );
  const maxContactType = contactTypesRes.data.find((t) => t.name === "max_bot");

  expect(
    telegramContactType,
    "Тип контакта telegram должен существовать",
  ).toBeDefined();
  expect(
    maxContactType,
    "Тип контакта max_bot должен существовать",
  ).toBeDefined();

  const createdRecords: { model: string; id: number }[] = [];
  const createdChatIds: number[] = [];

  try {
    const telegram = await api.createRecord(adminSession, "chat_connector", {
      name: telegramName,
      type: "telegram",
      category: "messenger",
      contact_type_id: telegramContactType!.id,
    });
    createdRecords.push({ model: "chat_connector", id: telegram.id });

    const max = await api.createRecord(adminSession, "chat_connector", {
      name: maxName,
      type: "max_bot",
      category: "messenger",
      contact_type_id: maxContactType!.id,
    });
    createdRecords.push({ model: "chat_connector", id: max.id });

    const chats: string[] = [];
    const setups = [
      {
        connector: telegram,
        connectorName: telegramName,
        contactTypeId: telegramContactType!.id,
      },
      {
        connector: max,
        connectorName: maxName,
        contactTypeId: maxContactType!.id,
      },
    ] as const;

    for (const { connector, connectorName, contactTypeId } of setups) {
      const name = `Клиент ${connectorName}`;
      const partner = await api.createRecord(adminSession, "partners", {
        name,
      });
      createdRecords.push({ model: "partners", id: partner.id });

      const contact = await api.createRecord(adminSession, "contact", {
        name: `e2e_${suffix}_${connector.id}`,
        partner_id: partner.id,
        contact_type_id: contactTypeId,
        value: `e2e_${suffix}_${connector.id}`,
        active: true,
      });
      createdRecords.push({ model: "contact", id: contact.id });

      const response = await api.request(adminSession, "POST", "/chats", {
        name,
        chat_type: "group",
        partner_ids: [partner.id],
        user_ids: [],
      });
      expect(response.ok).toBe(true);
      const chat = await response.json();
      const chatId = chat.data?.id ?? chat.id;
      createdChatIds.push(chatId);

      const extChat = await api.createRecord(
        adminSession,
        "chat_external_chat",
        {
          external_id: `e2e-${suffix}-${connector.id}`,
          chat_id: chatId,
          connector_id: connector.id,
        },
      );
      createdRecords.push({ model: "chat_external_chat", id: extChat.id });

      chats.push(name);
    }

    await page.goto("/chat?section=clients");
    await expect(page.getByText(chats[0], { exact: true })).toBeVisible();
    await expect(page.getByText(chats[1], { exact: true })).toBeVisible();
    const listTitle = page.getByText(chats[0], { exact: true });
    await expect(
      listTitle.locator("..").getByRole("img", { name: telegramName }),
    ).toBeVisible();

    await page.getByRole("button", { name: "Источник" }).click();
    await page.getByRole("menuitem", { name: telegramName }).click();
    await expect(page).toHaveURL(
      new RegExp(`connector_id=${telegram.id}(?:&|$)`),
    );
    await expect(page.getByText(chats[1], { exact: true })).toHaveCount(0);

    await page.getByText(chats[0], { exact: true }).click();
    await expect(page.getByRole("img", { name: telegramName })).toHaveCount(2);
    const titleRows = page
      .getByText(chats[0], { exact: true })
      .locator("..")
      .filter({ has: page.getByRole("img", { name: telegramName }) });
    await expect(titleRows).toHaveCount(2);
    await page.getByTitle("Настройки чата", { exact: true }).click();
    await page
      .getByRole("switch", { name: "Значки каналов в шапке чата" })
      .press("Space");
    await expect(page.getByRole("img", { name: telegramName })).toHaveCount(1);
    await page.keyboard.press("Escape");
    await page.reload();
    await expect(page.getByText(chats[1], { exact: true })).toHaveCount(0);

    await expect(page.getByRole("img", { name: telegramName })).toHaveCount(1);

    await page.getByTitle("Меню", { exact: true }).click();
    await page
      .getByRole("switch", { name: "Значки каналов в списке чатов" })
      .press("Space");
    await expect(page.getByRole("img", { name: telegramName })).toHaveCount(0);
    await page.keyboard.press("Escape");

    await page.getByRole("button", { name: telegramName }).click();
    await page.getByRole("menuitem", { name: "Все источники" }).click();
    await expect(page.getByText(chats[1], { exact: true })).toBeVisible();
  } finally {
    for (const chatId of createdChatIds) {
      await api.deleteChat(adminSession, chatId).catch(() => {});
    }
    for (const { model, id } of createdRecords.reverse()) {
      await api.deleteRecord(adminSession, model, id).catch(() => {});
    }
  }
});
