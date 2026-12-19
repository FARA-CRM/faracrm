import { expect, test, type Page } from "@playwright/test";

/**
 * Вешает наблюдатель на #root, чтобы поймать даже кратковременное
 * мигание английского или русского текста при рендере страницы.
 */
async function trackRenderedLanguages(page: Page, initialI18nLng: "ru" | "en") {
  await page.addInitScript(
    ({ lng }) => {
      localStorage.setItem("i18nextLng", lng);

      const seen: string[] = [];
      Object.assign(window, { orderLanguageLabels: seen });

      new MutationObserver(() => {
        const text = document.getElementById("root")?.textContent ?? "";
        if (text.includes("General information")) seen.push("en");
        if (text.includes("Основная информация")) seen.push("ru");
      }).observe(document, {
        subtree: true,
        childList: true,
        characterData: true,
      });
    },
    { lng: initialI18nLng },
  );
}

test("перезагрузка (F5) сохраняет русский язык без мигания английского", async ({
  page,
}) => {
  // Имитируем нормальную работу пользователя: в localStorage уже сохранён 'ru'
  await trackRenderedLanguages(page, "ru");

  await page.goto("/sales/create");

  // Проверяем, что страница открылась на русском и атрибуты выставлены верно
  await expect(
    page.getByText("Основная информация", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");

  // Убеждаемся, что за всё время загрузки (включая ответ API профиля) ни разу не мелькнул 'en'
  const labels = await page.evaluate(
    () =>
      (window as Window & { orderLanguageLabels: string[] })
        .orderLanguageLabels,
  );
  expect(labels).toContain("ru");
  expect(labels).not.toContain("en");
});

test("смена сотрудника на одном ПК переключает язык на язык нового профиля из БД", async ({
  page,
}) => {
  // Допустим, предыдущий сотрудник оставил в браузере английский ('en'),
  // а текущий вошедший пользователь в БД настроен на русский (lang_id: 2)
  await trackRenderedLanguages(page, "en");

  await page.goto("/sales/create");

  // После подгрузки профиля из БД UserMenu синхронизирует i18n с языком аккаунта ('ru')
  await expect(
    page.getByText("Основная информация", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem("i18nextLng")))
    .toBe("ru");
});
