# ЛР7: устойчивость, Redis-кеш и сквозные логи

Рабочая папка — `D:\bsuir\iisik\project`. Реальные gRPC и Kafka из ЛР6, JWT и
активные сеансы Redis из ЛР5 сохранены. Заглушки в рабочий runtime не возвращаются.

## Запуск

```powershell
Set-Location D:\bsuir\iisik\project
$env:TEMP = "$PWD\.tmp"
$env:TMP = $env:TEMP
$env:UV_CACHE_DIR = "$PWD\.uv-cache"
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.runtime"
uv sync --frozen --extra dev
.\.venv\Scripts\python.exe -m scripts.init_env
docker compose up -d --wait
.\.venv\Scripts\python.exe -m scripts.run_stack --migrate
```

Миграция 0004 добавляет correlation_id в outbox пяти издателей и сохраняет прежние
строки. У старых сообщений без correlation_id для диагностики используется event_id.
Бизнес-данные не сбрасываются. `--seed` нужен только для явно выбранного сброса.

Откройте http://localhost:8000/graphql. Выполните login с контактом seed
investor@demo.local, broker@demo.local или admin@demo.local и паролем demo-password.
Передавайте выданный JWT как `Authorization: Bearer <JWT>`.

## 1. Timeout и retry

| Настройка | По умолчанию | Назначение |
| --- | --- | --- |
| GRPC_TIMEOUT_SECONDS | 10 | Общий бюджет вызова, включая все попытки и ожидания |
| GRPC_ATTEMPT_TIMEOUT_SECONDS | 3 | Предел одной попытки, дополнительно ограниченный остатком бюджета |
| GRPC_RETRY_ATTEMPTS | 3 | Максимальное число попыток для безопасного метода |
| RETRY_INITIAL_SECONDS | 0.05 | Начальная задержка retry gRPC |
| RETRY_MAX_SECONDS | 0.5 | Максимальная задержка gRPC |
| KAFKA_RETRY_INITIAL_SECONDS | 0.25 | Начальная задержка обработки неуспешного сообщения |
| KAFKA_RETRY_MAX_SECONDS | 5 | Максимальная задержка Kafka consumer / outbox publisher |
| CATALOG_CACHE_TTL_SECONDS | 30 | Срок хранения страницы каталога в Redis |

Retry имеет exponential backoff и jitter, не расходует бесконечное время на один
RPC и не создаёт цикл мгновенных повторов. Дочерний gRPC-вызов наследует оставшееся
время входящего запроса. Сервис проверяет отмену до начала бизнес-операции.

Повторяемые методы: чтения, validate_session, keyed trade / funds, идемпотентные
проекции X, receive / mark_read N. Повторяется исходный protobuf-запрос с тем же
ключом, а не новая команда. UNAVAILABLE и DEADLINE_EXCEEDED допускают retry;
неверные данные, отсутствие объекта, чужой владелец и конфликт ключа — нет.

Не повторяются автоматически register, login, createPortfolio, addAsset,
updateAssetPrice, manageAssetCategory, setUserStatus и generateInvestmentReport.
Если их ответ потерялся после commit, сначала проверьте состояние через Query.
Не каждая транспортная ошибка означает, что SQL-транзакция откатилась.

Автотесты моделируют потерю ответа **после успешного commit** покупки и вывода.
Клиент выполняет retry, но в БД остаётся одна сделка / одно списание. Другой тест
показывает, что потерянный ответ createPortfolio не создаёт второй портфель.

## 2. Kafka и корректное завершение операций

Исходный сервис сохраняет данные и событие одной транзакцией. published_at появляется
после ACK Kafka. Временная ошибка отправки оставляет outbox для следующей попытки,
сломанный producer закрывается и создаётся заново. Успешный commit исходной команды
не объявляется откатившимся из-за ошибки последующей публикации.

Consumer обрабатывает событие и лишь затем коммитит offset. При временной ошибке
он делает seek на исходный offset, ставит partition на паузу до следующей попытки
и продолжает другие partition. Kafka heartbeat сохраняется. Успех очищает счётчик
повторов. Некорректный envelope/payload, INVALID_INPUT или NOT_FOUND обработчика
отправляются в DLQ; commit выполняется после подтверждения DLQ.

Если обработка состоялась, но commit offset не удался, сообщение придёт повторно.
Повтор не дублирует факты X и уведомления N; UNIQUE версии снимка X сохраняется.
Надёжность между SQL и Kafka — at-least-once, не распределённый exactly-once.

Для демонстрации отказа брокера используйте команды из `docs/LAB6.md`: остановите
Kafka, выполните login или новую денежную команду, проверьте pending outbox,
верните Kafka и дождитесь публикации и обработки. При недоступном gRPC-сервисе
GraphQL вернёт SERVICE_UNAVAILABLE, а consumer сохранит сообщение для повторения.

## 3. Redis-кеш каталога

Кешируется результат Catalog.list_assets: общедоступный всем авторизованным ролям
список инструментов с категориями, totalCount и страницей. В ключ входят фильтры,
сортировка, limit и offset. Значения сериализуются в JSON с Decimal-строками.
Пространство ключей: `<REDIS_SESSION_PREFIX>cache:catalog:v1:<generation>:<hash>`.
Счётчик generation не имеет TTL, значения страниц истекают через 30 секунд.

Выполните одинаковый Query дважды:

```graphql
query CachedAssets {
  assets(filter: {status: ACTIVE}, sort: {field: NAME, direction: ASC},
         pagination: {limit: 10, offset: 0}) {
    nodes { id ticker name currentPrice currency category { id name } }
    totalCount
  }
}
```

В логе Catalog появятся cache.miss, затем cache.hit. Второй вызов возвращается
без запроса списка в SQL. Другая страница или фильтр имеет другой ключ.

```powershell
docker compose exec -T redis redis-cli --scan --pattern 'portfolio:session:cache:catalog:v1:*'
docker compose exec -T redis redis-cli TTL '<КЛЮЧ_СТРАНИЦЫ>'
```

Измените цену через updateAssetPrice с JWT брокера, затем повторите CachedAssets.
Появятся cache.invalidated, cache.miss и новая цена. Создание актива и изменение
категории также инвалидируют все варианты списка. Старые ключи разных поколений
исчезают по TTL. Lua-проверка поколения запрещает запоздалому старому чтению снова
заполнить актуальный кеш после изменения данных.

get_asset/get_assets, цены исполнения, позиции, свободные деньги, JWT и проверки
владения не кешируются. Поэтому покупка использует текущую цену C, даже если
отображаемый список временно устарел после отказа инвалидирования.

Кеш необязателен для чтения: его сетевой сбой или невалидная запись ведут к БД.
Для кеша используются короткие сетевые timeout без внутренних бесконечных retry.
Если инвалидирование не удалось после commit, ошибка логируется, команда остаётся
сохранённой, список может отставать до TTL. Это не меняет проверки JWT/сеанса:
при отказе Redis аутентификации доступ закрывается, как требовалось в ЛР5.

## 4. Логи и сквозной сценарий

Можно передать собственный UUID в заголовке X-Correlation-ID, например:

```json
{
  "Authorization":"Bearer <JWT>",
  "X-Correlation-ID":"11111111222233334444555555555555"
}
```

Если заголовок отсутствует или некорректен, сервер создаст новый UUID. Ответ HTTP
содержит X-Correlation-ID; доменная ошибка GraphQL дополнительно содержит
errors[].extensions.correlationId.

Создайте портфель, пополните его, купите актив, затем создайте отчёт после сходимости
аналитики. Для каждого запроса ищите его ID в логах:

```powershell
rg '11111111222233334444555555555555' .tmp/stack
```

Цепочка для одной команды:

```text
http.start → graphql.start → rpc.start → rpc.server.start
→ SQL data + outbox(correlation_id) → rpc.server.success → graphql.end → http.end
→ kafka.published → outbox.acknowledged
→ kafka.consume.start → дочерние RPC в P/X/N → kafka.consume.success
→ kafka.offset.committed
```

Файлы `.tmp/stack/grpc-*.log`, `kafka-*.log`, `graphql.log` содержат JSON-строки
с timestamp, level, component, trace_id. Межсервисные записи добавляют service,
method, attempt, duration_ms, code; Kafka — event_id/type, source, subscriber,
partition/offset и delay_ms. Ошибки содержат тип и расположение в стеке без
значений аргументов. JWT, пароль, служебный ключ RPC и тела GraphQL не пишутся.
Startup-строки стороннего Uvicorn могут иметь обычный текстовый формат.

correlation_id сохраняется в outbox, поэтому связь не теряется при перезапуске
издателя и отложенной обработке. Переоценка P по Kafka-событию создаёт E7/E11 с
тем же ID; это позволяет найти весь бизнес-сценарий, а не только исходный HTTP.

## 5. Проверки

```powershell
$env:TEST_REDIS_URL = "redis://127.0.0.1:56379/0"
$env:TEST_KAFKA_BOOTSTRAP_SERVERS = "127.0.0.1:59092"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app scripts tests migrations
.\.venv\Scripts\python.exe -m ruff format --check app scripts tests migrations
```

Проверяются прежние бизнес-сценарии, реальный timeout и последующее восстановление,
общий бюджет вложенных RPC, отсутствие повторов неидемпотентной команды, потеря
ответа после commit сделки и вывода без двойной записи, Redis cache hit / TTL /
инвалидирование / ошибка / повреждение / защита от гонки, одна trace-цепочка HTTP →
gRPC → outbox → настоящий Kafka consumer и отсутствие секретов в логах.

Основные файлы ЛР7: app/common/observability.py, app/transport/clients.py,
app/infrastructure/read_cache.py, app/contracts/read_cache.py, app/events/kafka.py,
migrations/versions/0004_lr7_correlation.py. Предыдущие инструкции ЛР4–ЛР6 дополняются
описанными здесь правилами retry, кеша и логирования.
