# ЛР4: демонстрация бизнес-операций

Рабочая папка: `D:\bsuir\iisik\project`. Продолжение ЛР3 без переезда и сброса данных.

## Запуск

```powershell
Set-Location D:\bsuir\iisik\project
$env:TEMP = "$PWD\.tmp"
$env:TMP = $env:TEMP
.\.venv\Scripts\python.exe -m scripts.migrate
.\.venv\Scripts\python.exe -m scripts.run_stack --migrate
```

PostgreSQL должен быть запущен (`docker compose up -d --wait`). Seed нужен только
для первоначального наполнения; существующие БД очищать не требуется.
Откройте http://localhost:8000/graphql. В ЛР6 сначала запустите весь стек по README; X/N обновляются асинхронно через Kafka. Операции находятся в `docs/lr4-examples.graphql`.
В GraphiQL можно вставить весь файл и выбирать именованную операцию.
Для переменных ниже используйте панель Variables; токен задавайте в Headers:

```json
{"Authorization":"Bearer <JWT_ИЗ_LOGIN>"}
```

Для регистрации и входа заголовок не нужен. Для остальных операций он обязателен.
После ЛР5 `sessionToken` — JWT со сроком по умолчанию 1 час. Сначала выполните
Login: contact `admin@demo.local`, `broker@demo.local` или `investor@demo.local`,
password `demo-password`. Сохраните JWT каждой роли. Ниже слова «JWT администратора» /
«JWT брокера» означают результат этого входа. Прежние фиксированные токены запрещены.
Подробная настройка Redis и аутентификации — `docs/LAB5.md`.

## Сценарий с новыми данными

1. **CreateCategory**, JWT администратора, переменные:
   `{"input":{"name":"ЛР4 демо","description":"Тестовые инструменты"}}`.
   Сохраните ответ `id` как CATEGORY_ID. При повторной демонстрации используйте другое имя
   либо передайте прежний id для изменения категории.
2. **AddAsset**, JWT брокера:
   `{"input":{"categoryId":"CATEGORY_ID","ticker":"LAB4","name":"Учебный актив","currentPrice":"100","currency":"USD"}}`.
   Сохраните ASSET_ID. Эта операция не меняет цены существующих демоинструментов.
3. **Register**, без заголовка:
   `{"input":{"name":"Студент ЛР4","contact":"lab4@example.test","password":"lab4-password","role":"INVESTOR"}}`.
   Сохраните `sessionToken` и `user.id`. Контакт должен быть новым. `investorId` создаётся
   автоматически. При повторном запуске используйте **Login** с contact/password.
4. **CreatePortfolio**, новый токен:
   `{"input":{"name":"Портфель ЛР4","baseCurrency":"USD"}}`.
   Сохраните PORTFOLIO_ID. Оценка 0, доходность null, позиций пока нет.
5. **Funds**, новый токен:
   `{"input":{"portfolioId":"PORTFOLIO_ID","type":"DEPOSIT","amount":"1000","currency":"USD","idempotencyKey":"lab4-deposit-УНИКАЛЬНЫЙ-СУФФИКС"}}`.
   Свободных денег 1000. Повторите с тем же ключом: ID операции и остаток сохранятся.
6. **Buy**, новый токен:
   `{"input":{"portfolioId":"PORTFOLIO_ID","assetId":"ASSET_ID","quantity":"5","operationId":"550e8400-e29b-41d4-a716-446655440001"}}`.
   В портфеле 5 единиц на 500, свободных денег 500. Повтор с тем же operationId не
   покупает ещё 5. Для каждого нового действия создавайте новый UUID.
7. **UpdatePrice**, JWT брокера:
   `{"input":{"assetId":"ASSET_ID","newPrice":"120"}}`.
   Стоимость позиций 600, финансовый результат 100, доходность 0.1.
   Цена и аналитика X обновляются через mock-клиенты; владелец получает уведомление.
8. **Sell**, новый токен:
   `{"input":{"portfolioId":"PORTFOLIO_ID","assetId":"ASSET_ID","quantity":"2","operationId":"550e8400-e29b-41d4-a716-446655440002"}}`.
   Остаток 3, стоимость 360, свободные деньги 740. Средняя цена оставшихся единиц 100.
9. **Funds**, новый токен:
   `{"input":{"portfolioId":"PORTFOLIO_ID","type":"WITHDRAW","amount":"200","currency":"USD","idempotencyKey":"lab4-withdraw-УНИКАЛЬНЫЙ-СУФФИКС"}}`.
10. **Analytics**, новый токен, `{"portfolioId":"PORTFOLIO_ID"}`:
    currentValue=360, investmentBase=800, cashBalance=540, netAssetValue=900,
    financialResult=100, returnRate=0.125, tradeVolume=740, netFundsFlow=800.
    Структура состоит из одного актива с весом 1.
11. **GenerateReport**, новый токен:
    `{"input":{"portfolioId":"PORTFOLIO_ID","period":{"from":"2026-01-01","to":"2099-01-01"}}}`.
    Возвращается READY и сохранённый JSON; сохраните REPORT_ID. Последующее изменение
    цены не меняет ранее созданный отчёт. N сообщает о готовности владельцу портфеля.
12. **UnreadNotifications**, новый токен, без переменных. Сохраните NOTIFICATION_ID;
    **MarkRead**, `{"notificationId":"NOTIFICATION_ID"}`. Статус READ, readAt заполнен.
    Повторное прочтение не меняет readAt.
13. **SetStatus**, JWT администратора:
    `{"input":{"userId":"USER_ID","status":"BLOCKED"}}`.
    Прежний токен пользователя теперь отклоняется. Верните ACTIVE, затем выполните
    Login: разблокировка не восстанавливает отозванные сеансы.
14. **CreateCategory** с прежним id, новым именем / `isActive:false` демонстрирует
    изменение категории. Новые покупки в ней запрещены, продажа имеющихся активов разрешена.

Подставляйте реальные UUID вместо CATEGORY_ID / ASSET_ID / PORTFOLIO_ID / USER_ID.
UUID и ключи из примера пригодны для одного нового набора действий, затем их меняйте.

## Фильтры, сортировка и агрегирование

- **FilteredAssets**: статус ACTIVE, сортировка цены по убыванию, limit/offset,
  totalCount и hasNextPage. Передайте `{"categoryId":"CATEGORY_ID"}` для своей категории.
- **FilteredTrades**: сделки выбранного портфеля типа BUY с сортировкой AMOUNT DESC.
- **Analytics**: стоимость позиций, денежный остаток, инвестиционная база, NAV, результат,
  доходность, сумма оборота и потоков, веса активов. Период фильтрует оборот и потоки;
  текущая оценка и база доходности учитывают всю историю.

## Проверки ошибочных действий

- Купить больше, чем позволяют свободные деньги, или продать больше остатка → INVALID_INPUT.
- Вывести больше свободных денег → INVALID_INPUT; данные и outbox не меняются.
- Использовать валюту, отличную от базовой валюты портфеля → INVALID_INPUT.
- Повторить operationId / idempotencyKey с другой суммой или количеством → CONFLICT.
- Инвестору обновить цену или управлять категорией → FORBIDDEN.
- Обратиться к чужому портфелю / уведомлению → FORBIDDEN.
- Передать несуществующий UUID в Mutation → NOT_FOUND; неверный формат → INVALID_INPUT.
- Нулевые / отрицательные суммы, лишняя дробная точность, обратный период → INVALID_INPUT.

Детали транзакций, восстановления проекций и ограничения одного процесса описаны в README.
