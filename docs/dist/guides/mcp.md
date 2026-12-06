# Подключение MCP к FARA CRM

1. Примените `migrations/2026-12-06_mcp_tokens.sql` к базе FARA по процедуре вашей установки **до** включения модуля. Это служебная таблица MCP, её схема управляется SQL, а доступ к токенам проходит через отдельные административные маршруты. Скрипт можно применить повторно. При обновлении ранней версии он добавляет счётчики вызовов, разрешает бессрочные токены и сохраняет сроки ранее выпущенных токенов. Повторно примените скрипт перед обновлением backend.
2. Задайте `FARA_MCP_ENABLED=1` в окружении backend и пересоздайте контейнер с новой версией. По умолчанию маршруты отвечают 404.
3. Войдите в CRM под суперпользователем. Откройте верхнее меню **Настройки → Прочее → MCP → Токены**. Здесь можно увидеть список токенов, выпустить токен для активного пользователя, скопировать секрет один раз и отозвать токен. Вкладка **Каталог инструментов** показывает имена и описания инструментов по приложениям. Можно начать выпуск сразу с набора приложения или выбрать набор в форме. При обычном выпуске выбраны все доступные инструменты. Набор фиксирует список инструментов на момент выпуска. Пустой срок или `ttl_days: null` означает, что токен действует до отзыва. Для автоматизации те же действия доступны через API; маршруты требуют Bearer-токен суперпользователя и HttpOnly cookie той же сессии.
4. Если используете API, вызовите `GET /api/mcp-admin/tools`, чтобы узнать доступные имена инструментов. Выпустите токен через `POST /api/mcp-admin/tokens` с телом, например:

   ```json
   {"label":"Desktop MCP","user_id":42,"tools":["fara_partners_search"],"ttl_days":30}
   ```

5. Скопируйте секрет из диалога выпуска или сохраните поле `token` из ответа API. В MCP-клиенте выберите Streamable HTTP, укажите `https://<ваш-домен>/api/mcp` и передайте `Authorization: Bearer <token>`. Префикс `/api` добавляет прокси FARA. При прямом запросе к backend путь начинается с `/mcp`.

Клиент должен уметь передавать Bearer-токен в заголовке Authorization. Редакция MCP `2026-07-28` использует `server/discover` и передаёт версию в каждом запросе. Эндпоинт поддерживает только эту редакцию. Сервер отвечает JSON. OAuth discovery и браузерные запросы с заголовком Origin в этой версии отсутствуют.

Администратор получает метаданные токенов через `GET /api/mcp-admin/tokens` (до 100 записей, следующая страница через `after_id`) и отзывает токен через `DELETE /api/mcp-admin/tokens/{id}`. Для смены ключа выпустите новый, переключите клиента и отзовите старый. Токен привязан к активному пользователю без прав суперпользователя. Список инструментов дополняет текущие права этого пользователя в CRM. В логах фиксируются идентификаторы токена и пользователя, имя инструмента и результат вызова. Лимит составляет 60 запусков инструмента на токен за календарную минуту.

## Инструменты в бизнес-модулях

Добавьте в приложение метод `mcp_tools()`, возвращающий набор `Tool` из `backend.base.crm.mcp.registry`. Задайте имя с префиксом `fara_<код приложения>_`, модель аргументов Pydantic и асинхронный обработчик. Сервер подключает инструменты установленных приложений. Обработчики этой версии предназначены для чтения и используют обычные операции DotORM в контексте владельца токена. Пример находится в `backend/base/crm/partners/mcp_tools.py`.

### Инструменты чтения

Все поиски принимают `query` от 2 до 100 символов и `limit` от 1 до 50 (по умолчанию 20). Они ищут по части названия в активных записях. FARA применяет текущие ACL и правила владельца токена.

| Приложение | Инструмент | Результат |
| --- | --- | --- |
| Партнёры | `fara_partners_search` | ID и название |
| Лиды | `fara_leads_search` | ID, название и тип: лид или возможность |
| Продажи | `fara_sales_search` | ID, название заказа и дата заказа |
| Задачи | `fara_task_search` | ID, заголовок и крайний срок |
| Товары | `fara_products_search` | ID, название, внутренний артикул и тип |
| Компании | `fara_company_search` | ID и название |

Новые инструменты появляются в каталоге установленных приложений. Чтобы передать их клиенту, выпустите токен с нужным набором инструментов. Разрешения ранее выпущенных токенов не расширяются.

### Дорожная карта

- **Карточки по ID и фильтры по стадиям.** Сначала проверить доступ к связям между объектами: воронкам, проектам и контрагентам. Для списков добавить стабильную пагинацию.
- **Контакты, переписка, файлы и отчёты.** Определить минимальные поля для выдачи, проверить правила доступа к связанным записям, закрытым полям и вложениям.
- **Цены, суммы заказов и платежи.** Согласовать, какие суммы, валюты и строки документов доступны каждой роли, и проверить их на разделённых рабочих пространствах.
- **Создание и изменение записей.** Использовать доменные операции FARA, добавить отдельные разрешения по инструментам и проверить правила записи и повторные вызовы до включения. Удаление, массовые операции и отправка сообщений требуют отдельных сценариев согласования.

## Локальный запуск из PR №87

Используйте отдельный Compose-проект с синтетическими данными. Для стандартного dev-конфига освободите порты 7777 и 8000 или переназначьте их для этого проекта.

```powershell
git fetch origin pull/87/head
git worktree add --detach ../fara-mcp-local FETCH_HEAD
Set-Location ../fara-mcp-local
$env:FARA_MCP_ENABLED = '0'
docker compose -p fara-mcp-local -f docker-compose.dev.yml up -d --build
Get-Content migrations/2026-12-06_mcp_tokens.sql -Raw |
  docker compose -p fara-mcp-local -f docker-compose.dev.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
$env:FARA_MCP_ENABLED = '1'
docker compose -p fara-mcp-local -f docker-compose.dev.yml up -d backend
```

Дождитесь старта backend и создайте в CRM тестового партнёра с названием `MCP synthetic`, а также обычного активного пользователя с правом чтения партнёров. Выпустите токен для этого пользователя по инструкции выше. При работе напрямую через backend страница Swagger находится по адресу `http://127.0.0.1:8000/docs`. Для административного запроса используйте Bearer и cookie **одной** сессии из ответа `POST /signin`. В Swagger можно выполнить вход на том же origin, затем указать Bearer в **Authorize**, если браузер принял сессионную cookie.

### Проверка клиентом

В отдельном Python-окружении установите `python -m pip install mcp==2.3.0`. Сохраните пример как `mcp_smoke.py` и запустите `python mcp_smoke.py`. Секрет вводится через скрытый запрос. Для прямого доступа к backend укажите `http://127.0.0.1:8000/mcp`.

```python
import asyncio
from getpass import getpass

from httpx2 import AsyncClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


async def main():
    url = input("MCP URL [http://127.0.0.1:7777/api/mcp]: ").strip()
    url = url or "http://127.0.0.1:7777/api/mcp"
    token = getpass("Тестовый MCP-токен: ")
    async with AsyncClient(
        headers={"Authorization": f"Bearer {token}"}
    ) as http:
        transport = streamable_http_client(url, http_client=http)
        async with Client(transport, mode="auto") as client:
            assert client.protocol_version == "2026-07-28", client.protocol_version
            tools = await client.list_tools()
            assert "fara_partners_search" in {tool.name for tool in tools.tools}
            result = await client.call_tool(
                "fara_partners_search", {"query": "MCP synthetic"}
            )
            assert not result.is_error, result.content
            assert result.structured_content["partners"]
            print(client.protocol_version, result.structured_content)


asyncio.run(main())
```

Ожидается версия `2026-07-28` и тестовая запись. После проверки отзовите тестовый токен.

## Автоматические проверки

Из корня репозитория запустите `python -m pytest tests/unit/test_mcp.py -q`. Для PostgreSQL используйте **отдельный локальный экземпляр** и настройки из [tests/README.md](https://github.com/FARA-CRM/faracrm/blob/master/tests/README.md). Фикстуры пересоздают базу `TEST_DB_NAME`. Параметры `DOTORM_DATABASES_POSTGRES__FARA__*` тоже направьте на тестовый экземпляр, а `LOGGER__LOG_LEVEL` задайте явно, если запускаете без локальной конфигурации.

Команда `python -m pytest tests/integration/test_mcp.py -q` проверяет миграцию, ACL, токены и поиск. Чтобы включить проверку с Python SDK в этот прогон, установите `mcp==2.3.0` в тестовое окружение и задайте `FARA_MCP_TEST_SDK=1`.

## Отладка разработчиком

Сначала проверьте, что backend поднялся и endpoint доступен. Для включённого MCP запрос без токена должен вернуть `401`, даже с пустым телом.

```powershell
docker compose -p fara-mcp-local -f docker-compose.dev.yml ps
docker compose -p fara-mcp-local -f docker-compose.dev.yml logs --tail 100 backend
curl.exe -i -X POST http://127.0.0.1:7777/api/mcp -H "Content-Type: application/json" -d "{}"
```

| Симптом | Что проверить |
| --- | --- |
| `404` | `FARA_MCP_ENABLED=1`, наличие приложения MCP и путь: `/api/mcp` через прокси или `/mcp` напрямую. |
| `401` | Токен MCP, срок действия, отзыв и активность владельца. Токен входа в CRM нужен только административному API. |
| `400` и `-32020` | Для Modern заголовки `Mcp-Method`, `Mcp-Name` и версия должны совпадать с телом запроса. |
| `-32602` при вызове | Имя инструмента, разрешён ли он токену и корректна ли форма запроса. Сначала свериться с `tools/list`. |
| `isError: true`, `Access denied` | Роли, ACL и права полей владельца токена. |

### Inspector в Docker

После включения MCP и применения миграции запустите профиль из корня проекта:

```powershell
docker compose -f docker-compose.dev.yml --profile mcp-debug up -d mcp-inspector
```

Откройте `http://127.0.0.1:6274`. В каталоге уже есть **FARA CRM** с режимом **Modern** и URL `http://backend:8000/mcp` внутри сети Compose. В **Server Settings → Authorization** введите Bearer-токен MCP, подключитесь и вызовите `fara_partners_search` с аргументом `{"query":"MCP synthetic"}`. Профиль использует штатный сервис `backend` и не требует отдельной базы или изменения порта CRM.

```powershell
docker compose -f docker-compose.dev.yml --profile mcp-debug logs --tail 30 mcp-inspector
docker compose -f docker-compose.dev.yml --profile mcp-debug stop mcp-inspector
```

Если FARA запущена с `-p <проект>`, передавайте то же имя проекта в команды Inspector. Если порт 6274 занят Inspector, запущенным вручную, остановите тот контейнер перед запуском профиля. Каталог пересоздаётся при старте контейнера. Токен вводится в интерфейсе, в репозитории и переменных Compose его нет.
