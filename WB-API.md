# Wildberries API: доступы, методы и команды

Справочник для продавцов и разработчиков интеграций. По состоянию на 10 декабря 2026 года. Методы ниже покрывают задачи, для которых мы используем WB API: заказы, остатки, финансы, реклама, цены, карточки, поставки и отзывы.

## Подключение

1. В кабинете WB Партнёры откройте раздел доступа к API и создайте токен для своей интеграции.
2. Выберите тип токена и категории по документации каждого метода. Для выгрузок используйте режим чтения. Для автоматизации записи заведите отдельный токен с нужной категорией.
3. Передавайте токен в заголовке `Authorization`. Храните его в менеджере секретов или в защищённой конфигурации своего приложения. В примерах ниже `WB_TOKEN` вводится интерактивно.
4. Проверьте сначала `/ping`, затем один нужный метод. Успешный `/ping` подтверждает связь с API. Категорию, тип токена и режим доступа проверяет сам рабочий метод.

Выбор токена зависит от сценария интеграции. Например, список финотчётов и детализация по ID требуют персональный или сервисный токен. У метода детализации за период набор допустимых типов шире. Лимиты также различаются по типу токена. [Авторизация и /ping](https://dev.wildberries.ru/docs/openapi/api-information) · [Создание и обновление токена](https://dev.wildberries.ru/knowledge-base/articles/019d49a1-01c8-7cba-95ca-1b95904886b7) · [Финансовые методы](https://dev.wildberries.ru/docs/openapi/documents-and-accounting)

## Карта методов

| Задача | Хост | Методы для чтения |
|---|---|---|
| Оперативные заказы и продажи | `statistics-api.wildberries.ru` | `GET /api/v1/supplier/orders`, `GET /api/v1/supplier/sales` |
| Воронка и остатки на складах WB | `seller-analytics-api.wildberries.ru` | `POST /api/analytics/v3/sales-funnel/products`, `POST /api/analytics/v1/stocks-report/wb-warehouses` |
| Платное хранение | `seller-analytics-api.wildberries.ru` | `GET /api/v1/paid_storage`, затем `GET /api/v1/paid_storage/tasks/{task_id}/status` и `GET /api/v1/paid_storage/tasks/{task_id}/download` |
| FBS: свои склады, остатки, сборочные задания | `marketplace-api.wildberries.ru` | `GET /api/v3/warehouses`, `POST /api/v3/stocks/{warehouseId}`, `GET /api/v3/orders`, `GET /api/v3/orders/new`, `POST /api/v3/orders/status` |
| Финансы: список, детализация, баланс | `finance-api.wildberries.ru` | `POST /api/finance/v1/sales-reports/list`, `POST /api/finance/v1/sales-reports/detailed`, `POST /api/finance/v1/sales-reports/detailed/{reportId}`, `GET /api/v1/account/balance` |
| Кампании, статистика и списания за рекламу | `advert-api.wildberries.ru` | `GET /adv/v1/promotion/count`, `GET /adv/v3/fullstats`, `GET /adv/v1/upd`, `GET /adv/v1/balance`, `GET /adv/v1/budget` |
| Карточки, артикулы, размеры и штрихкоды | `content-api.wildberries.ru` | `POST /content/v2/get/cards/list`, `POST /content/v2/get/cards/trash` |
| Цены и скидки продавца | `discounts-prices-api.wildberries.ru` | `GET /api/v2/list/goods/filter` |
| FBW: поставки и состав поставок | `supplies-api.wildberries.ru` | `POST /api/v1/supplies`, `GET /api/v1/supplies/{supplyId}`, `GET /api/v1/supplies/{supplyId}/goods`, `POST /api/v1/acceptance/options` |
| Тарифы | `common-api.wildberries.ru` | `GET /api/v1/tariffs/box`, `GET /api/v1/tariffs/commission`, `GET /api/tariffs/v1/acceptance/coefficients` |
| Отзывы | `feedbacks-api.wildberries.ru` | `GET /api/v1/feedbacks` |

`POST` может быть операцией чтения. Для загрузки цен, изменения остатков, ставок, статусов сборочных заданий и публикации ответов используйте описанный в соответствующем разделе API метод с правом записи. Перед записью сверяйте магазин, идентификаторы и ожидаемое изменение. [Категории и домены](https://dev.wildberries.ru/knowledge-base/articles/019d49a0-e281-7c0a-b50a-1cd1e5e149fa) · [FBS](https://dev.wildberries.ru/docs/openapi/orders-fbs) · [Реклама](https://dev.wildberries.ru/docs/openapi/promotion)

## Команды с ключом своего магазина

Bash и curl. Запросы в примерах читают данные. Введите токен один раз в текущем терминале.

```bash
read -r -s -p 'Токен WB: ' WB_TOKEN
printf '\n'
```

Проверить подключение.

```bash
printf 'Authorization: %s\n' "$WB_TOKEN" |
  curl --fail-with-body --silent --show-error --header @- \
    'https://common-api.wildberries.ru/ping'
```

Получить первые строки дневной детализации. Замените даты на нужный период. Размер страницы здесь уменьшен для примера. Для полной выгрузки используйте `rrdId` последней строки как курсор следующего запроса и обрабатывайте ответ `204` как окончание выборки.

```bash
printf 'Authorization: %s\n' "$WB_TOKEN" |
  curl --fail-with-body --silent --show-error --header @- \
    --header 'Content-Type: application/json' \
    --data '{"dateFrom":"2026-12-01T00:00:00","dateTo":"2026-12-01T23:59:59","limit":100,"rrdId":0,"period":"daily"}' \
    'https://finance-api.wildberries.ru/api/finance/v1/sales-reports/detailed'
```

Посмотреть список рекламных кампаний с токеном категории «Продвижение».

```bash
printf 'Authorization: %s\n' "$WB_TOKEN" |
  curl --fail-with-body --silent --show-error --header @- \
    'https://advert-api.wildberries.ru/adv/v1/promotion/count'
unset WB_TOKEN
```

## Команды из нашего контура

Этот список описывает инструменты из рабочего окружения с настроенными зависимостями и доступами. Для запуска с нуля используйте запросы выше. Команды ниже предполагают текущий каталог с `business/scripts`. Скрипты сборки читают `WB_TOKEN` из локальной конфигурации, скрипт отзывов использует `WB_FEEDBACKS_TOKEN`.

| Команда | Что делает |
|---|---|
| `python3 business/scripts/fetch_wb.py 2026-12-01` | Скачивает дневной снимок заказов и продаж с API |
| `python3 business/scripts/fetch_wb_finance.py 2026-12-01` | Скачивает дневной финотчёт, сверяет детализацию с итогами и сохраняет JSON |
| `python3 business/scripts/fetch_wb_weekly.py` | Пробует собрать отчёт за прошлую неделю. Можно передать `YYYY-WNN`. `--watch` включает опрос и уведомление в Telegram |
| `python3 business/scripts/fetch_wb_ads.py 2026-12-01` | Собирает рекламный снимок за дату |
| `python3 business/scripts/fetch_wb_prices.py 2026-12-01` | Собирает снимок цен. При обнаружении изменений может отправить уведомление в Telegram |
| `python3 business/scripts/wb_brief.py 2026-12-01` | Выводит сводку по готовым локальным выгрузкам |
| `python3 business/scripts/wb_box_labels.py labels.pdf --supply SUPPLY_ID` | Сопоставляет этикетки коробов с составом поставки |
| `python3 business/scripts/wb_reviews.py --collect --dry-run` | Готовит черновики ответов без публикации и отправки в Telegram |
| `python3 business/scripts/export_wb_coinvest.py --dry-run` | Просматривает результат экспорта истории соинвеста перед записью в Google Таблицы |

Также используются мониторинг витрины, HTTP-клиент e-stat для загрузки данных по магазинам и фоновые задачи синхронизации. Скриншот витрины, оперативный заказ и строка финансового отчёта отвечают на разные вопросы и сверяются каждый со своим источником.

## Как сверять результат

- Заказы и предварительные продажи смотрите в статистике. Начисления, сторно, логистику и сумму к перечислению сверяйте по финотчёту. Для целой недели используйте недельный отчёт, для одного дня дневной. При объединении данных исключайте перекрывающиеся даты и учитывайте оба отчёта, если кабинет формирует отдельные отчёты по РФ и ЕАЭС.
- Сумму `forPay` возврата вычитайте из выплат по продажам при агрегации этих строк. Для сверки итогов проверяйте заголовок отчёта и детализацию одной и той же выгрузки.
- Остаток продавца для FBS берите с его склада. Остаток на складе WB сверяйте по аналитике WB. Товары в пути держите отдельными колонками.
- Рекламную статистику по артикулам берите из `fullstats`. Списания кабинета выгружайте через `upd`. Рекламные удержания из финотчёта сверяйте по их собственным датам.
- При `401` проверяйте срок, тип и категорию токена. При `403` сверяйте разрешения метода. При `429` выдерживайте паузу по заголовкам WB и применяйте лимит конкретного метода. Логируйте статус и маршрут без заголовка авторизации.

[Документация WB API](https://dev.wildberries.ru/docs/openapi/api-information) · [Аналитика и остатки](https://dev.wildberries.ru/docs/openapi/analytics) · [Выгрузка и сверка финотчёта](https://dev.wildberries.ru/en/knowledge-base/articles/01a20b21-e05e-7cbf-89e4-8ac1dac520aa)
