# ЛР6: демонстрация gRPC и Kafka

Проект: `D:\bsuir\iisik\project`. Запуск всего стенда описан в README:
`docker compose up -d --wait`, затем `python -m scripts.run_stack --migrate`.
Старые данные сохраняются, `--seed` без необходимости не добавляйте.

## Что показать

1. **Семь работающих gRPC-сервисов**. В `.tmp/stack/grpc-*.log` виден отдельный
   запуск A/C/P/F/R/N/X. В `app/transport/generated/services.proto` находятся все
   request/response и методы. Каждый процесс подключает свою PostgreSQL БД.
2. **GraphQL через gRPC**. Выполните login и Query me, assets, portfolio с JWT.
   Gateway не открывает БД. Портфель получает цены C и сводку F через gRPC;
   денежные операции F проверяют владельца через P.
3. **События Kafka**. Создайте новый портфель, пополните его, купите актив.
   Затем дождитесь currentValue/cashBalance в portfolioAnalytics. Смена цены
   брокером создаёт E3, P пересчитывает оценку и создаёт E7/E11, X обновляет цену
   и показатели, N доставляет сообщение владельцу.
4. **Отчёт и уведомление**. После сходимости аналитики вызовите
   generateInvestmentReport, дождитесь уведомления о готовности и markNotificationRead.
   R → outbox → Kafka → N выполняется независимо от ответа Mutation.
5. **Права доступа**. Без JWT, без Redis-сеанса, с чужим портфелем и с недостаточной
   ролью доступ запрещён. Механизмы ЛР5 сохранены.
6. **Сбои и повторы**. Продемонстрируйте сохранение outbox при отказе Kafka,
   повторную доставку, отсутствие дублей и обработку невалидных данных через DLQ.

Все 12 операций и переменные — `docs/lr4-examples.graphql` и `docs/LAB4.md`.
Пошаговые суммы финансового сценария из ЛР4 остаются теми же. Между Mutation и
Query X/N теперь возможна задержка: повторите чтение через несколько секунд.
Если отчёт вернул FAILED_PRECONDITION, подождите обработки событий и повторите
его создание. При ответе READY сохранённый снимок уже согласован с P/F.

## Наблюдение за Kafka

Команды из папки проекта (PowerShell):

```powershell
docker compose ps
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list
docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --all-groups --describe
```

Для рабочих групп фильтруйте имена portfolio-v1-portfolio, portfolio-v1-analytics,
portfolio-v1-notifications; тестовые группы имеют уникальный префикс test-lr6-….
Нормальное состояние после обработки — LAG=0.

Просмотр событий отдельным диагностическим consumer, без изменения рабочих offset:

```powershell
docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic portfolio.events.v1 --from-beginning --timeout-ms 5000 --max-messages 10
```

В envelope видны source, version=1, event_id, aggregate_id/version, event_type и payload.
JWT / пароль в события не входят. P/F используют portfolio_id как ключ partition.
Подписчик X обрабатывает факты/проекции, N — E7/E11/E10, P — E3/E8/E9.
Издатели и подписчики перечислены в таблице README.

## Наблюдение за outbox и проекциями

```powershell
docker compose exec -T postgres psql -U lab -d db_p -c "SELECT event_type,aggregate_id,aggregate_version,published_at FROM outbox_event ORDER BY created_at DESC LIMIT 10"
docker compose exec -T postgres psql -U lab -d db_x -c "SELECT portfolio_id,current_value,return_rate,source_version FROM portfolio_metric_snapshot ORDER BY recorded_at DESC LIMIT 10"
docker compose exec -T postgres psql -U lab -d db_n -c "SELECT type,status,object_id FROM notification ORDER BY created_at DESC LIMIT 10"
```

published_at=NULL означает ожидающую публикацию; время появляется после ACK Kafka.
Завершение отправки не означает завершение обработки всеми группами — смотрите LAG.
В X сохраняются цены и версии, позиции, факты сделок и F, снимки показателей.
N дедуплицирует событие по source_event_id, X — по ID фактов и версии снимка.

## Проверка отказа Kafka

На демонстрационном стенде, пока run_stack работает:

```powershell
docker compose stop kafka
```

С JWT инвестора выполните новую registerFundsOperation с новым idempotencyKey:
исходная операция F сохраняется, поскольку публикация отделена outbox. Аналитика
останется прежней до восстановления Kafka; не создавайте отчёт до сходимости X.
В логах publisher/consumer будут сообщения о повторе соединения, исходные данные
не откатываются. Верните Kafka:

```powershell
docker compose start kafka
```

Дождитесь published_at и LAG=0, повторите portfolioAnalytics. При временной ошибке
самого gRPC-сервиса consumer не коммитит offset и повторит обработку после восстановления.
Внутренний сервер без служебного ключа возвращает UNAUTHENTICATED.

## Автоматические проверки

```powershell
$env:TEST_REDIS_URL = "redis://127.0.0.1:56379/0"
$env:TEST_KAFKA_BOOTSTRAP_SERVERS = "127.0.0.1:59092"
python -m pytest -q
```

Интеграционные тесты проверяют реальный lifecycle, независимые gRPC-реплики F с
общим Redis-lock, повтор события, retry без потери offset, опубликованный outbox
и DLQ для невалидного payload. Протоколы проверяются отдельным тестом на полноту.

## Особенности учебного стенда

- Стек использует loopback без TLS и один Kafka broker, replication factor 1.
- Секрет JWT и служебный ключ одинаковы во всех процессах одного стенда; endpoints
  можно изменить JSON-настройкой GRPC_ENDPOINTS. Внешние клиенты получают только JWT.
- Между SQL и Kafka нет общей транзакции; возможны дубли, обработчики идемпотентны.
- Согласованность аналитики и уведомлений — eventual consistency, без синхронного mock.
- Полная остановка Python-компонентов — Ctrl+C в терминале run_stack; данные Docker
  сохраняются на D. Не запускайте вторую копию на тех же портах.
