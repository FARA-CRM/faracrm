# Регрессии экспериментальной рабочей области

Из корня репозитория запустите команды при работающем Vite на 5176 и установленных зависимостях `tests/e2e` и Chromium для Playwright. Для другого порта задайте `FARA_WORKSPACE_ORIGIN`.

```powershell
node tests/e2e/workspace-regression/draft.cjs
node tests/e2e/workspace-regression/layout-draft.cjs
node tests/e2e/workspace-regression/hidden-panels.cjs
```

Сценарии подменяют HTTP-запросы к API и проверяют отмену и подтверждение переходов с черновиком, а также отложенную загрузку скрытой колонки.
