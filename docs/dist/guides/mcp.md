# Подключение MCP к FARA CRM

1. Примените `migrations/2026-12-06_mcp_tokens.sql` к базе FARA по процедуре вашей установки **до** включения модуля. Это служебная таблица MCP, её схема управляется SQL, а доступ к токенам проходит через отдельные административные маршруты. Скрипт можно применить повторно. При обновлении ранней версии он добавляет счётчики вызовов и сохраняет выпущенные токены.
2. Задайте `FARA_MCP_ENABLED=1` в окружении backend и пересоздайте контейнер с новой версией. По умолчанию маршруты отвечают 404.
3. Войдите в CRM под администратором. Маршруты управления требуют обычную сессию FARA: Bearer-токен администратора и её HttpOnly cookie.
4. Вызовите `GET /api/mcp-admin/tools`, чтобы узнать доступные имена инструментов. Выпустите токен через `POST /api/mcp-admin/tokens` с телом, например:

   ```json
   {"label":"Desktop MCP","user_id":42,"tools":["fara_partners_search"],"ttl_days":30}
   ```

5. Сохраните поле `token` из ответа. В MCP-клиенте выберите Streamable HTTP, укажите `https://<ваш-домен>/api/mcp` и передайте `Authorization: Bearer <token>`. Префикс `/api` добавляет прокси FARA. При прямом запросе к backend путь начинается с `/mcp`.

Клиент должен уметь передавать Bearer-токен в заголовке Authorization. Редакция MCP `2026-07-28` использует `server/discover` и передаёт версию в каждом запросе. Клиенты `2025-11-25` и `2025-06-18` подключаются через `initialize`. Все версии используют один URL и один каталог инструментов. Сервер отвечает JSON. OAuth discovery и браузерные запросы с заголовком Origin в этой версии отсутствуют.

Администратор получает метаданные токенов через `GET /api/mcp-admin/tokens` (до 100 записей, следующая страница через `after_id`) и отзывает токен через `DELETE /api/mcp-admin/tokens/{id}`. Для смены ключа выпустите новый, переключите клиента и отзовите старый. Токен привязан к активному пользователю без прав суперпользователя. Список инструментов дополняет текущие права этого пользователя в CRM. В логах фиксируются идентификаторы токена и пользователя, имя инструмента и результат вызова. Лимит составляет 60 запусков инструмента на токен за календарную минуту.

## Инструменты в бизнес-модулях

Добавьте в приложение метод `mcp_tools()`, возвращающий набор `Tool` из `backend.base.crm.mcp.registry`. Задайте имя с префиксом `fara_<код приложения>_`, модель аргументов Pydantic и асинхронный обработчик. Сервер подключает инструменты установленных приложений. Обработчики этой версии предназначены для чтения и используют обычные операции DotORM в контексте владельца токена. Пример находится в `backend/base/crm/partners/mcp_tools.py`.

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

### Проверка обеих версий одним клиентом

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
    for mode, version in (("auto", "2026-07-28"), ("legacy", "2025-11-25")):
        async with AsyncClient(
            headers={"Authorization": f"Bearer {token}"}
        ) as http:
            transport = streamable_http_client(url, http_client=http)
            async with Client(transport, mode=mode) as client:
                assert client.protocol_version == version, client.protocol_version
                tools = await client.list_tools()
                assert "fara_partners_search" in {tool.name for tool in tools.tools}
                result = await client.call_tool(
                    "fara_partners_search", {"query": "MCP synthetic"}
                )
                assert not result.is_error, result.content
                assert result.structured_content["partners"]
                print(version, result.structured_content)


asyncio.run(main())
```

Ожидаются две строки с разными версиями и одной и той же тестовой записью. После проверки отзовите тестовый токен. Для ручной диагностики можно использовать [MCP Inspector](https://github.com/modelcontextprotocol/inspector): выберите Streamable HTTP, укажите тот же URL и Bearer-токен, затем отдельно подключитесь в режимах Modern и Legacy. В каждом режиме проверьте согласованную версию, каталог и вызов `fara_partners_search`.

## Автоматические проверки

Из корня репозитория запустите `python -m pytest tests/unit/test_mcp.py -q`. Для PostgreSQL используйте **отдельный локальный экземпляр** и настройки из [tests/README.md](https://github.com/FARA-CRM/faracrm/blob/master/tests/README.md). Фикстуры пересоздают базу `TEST_DB_NAME`. Параметры `DOTORM_DATABASES_POSTGRES__FARA__*` тоже направьте на тестовый экземпляр, а `LOGGER__LOG_LEVEL` задайте явно, если запускаете без локальной конфигурации.

Команда `python -m pytest tests/integration/test_mcp.py -q` проверяет миграцию, ACL, токены и поиск. Чтобы включить оба клиентских сценария в этот прогон, установите `mcp==2.3.0` в тестовое окружение и задайте `FARA_MCP_TEST_SDK=1`.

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

```powershell
docker run -d --name fara-mcp-inspector -p 127.0.0.1:6274:6274 ghcr.io/modelcontextprotocol/inspector:2.17.0
docker logs --tail 30 fara-mcp-inspector
```

Откройте `http://127.0.0.1:6274`. Добавьте сервер в режиме **Streamable HTTP**. Для CRM, работающей на хосте Docker Desktop, URL из контейнера будет `http://host.docker.internal:7777/api/mcp`. Если Inspector подключён к той же Docker-сети, можно указать внутренний адрес `http://backend:8000/mcp` при условии, что сервис называется `backend`. Для удалённой CRM укажите её точный HTTPS URL. Введите тестовый токен в настройках авторизации Inspector и проверьте **List Tools → fara_partners_search** с аргументом `{"query":"MCP synthetic"}`. Повторите с **Protocol Era: Modern** и **Legacy**, переподключаясь между запусками.

Для проверки с хоста без Docker можно запустить `npx -y @modelcontextprotocol/inspector@2.17.0 --web`. В этом случае адрес локальной CRM начинается с `http://127.0.0.1:7777`. Держите Inspector доступным только на loopback. После работы контейнер можно остановить командой `docker stop fara-mcp-inspector` и запустить снова через `docker start fara-mcp-inspector`.
