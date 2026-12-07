# ЛР5: JWT, Redis и разграничение доступа

Проект: `D:\bsuir\iisik\project`. Бизнес-операции ЛР4 сохранены, gRPC пока заменён
реальными gRPC-клиентами в ЛР6. Аутентификация реализована в сервисе A; Redis используется реально.

## Подготовка и запуск

```powershell
Set-Location D:\bsuir\iisik\project
$env:TEMP = "$PWD\.tmp"
$env:TMP = $env:TEMP
$env:UV_CACHE_DIR = "$PWD\.uv-cache"
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.runtime"
uv sync --frozen --extra dev
.\.venv\Scripts\python.exe -m scripts.init_env
docker compose up -d --wait
.\.venv\Scripts\python.exe -m scripts.migrate
.\.venv\Scripts\python.exe -m scripts.run_stack --migrate
```

`.env` уже содержит сгенерированный секрет. init_env сохраняет существующие настройки.
Для ЛР6 запускайте весь стек через run_stack; см. docs/LAB6.md.
Новый seed для перехода с ЛР4 не требуется. Только для первоначального наполнения
можно выполнить `python -m scripts.seed`: эта команда очищает семь бизнес-баз.

Откройте http://localhost:8000/graphql. Публичные операции: register и login.
`/health` и метаданные схемы публичны; данные всех Query защищены.

## 1. Регистрация и вход

Регистрация без заголовков:

```graphql
mutation Register {
  register(input: {
    name: "Студент ЛР5", contact: "lab5@example.test",
    password: "lab5-password", role: INVESTOR
  }) {
    sessionToken
    user { id role investorId brokerId }
  }
}
```

Контакт должен быть уникальным. Разрешена самостоятельная регистрация INVESTOR или
BROKER; ADMIN создаётся seed. Пароль — 8…128 символов, хранится как PBKDF2 с солью.

Вход, в том числе для существующего пользователя ЛР4:

```graphql
mutation Login {
  login(input: {contact: "investor@demo.local", password: "demo-password"}) {
    sessionToken
    user { id name role status investorId brokerId }
  }
}
```

Контакты seed: investor@demo.local, broker@demo.local, admin@demo.local,
other-investor@demo.local. Пароль всех четырёх: demo-password.

Ответ sessionToken содержит подписанный JWT. Установите Headers в GraphiQL:

```json
{"Authorization":"Bearer <СЮДА_ПОЛНЫЙ_sessionToken>"}
```

Проверка:

```graphql
query Protected {
  me { id name role status investorId brokerId }
  myPortfolios { id name currentValue currentReturn }
}
```

Без заголовка, с `investor-token`, с испорченной подписью или истёкшим JWT результат
содержит `errors[].extensions.code = UNAUTHENTICATED`. Изменение role в payload
без подписи не даёт прав администратора. Секрет JWT не выводится в логи.

## 2. Активный сеанс Redis

В подписанном payload есть jti. Он используется в ключе `portfolio:session:<jti>`.
JWT можно локально декодировать для просмотра jti; доверять данным без проверки
подписи нельзя. Пароль, открытый JWT и контакт в Redis не хранятся.

Команды из папки проекта:

```powershell
docker compose exec -T redis redis-cli --scan --pattern 'portfolio:session:*'
docker compose exec -T redis redis-cli TTL 'portfolio:session:<jti>'
```

TTL положительный и не превышает SESSION_TTL_SECONDS (по умолчанию 3600).
Чтение защищённых Query не продлевает его. Для демонстрации можно сократить срок
только выбранного сеанса:

```powershell
docker compose exec -T redis redis-cli EXPIRE 'portfolio:session:<jti>' 2
```

Через 2 секунды тот же Protected вернёт UNAUTHENTICATED, даже если JWT ещё не истёк.
Повторите Login, замените заголовок новым JWT — доступ восстановится. Старый JWT
не оживает. Удаление ключа DEL имеет тот же эффект. Перезапуск API сохраняет
активные сеансы, поскольку они находятся в Redis, а не памяти Python.

Для проверки именно exp JWT задайте в `.env` SESSION_TTL_SECONDS=5, перезапустите
API и выполните новый Login. Через 5 секунд JWT истечёт. После демонстрации верните
3600 и перезапустите API. Уже выданные токены сохраняют исходный exp.

Если Redis недоступен, защищённая операция вернёт SERVICE_UNAVAILABLE и не выполнит
бизнес-команду. Регистрация / вход тоже требуют успешной записи сеанса Redis.

## 3. Роли и владение

| Операции | INVESTOR | BROKER | ADMIN |
| --- | --- | --- | --- |
| me, assets, asset, личные notifications / markNotificationRead | Да | Да | Да |
| myPortfolios, portfolio, fundsOperations, portfolioAnalytics, investmentReports | Свои | Нет | Все |
| trades | Свои портфели | Свои сделки broker_id в указанном портфеле | Все |
| createPortfolio, buyAsset, sellAsset, registerFundsOperation | Свои | Нет | Нет |
| addAsset, updateAssetPrice | Нет | Да | Да |
| generateInvestmentReport | Свои | Нет | Все |
| users, setUserStatus, manageAssetCategory | Нет | Нет | Да |

Брокер не получает чужие сделки; новый брокер без сделок увидит пустой список.
Даже ADMIN читает только свои уведомления. Владелец портфеля определяется через
профиль инвестора из A и данные P, а не через ID, переданный клиентом.

1. Выполните users с JWT инвестора → FORBIDDEN.
2. Выполните users с JWT администратора → список пользователей.
3. С JWT other-investor запросите основной portfolioId из README → FORBIDDEN.
4. Создайте портфель с JWT инвестора → investor_id и owner_user_id берутся из
   проверенного контекста, входных полей для подмены владельца нет.

## 4. Блокировка и отзыв сеансов

Войдите одним пользователем дважды и сохраните два JWT. С JWT администратора:

```graphql
mutation Block {
  setUserStatus(input: {userId: "<UUID_ПОЛЬЗОВАТЕЛЯ>", status: BLOCKED}) {
    id status
  }
}
```

Оба JWT прекращают работать, Redis-записи удаляются, сеансы в db_a отозваны.
Новый login блокированного пользователя отклоняется. Верните status: ACTIVE:
прежние JWT остаются недействительными, требуется новый вход. Собственная
блокировка администратора запрещена.

## 5. Проверки

```powershell
$env:TEST_REDIS_URL = "redis://127.0.0.1:56379/0"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app scripts tests migrations
.\.venv\Scripts\python.exe -m ruff format --check app scripts tests migrations
```

Тесты проверяют прошлые Query/Mutation и бизнес-условия, подпись/алгоритм JWT,
обязательные claims, срок, issuer/audience, подмену роли, отсутствие активного
сеанса, отказ Redis, повторный вход, блокировку, политику всех операций и TTL
настоящего Redis. Используются отдельные тестовые БД и уникальные Redis-префиксы;
рабочие бизнес-данные и чужие сеансы не очищаются.

Схема GraphQL ЛР2 не изменена: `AuthPayload.sessionToken` теперь содержит JWT.
Новые файлы: common/jwt.py, contracts/session_store.py,
infrastructure/redis_sessions.py, gateway/authorization.py, scripts/init_env.py.
