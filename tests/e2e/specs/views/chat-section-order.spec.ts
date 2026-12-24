import { expect, test, type Page } from "../../fixtures";

test.describe.configure({ mode: "serial" });

async function resetSectionOrder(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/chat?section=clients");
  const editBtn = page.getByRole("button", {
    name: "Изменить порядок разделов",
    exact: true,
  });
  await editBtn.click({ timeout: 5000 });

  const dialog = page.getByRole("dialog", { name: "Порядок разделов чата" });
  const switches = dialog.getByRole("switch");
  const count = await switches.count();
  for (let i = 0; i < count; i++) {
    const sw = switches.nth(i);
    if (!(await sw.isChecked())) {
      await sw.press("Space");
    }
  }

  const staff = dialog.getByRole("button", { name: "Перетащить: Сотрудники" });
  const firstDragBtn = dialog
    .getByRole("button", { name: /^Перетащить:/ })
    .first();
  if (
    (await firstDragBtn.getAttribute("aria-label")) !== "Перетащить: Сотрудники"
  ) {
    await staff.focus();
    await page.keyboard.press("Space");
    for (let i = 0; i < 10; i++) {
      if (
        (await firstDragBtn.getAttribute("aria-label")) ===
        "Перетащить: Сотрудники"
      )
        break;
      await page.keyboard.press("ArrowUp");
    }
    await page.keyboard.press("Space");
  }

  const savePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("users") &&
      resp.request().method() !== "GET" &&
      resp.ok(),
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  await savePromise;
  await expect(dialog).toBeHidden();
}

test.beforeEach(async ({ page }) => {
  await resetSectionOrder(page);
});

test.afterEach(async ({ page }) => {
  await resetSectionOrder(page);
});

test("chat sections can be reordered and the first section becomes the default", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/chat?section=records");

  const editBtn = page.getByRole("button", {
    name: "Изменить порядок разделов",
    exact: true,
  });
  await editBtn.click({ timeout: 5000 });

  const dialog = page.getByRole("dialog", { name: "Порядок разделов чата" });
  const records = dialog.getByRole("button", { name: "Перетащить: Документы" });
  const firstDragBtn = dialog
    .getByRole("button", { name: /^Перетащить:/ })
    .first();
  await expect(records).toBeVisible();

  await records.focus();
  await page.keyboard.press("Space");
  for (let i = 0; i < 10; i++) {
    const firstName = await firstDragBtn.getAttribute("aria-label");
    if (firstName === "Перетащить: Документы") break;
    await page.keyboard.press("ArrowUp");
  }
  await page.keyboard.press("Space");

  await expect(firstDragBtn).toHaveAccessibleName("Перетащить: Документы");

  const staffSwitch = dialog.getByRole("switch", {
    name: "Показывать: Сотрудники",
    exact: true,
  });
  if (await staffSwitch.isChecked()) {
    await staffSwitch.press("Space");
  }
  await expect(staffSwitch).not.toBeChecked();

  const savePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("users") &&
      resp.request().method() !== "GET" &&
      resp.ok(),
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  await savePromise;
  await expect(dialog).toBeHidden();

  await page.goto("/chat");
  await expect(
    page.getByRole("button", { name: "Документы", exact: true }),
  ).toHaveAttribute("data-active", "true");
  await expect(
    page.getByRole("button", { name: "Сотрудники", exact: true }),
  ).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Документы", exact: true }),
  ).toHaveAttribute("data-active", "true");

  await page.goto("/chat?section=clients");
  await expect(
    page.getByRole("button", { name: "Клиенты", exact: true }),
  ).toHaveAttribute("data-active", "true");
});

test("the section order editor is available on mobile and can be cancelled", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/chat?section=clients");
  const main = page.getByRole("main");
  await main
    .getByRole("button", { name: "Изменить порядок разделов", exact: true })
    .click();

  const dialog = page.getByRole("dialog", { name: "Порядок разделов чата" });
  const staffVisibility = dialog.getByRole("switch", {
    name: "Показывать: Сотрудники",
    exact: true,
  });
  await staffVisibility.press("Space");
  await expect(staffVisibility).not.toBeChecked();
  await dialog.getByRole("button", { name: "Отмена", exact: true }).click();
  await expect(dialog).toBeHidden();

  await page.goto("/chat");
  await expect(
    main.getByRole("button", { name: "Сотрудники", exact: true }),
  ).toHaveAttribute("data-active", "true");
});
