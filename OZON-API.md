# Ozon API: доступы, методы и команды

Справочник для продавцов и разработчиков интеграций. По состоянию на 10 декабря 2026 года. Описывает два контура, которые мы используем: Seller API для магазина и Performance API для рекламы.

## Подключение

| Контур | Хост | Что нужно |
|---|---|---|
| Seller API | `api-seller.ozon.ru` | `Client-Id` и `Api-Key` в заголовках. В примерах и наших скриптах это `OZON_CLIENT_ID` и `OZON_API_KEY` |
| Performance API | `api-performance.ozon.ru` | Отдельные `OZON_PERF_CLIENT_ID` и `OZON_PERF_CLIENT_SECRET`. Наша интеграция обменивает их на временный токен через `POST /api/client/token` и передаёт его как `Authorization: Bearer …` |

В разделе API-ключей кабинета выберите нужный контур. Дайте ключу Seller роли для своих задач. Для проверки пары и ролей можно вызвать `POST /v1/roles`, затем проверить нужный метод своим ключом. Для Performance создайте ключ в рекламном аккаунте, убедитесь, что выбран нужный аккаунт, и обновляйте токен по сроку из ответа. Храните ключи вне репозитория. Отдельный ключ записи используйте только для операций, которые меняют кабинет.

[Начало работы с Seller API](https://docs.ozon.ru/global/api/intro/) · [Документация Seller API](https://docs.ozon.ru/api/seller/) · [Ключи Performance API](https://docs.ozon.com/global/api/perfomance-api/) · [Ozon for dev об OAuth](https://dev.ozon.ru/news/691-Performance-API-Optimizatsiia-kontrolia-dostupov-cherez-OAuth/)

## Seller API: что откуда брать

В таблице приведены операции чтения из нашей карты источников. Перед подключением проверьте версию метода, параметры и роли в документации Ozon.

| Задача | Метод или последовательность |
|---|---|
| Проверка пары и ролей | `POST /v1/roles` |
| Каталог и связь идентификаторов | `POST /v3/product/list` → `POST /v3/product/info/list` |
| Цены продавца, акции и соинвест | `POST /v5/product/info/prices`. Условия акций проверяйте в разделе «Акции» Seller API. Для фактической цены покупателя смотрите детализацию отправления |
| Воронка и аналитика SKU | `POST /v1/analytics/data` |
| Заказы и отправления | `POST /v3/posting/fbo/list` и `POST /v4/posting/fbs/list` для списков в нашем клиенте. `POST /v2/posting/fbo/get` и `POST /v3/posting/fbs/get` для детализации |
| Остатки и оборачиваемость | `POST /v4/product/info/stocks`, `POST /v2/analytics/stock_on_warehouses`, `POST /v1/analytics/stocks_turnover` |
| Возвраты и выкупы | `POST /v1/returns/list`, `POST /v1/finance/products/buyout` |
| Итог по магазину | `POST /v1/finance/balance`. Для отчёта реализации используем `POST /v2/finance/realization` |
| Транзакции и детализация начислений | `POST /v3/finance/transaction/list`, `POST /v3/finance/transaction/totals`, `POST /v1/finance/accrual/by-day` и справочник `POST /v1/finance/accrual/types` |
| Поставки FBO, состав и акты | `POST /v3/supply-order/list`, `POST /v3/supply-order/get`, `POST /v1/supply-order/bundle`, `POST /v1/supply-order/act/summary/get`, `POST /v1/supply-order/act/product/get` |
| Отчёт о размещении | `POST /v1/report/placement/by-supplies/create`, затем `POST /v1/report/info` |
| Чаты и отзывы | `POST /v1/chat/list`, `POST /v1/chat/history`, `POST /v1/review/list`. Проверьте доступность категории для магазина |

Изменение цены, остатков, акций, кампаний, поставок, принятие актов и сообщения покупателям требуют соответствующей роли и меняют состояние. Перед записью сверяйте аккаунт, товар, отправление или поставку. Для асинхронной операции сохраните её ID и проверьте результат перед повторным запросом. Например, для приёмки акта используются `POST /v1/supply-order/act/accept` и `POST /v1/supply-order/act/accept/status`.

## Performance API: реклама

| Что нужно | Маршрут |
|---|---|
| Список кампаний | `GET /api/client/campaign` с пагинацией |
| Расход и дневная статистика | `GET /api/client/statistics/daily/json` |
| Статистика по товарам в кампаниях | `POST /api/client/statistics/products/sku` для вчера и сегодня. Для истории используем асинхронный отчёт |
| Асинхронный отчёт | `POST /api/client/statistics` → `GET /api/client/statistics/{uuid}` → `GET /api/client/statistics/report` |
| Заказы кампаний с оплатой за заказ | `POST /api/client/statistic/orders/generate/json` или `POST /api/client/statistics/all_sku_promo/orders/generate/json`, в зависимости от контура кампании |

Сохраняйте UUID отчёта и дожидайтесь статуса готовности. При чтении выгрузки учитывайте формат ответа, в том числе ZIP. Сводите расходы по типам продвижения и проверяйте, что одна кампания не учтена дважды в сводной цифре. [Справка Performance API](https://docs.ozon.com/global/api/perfomance-api/)

## Команды с ключами своего магазина

Bash и curl. Проверить Seller API и роли ключа. Ключ вводится без отображения.

```bash
read -r -p 'Client-Id Ozon Seller: ' OZON_CLIENT_ID
read -r -s -p 'Api-Key Ozon Seller: ' OZON_API_KEY
printf '\n'
printf 'Client-Id: %s\nApi-Key: %s\n' "$OZON_CLIENT_ID" "$OZON_API_KEY" |
  curl --fail-with-body --silent --show-error --header @- \
    --header 'Content-Type: application/json' --data '{}' \
    'https://api-seller.ozon.ru/v1/roles'
```

Получить финотчёт за день теми же реквизитами. Замените дату на нужную.

```bash
printf 'Client-Id: %s\nApi-Key: %s\n' "$OZON_CLIENT_ID" "$OZON_API_KEY" |
  curl --fail-with-body --silent --show-error --header @- \
    --header 'Content-Type: application/json' \
    --data '{"date_from":"2026-12-01","date_to":"2026-12-01"}' \
    'https://api-seller.ozon.ru/v1/finance/balance'
unset OZON_CLIENT_ID OZON_API_KEY
```

Проверить Performance API и прочитать первую страницу кампаний. Python 3, внешние библиотеки не нужны. Токен остаётся в памяти процесса.

```python
import getpass
import json
from urllib.request import Request, urlopen

base = "https://api-performance.ozon.ru"
credentials = {
    "client_id": input("Client ID Ozon Performance: "),
    "client_secret": getpass.getpass("Client secret Ozon Performance: "),
    "grant_type": "client_credentials",
}
token_request = Request(
    base + "/api/client/token",
    data=json.dumps(credentials).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urlopen(token_request, timeout=30) as response:
    token = json.load(response)["access_token"]

campaign_request = Request(
    base + "/api/client/campaign",
    headers={"Authorization": f"Bearer {token}"},
)
with urlopen(campaign_request, timeout=30) as response:
    print(json.dumps(json.load(response), ensure_ascii=False, indent=2))
```

## Команды из нашего контура

Для этих скриптов нужен настроенный рабочий checkout с каталогом `business/scripts`, зависимостями, локальной конфигурацией и, где требуется, сохранёнными снимками. Публичные примеры выше можно запускать самостоятельно.

| Команда | Что делает |
|---|---|
| `python3 business/scripts/fetch_ozon.py 2026-12-01` | Сохраняет дневной снимок заказов, остатков и финансов как JSON |
| `python3 business/scripts/fetch_ozon_ads.py 2026-12-01 --no-send --no-recalc` | Собирает снимок рекламы и связанных показателей за дату |
| `python3 business/scripts/fetch_ozon_ads.py --intraday --no-send` | Сохраняет внутридневной снимок без уведомления в Telegram |
| `python3 business/scripts/ozon_brief.py 2026-12-01 --days 7 --no-search` | Выводит сводку по снимкам, пропуская сетевой поиск позиций |
| `python3 business/scripts/ozon_rop.py 2026-12-01 --no-send` | Сохраняет локальный отчёт РОПа по рекламе, марже и запасу |
| `python3 business/scripts/ozon_acts.py` | Проверяет акты и обновляет локальное состояние. Требует настроенного `OZON_API_KEY_WRITE`. С `--accept-confirmed` может принимать прошедшие сверку акты в Ozon |
| `python3 business/scripts/export_ozon_coinvest.py --dry-run` | Просматривает результат экспорта соинвеста перед записью в Google Таблицы |

Для поиска методов у нас есть локальный `lookup_endpoint.py` по OpenAPI. Он поддерживает команды `tags`, `search` и `show` для Seller и Performance. Читатели могут искать методы в официальной документации по ссылкам ниже.

В рабочем контуре также есть отдельное наблюдение за видимой покупателю ценой, разметка коробов для FBO и интеграция e-stat. E-stat проверяет Seller и Performance отдельно, загружает заказы, финансы, возвраты, запасы и рекламу, показывает статус синхронизации по магазину и формирует отчёты. Право чтения рабочего скрипта зависит от назначенной роли ключа. В частности, общий загрузчик рекламы и актов предпочитает `OZON_API_KEY_WRITE`, когда он задан.

## Как сверять результат

- Для итогов по магазину используйте `finance/balance`. Отдельно держите валовую выручку, сумму реализации, соинвест и сумму к оплате. Остатки на начало и конец периода берите по границам периода.
- Для расходов по артикулам используйте строки начислений и транзакций. Для выкупов и возвратов ведите отдельные ряды. Цену покупателя по позиции сверяйте в детализации отправления.
- Для остатков сверяйте схему FBO или FBS, SKU, склад и статус товара. Для поставок связывайте данные по ID поставки и составу.
- Разбивайте выгрузки на интервалы, разрешённые конкретным методом. Сверяйте границы по часовому поясу отчёта и обрабатывайте курсоры до конца. Рекламные данные за последние дни могут дозаполняться.
- При `401` или `403` проверьте пару ключей, аккаунт и роли. При `429`, сетевой ошибке или `5xx` повторяйте чтение с паузой. Успешный пустой ответ сверяйте с периодом, правами и статусом формирования отчёта.

[Документация Seller API](https://docs.ozon.ru/api/seller/) · [Справка Performance API](https://docs.ozon.com/global/api/perfomance-api/)
