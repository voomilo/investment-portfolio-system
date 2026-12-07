# ЛР7 — Система управления инвестиционным портфелем, вариант 11

Рабочая папка: **D:\bsuir\iisik\project**. Исходники, окружение, временные файлы и
данные PostgreSQL, Redis и Kafka находятся в этой папке на диске D.

Реализованы семь самостоятельных gRPC-сервисов, GraphQL gateway, Kafka producer /
consumer, transactional outbox и обновление аналитики и уведомлений по событиям.
JWT, активные сеансы Redis, роли и бизнес-операции ЛР4–ЛР6 сохранены.
ЛР7 добавляет общий timeout и безопасный retry, кеш списков каталога в Redis и
сквозные структурированные логи HTTP → gRPC → outbox → Kafka → подписчик.

[Проверка соответствия и результаты тестирования от 7 декабря 2026 года](docs/VERIFICATION.md).

## Запуск существующего проекта

Все команды — PowerShell из папки проекта:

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

Одна команда поднимает **7 gRPC-процессов, 3 Kafka consumer-процесса и GraphQL API**.
Она проверяет запуск сервисов, ведёт логи в `.tmp/stack` и останавливает дочерние
процессы при Ctrl+C. PostgreSQL, Redis и Kafka продолжат работать в Docker.

**[Открыть веб-кабинет «Капитал»](http://localhost:8000/)** — вход, портфели, сделки, деньги, отчёты и уведомления через формы.
[Инструкция по веб-интерфейсу](docs/WEB_UI.md).
Технические адреса: [GraphiQL](http://localhost:8000/graphql), [health](http://localhost:8000/health).
`health` проверяет HTTP liveness; готовность RPC при старте проверяет run_stack.
Запуск только Uvicorn теперь не поднимает внутренние сервисы.

Существующие базы не сбрасываются. Для **явного первого наполнения или сброса**:

```powershell
python -m scripts.run_stack --migrate --seed
```

`--seed` очищает семь бизнес-баз и создаёт демонстрационные данные. При обычном
продолжении работы этот флаг не нужен. Во время seed издатели и consumers делают
паузу по Redis maintenance-ключу; не выполняйте бизнес-команды параллельно со сбросом.
Seed не удаляет историю Kafka. Имя проекта Docker `investment-portfolio-lab3`
сохранено для совместимости с имеющимися контейнерами.

## Веб-интерфейс

На главной странице `/` доступен адаптивный кабинет с тремя ролями. Данные учебных
аккаунтов заполняются кнопками на экране входа. Инвестор управляет портфелями,
покупками/продажами и денежными операциями; брокер — каталогом и ценами; администратор —
пользователями и категориями. Отчёты и уведомления доступны через отдельные разделы.
Интерфейс использует существующий GraphQL и JWT; отдельный frontend-сервер не нужен.

## Архитектура

| Сервис | Своя БД | gRPC | Ответственность |
| --- | --- | --- | --- |
| A Accounts | db_a | 127.0.0.1:50051 | Пользователи, роли, профили, JWT, Redis-сеансы |
| C Catalog | db_c | 127.0.0.1:50052 | Категории, активы, цены и версии |
| P Portfolio | db_p | 127.0.0.1:50053 | Портфели, позиции, сделки, оценка, владение |
| F Funds | db_f | 127.0.0.1:50054 | Пополнения, выводы, денежная сводка |
| R Reports | db_r | 127.0.0.1:50055 | Неизменяемые READY-отчёты |
| N Notifications | db_n | 127.0.0.1:50056 | Личные уведомления и прочтение |
| X Analytics | db_x | 127.0.0.1:50057 | Производные факты, цены, позиции и аналитика |

```text
HTTP GraphQL → Client Protocol → Grpc*Client → protobuf → gRPC Server → Service → своя БД
                                                  Service ↔ gRPC ↔ другой Service
Source transaction → Outbox → Kafka producer → Kafka → consumer group → gRPC → P / X / N
```

Gateway использует ClientRuntime и не создаёт SQL Session / engines. Каждый сервер
открывает только свою БД; соседи доступны через ClientPool и реальные TCP-вызовы.
P получает цены из C и денежную сводку из F; F проверяет владение через P. Проверка
доступа P не запрашивает F, поэтому рекурсии нет. R синхронно обращается к P/F/X.

`app/mocks` удалён; переключателя на локальные вызовы нет. Admin Runtime с семью
engines применяется только миграциями, seed и тестовым управлением. Его тестовый
кластер также использует настоящие gRPC-серверы с отдельными Session.

Внутренние RPC защищены общим служебным ключом, производным от JWT_SECRET. Запрос
без ключа отклоняется. Сервисы передают проверенный AuthContext; наружный клиент
не может передать произвольную роль через GraphQL. Пример рассчитан на loopback /
доверенную локальную сеть; gRPC и Kafka в этом учебном запуске не используют TLS.

## Protobuf-контракты и обработка RPC-ошибок

Полная схема: `app/transport/generated/services.proto`. Все операции семи Protocol
имеют собственные типизированные request/response; UUID, Decimal и даты передаются
строками без потери точности. Вложенные DTO имеют отдельные protobuf messages;
свободный JSON отчёта / payload события — google.protobuf.Struct. Нулевые значения,
пустые списки и nullable-поля сохраняются. Сгенерированные bindings включены в проект.

```powershell
python -m scripts.generate_proto
```

Команда воспроизводит схему из полных Python Protocol / Pydantic-контрактов и запускает
protoc. Тест сверяет файл и наличие всех RPC. При изменении несовместимых полей нужна
новая версия контракта, а не повторное использование старых номеров полей.

Клиенты используют deadline GRPC_TIMEOUT_SECONDS (по умолчанию 10 с), сервер
возвращает доменные коды через gRPC status. Таймаут / недоступный сервис →
SERVICE_UNAVAILABLE без перехода на заглушку. Клиент повторяет только чтения и явно разрешённые идемпотентные команды
при временной ошибке; неидемпотентные команды автоматически не повторяются. Если ответ потерялся после commit, повторите сделку с тем же
operationId или денежную операцию с тем же idempotencyKey.

## Kafka

Kafka 3.9.1 работает в KRaft без ZooKeeper. Адрес для Python-процессов —
`127.0.0.1:59092`, топик — `portfolio.events.v1`, 3 partition. Состояние хранится
в `.kafka-data`; PostgreSQL — в `.postgres-data`, Redis — в `.redis-data`.

| События | Издатель | Подписчики |
| --- | --- | --- |
| E1 UserAuthenticated | A | X |
| E2 AssetCreated | C | X |
| E3 AssetPriceChanged | C | P (переоценка), X (цена) |
| E4 PortfolioCreated | P | X |
| E5 TradeRegistered, E6 PositionChanged | P | X |
| E7 PortfolioValueChanged, E11 PortfolioReturnChanged | P | X, N |
| E8 FundsDeposited, E9 FundsWithdrawn | F | P (переоценка), X |
| E10 InvestmentReportGenerated | R | N |

Старое seeded-имя E10 `ReportGenerated` поддерживается для сохранённых данных.
Consumer groups независимы: portfolio-v1-portfolio, portfolio-v1-analytics,
portfolio-v1-notifications. Каждый получает поток и обрабатывает свои виды событий.
Ключ partition — portfolio_id, если он есть, иначе aggregate_id. Envelope v1 содержит
source, event_id, aggregate_id/version, event_type, created_at и типизированный payload.

- Изменение данных и outbox сохраняются одной локальной SQL-транзакцией.
- Издатель выбирает pending-события с FOR UPDATE SKIP LOCKED, отправляет с acks=all
  и ставит published_at только после подтверждения. При отказе брокера отметка
  откатывается и отправка повторяется. Возможна повторная доставка после сбоя.
- Offset consumer фиксируется только после успешной обработки. При недоступности
  сервиса запись остаётся для повтора; после перезапуска группа продолжает с commit.
- Невалидные envelope/payload направляются в `portfolio.events.v1.dead`; offset
  фиксируется после подтверждения DLQ, чтобы плохие данные не блокировали поток.
- X дедуплицирует факты по идентификаторам, сохраняет версии и имеет UNIQUE снимка
  по portfolio_id + source_version. N имеет UNIQUE(source_event_id). Повторный
  пересчёт P не создаёт повторную сделку / денежную операцию.

**Согласованность X/N асинхронная.** Mutation возвращает результат исходного сервиса;
аналитика и уведомления могут появиться через несколько секунд. generateInvestmentReport
проверяет все финансовые показатели X против P/F и возвращает FAILED_PRECONDITION,
если проекция ещё не догнала источник. Повторите Query / создание отчёта после
обработки событий. Отчёт уже после создания не меняется при новых котировках.

Kafka consumer / publisher повторно подключаются при временных отказах. Exactly-once
между SQL и Kafka не заявляется; используются at-least-once и идемпотентные обработчики.
Для учебного broker используется replication factor 1.

## JWT, роли и бизнес-правила

Сначала выполните login, затем передайте sessionToken (теперь это JWT):

```graphql
mutation {
  login(input: {contact: "investor@demo.local", password: "demo-password"}) {
    sessionToken user { id role investorId brokerId }
  }
}
```

```json
{"Authorization":"Bearer <JWT_ИЗ_LOGIN>"}
```

Контакты seed: investor@demo.local, broker@demo.local, admin@demo.local,
other-investor@demo.local; пароль demo-password. Фиксированные `investor-token` и
`admin-token` не принимаются. JWT HS256 требует sub/jti/role/iat/nbf/exp/iss/aud,
валидную подпись и активный Redis-сеанс. TTL по умолчанию 3600 с без продления при
чтении. Отсутствие сеанса требует нового login; отказ Redis закрывает доступ.
Блокировка отзывает все сеансы. JWT_SECRET генерируется init_env в игнорируемом .env.

Политика 12 Query (11 исходных и assetCategories для кабинета) и 12 Mutation — `app/gateway/authorization.py`. Публичны
register/login. INVESTOR управляет своими портфелями и деньгами, BROKER/ADMIN —
каталогом и ценами, ADMIN — пользователями и категориями. P дополнительно сверяет
user_id и investor_id; уведомления доступны только получателю, включая ADMIN.

Покупка, продажа и денежные операции P/F используют общий Redis-lock портфеля между
процессами. Это предотвращает двойное расходование при параллельных командах через
разные серверы. Lease 120 с, ожидание 5 с; механизм рассчитан на ограниченные по
времени операции учебного стенда. При аварийной потере ответа используйте прежний ключ.

Цена исполнения берётся из C. Положительные суммы F имеют до 2 дробных знаков,
количества / цены — до 8; используется Decimal, суммы сделок округляются до центов
ROUND_HALF_UP. Покупка требует свободных денег, продажа — достаточного количества,
вывод — свободного остатка. У позиции UNIQUE(portfolio_id, asset_id). Разные валюты
портфеля и актива / денежной операции отклоняются; конвертации нет.

Для стоимости V, покупок B, продаж S, пополнений D и выводов W:
I = D − W, K = I − B + S, NAV = V + K, G = V + S − B, r = G / I при I > 0, иначе null.
Период фильтрует оборот и денежные потоки, текущая оценка учитывает всю историю.
Основной seeded-портфель 04cf580f-b178-5808-97fe-5f9ab32a3e17: V=1700, I=1500,
K=0, G=200, r=0.13333333. Актив: 0c7ab1c9-5c9b-58e0-8346-84ebe032b469.

## Устойчивость, кеш и логи ЛР7

- GRPC_TIMEOUT_SECONDS=10 — общий бюджет логического вызова; попытка ограничена
  GRPC_ATTEMPT_TIMEOUT_SECONDS=3. Вложенные вызовы наследуют остаток deadline.
  Retry — до 3 попыток с exponential backoff и jitter; ожидание входит в общий бюджет.
- Повторяются только UNAVAILABLE / DEADLINE_EXCEEDED у чтений и явно разрешённых
  идемпотентных методов. Для сделки повторяется прежний operationId, для F — прежний
  idempotencyKey. Потеря ответа после commit не создаёт второго списания.
- register/login/createPortfolio/generateInvestmentReport и изменения каталога
  автоматически не повторяются: при потере ответа проверьте фактическое состояние.
  Доменные ошибки INVALID_INPUT / FORBIDDEN / NOT_FOUND / CONFLICT не повторяются.
- Kafka consumer откладывает проблемный partition с увеличивающейся задержкой и
  продолжает другие partition. Offset не коммитится при временном сбое. Невалидные
  payload и постоянные ошибки данных попадают в DLQ. Ошибка commit допускает replay;
  идемпотентность X/N/P сохранена. Издатель пересоздаёт сломанное соединение Kafka.
- В Redis кешируются **только страницы списка каталога**: фильтр, сортировка и
  pagination входят в ключ. TTL по умолчанию 30 с. Создание актива, изменение цены
  и категории инвалидируют все варианты списка через счётчик поколения.
  Lua CAS не позволяет завершившемуся старому чтению заполнить новое поколение.
- При отказе / повреждении кеша список читается из БД. При отказе инвалидирования
  уже сохранённая команда остаётся успешной, а старый список живёт не дольше TTL.
  get_asset/get_assets, цены исполнения сделок, остатки денег и авторизация **не кешируются**.
  Отказ Redis-сеансов продолжает закрывать доступ, как в ЛР5.
- HTTP возвращает X-Correlation-ID. Этот UUID передаётся в gRPC metadata и хранится
  в outbox, поэтому Kafka-обработчик и порождённые им события продолжают ту же цепочку.
  Логи в .tmp/stack имеют JSON-строки с trace_id, service/method, attempt, duration_ms,
  event_id, partition/offset и code. Пароли, JWT, RPC-ключ и тела запросов не логируются.

Полные сценарии проверки и настройки — [docs/LAB7.md](docs/LAB7.md).

## Проверка и демонстрация

Порядок защиты ЛР7: [docs/LAB7.md](docs/LAB7.md).
Команды наблюдения за инфраструктурой ЛР6: [docs/LAB6.md](docs/LAB6.md).
GraphQL-примеры: [docs/lr4-examples.graphql](docs/lr4-examples.graphql).
Описание операций: [docs/LAB4.md](docs/LAB4.md), JWT: [docs/LAB5.md](docs/LAB5.md).

```powershell
$env:TEST_REDIS_URL = "redis://127.0.0.1:56379/0"
$env:TEST_KAFKA_BOOTSTRAP_SERVERS = "127.0.0.1:59092"
python -m pytest -q
python -m ruff check app scripts tests migrations
python -m ruff format --check app scripts tests migrations
python -m compileall -q app scripts migrations
```

Основные тесты используют семь отдельных SQLite-баз, настоящие TCP gRPC и явно
внедрённый тестовый драйвер планирования событий / сеансов. Продуктовый runtime
не имеет такого режима. Интеграционные проверки с указанными переменными используют
настоящие Kafka/Redis: lifecycle, TTL, повторную доставку, outbox, offset, DLQ и два
разных gRPC-сервера денег. Рабочие данные не сбрасываются; используются отдельные
базы, Redis-префиксы, топики и группы. Без переменных инфраструктурные тесты пропускаются.

Миграции: 0001 (исходная), 0002 (согласование ЛР1/2), 0003 (UNIQUE версии снимка X),
0004 (correlation_id в outbox A/C/P/F/R).
Старые ревизии не переписываются, данные сохраняются. Дубликаты одной версии,
если они вручную внесены в старую X, нужно устранить до добавления ограничения.

Основные файлы: app/transport/{clients,server,codec,registry}.py,
app/transport/generated/services.proto и *_pb2*.py, app/events/{contracts,routing,outbox,kafka}.py,
app/services/*/{models,repository,service,schemas}.py, scripts/{run_stack,run_service,run_consumer}.py.
