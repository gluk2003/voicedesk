# VoiceDesk

Сервис для русскоязычной банковской поддержки: распознаёт аудио, определяет тему
обращения и предлагает очередь. Оператор может проверить результат, исправить
тему и посмотреть историю.

## Бизнес-задача

Предварительная сортировка обращений помогает сократить ручную работу и переводы
между отделами. VoiceDesk поддерживает 14 тем: карты, счета, переводы, кредиты и другие.
Если уверенности модели недостаточно, обращение уходит на ручную проверку.
Экономический эффект в реальной поддержке пока не измерялся.

[Описание сервиса](docs/one-pager.pdf) · [Результаты](results/VALIDATION.md)

## Запуск

Нужны Docker с Compose, интернет для первой загрузки и свободные порты 8000, 3001, 3002.
Для Docker достаточно 4 CPU, 6–8 ГБ RAM и 6 ГБ диска. GPU и API-ключи не нужны.

```bash
git clone https://github.com/gluk2003/voicedesk.git
cd voicedesk
docker compose up --build -d
```

При первом запуске `model-init` скачает Whisper small и завершится с кодом 0.
Классификатор уже есть в репозитории. Прогресс загрузки:

```bash
docker compose logs -f model-init worker
```

| Сервис | Адрес |
|---|---|
| Интерфейс | http://localhost:8000 |
| Swagger | http://localhost:8000/docs |
| Grafana | http://localhost:3002/d/voicedesk/voicedesk |
| Dagster | http://localhost:3001 |

В Grafana доступен просмотр без входа; администратор — `admin` / `voicedesk_demo`.
Сервисы доступны только с локального компьютера. Для внешнего размещения нужно
настроить авторизацию и заменить демонстрационные пароли.

Можно отправить текст, загрузить файл или выбрать встроенную запись.
Поддерживаются WAV, MP3, M4A, OGG, FLAC и WebM до 60 секунд и 10 МБ.
После обработки загруженное аудио удаляется, текст и результат остаются в БД.

## Архитектура

```mermaid
flowchart LR
    U[Пользователь] --> API[UI + FastAPI]
    API -->|запрос + outbox| DB[(PostgreSQL)]
    DB --> P[Outbox publisher]
    P --> Q[RabbitMQ]
    Q --> W[ML worker]
    W --> ASR[Whisper small INT8]
    ASR --> C[TF-IDF + Logistic Regression]
    W -->|текст| C
    C --> DB
    DB --> API
    D[Dagster] -->|почасовая витрина| DB
    DB --> G[Grafana]
```

API записывает запрос и событие outbox в одной транзакции. Publisher отправляет
событие в RabbitMQ, worker выполняет инференс и сохраняет ответ. Если брокер
недоступен, запрос ждёт в outbox. Повторная доставка завершённого ID не запускает
обработку заново. Реализация рассчитана на один worker; для нескольких нужна
блокировка или lease на запрос.

Dagster каждую минуту пересчитывает `hourly_metrics`. Grafana показывает темы,
статусы, ошибки, время обработки, ручную проверку и качество по оценкам операторов.
Эта метрика качества учитывает только обращения с обратной связью.
Логи API и worker доступны через `docker compose logs -f api worker`.

## Модели и данные

Речь распознаёт Whisper small через faster-whisper: INT8, CPU, два потока,
русский язык. Тему определяет Logistic Regression по word TF-IDF (1–2 граммы)
и character TF-IDF (3–5 грамм).

Данные — [MINDS-14 ru-RU](https://huggingface.co/datasets/PolyAI/minds14).
Из 539 записей после удаления повторяющихся и пустых текстов осталось 525.
Разбиение train / validation / test: 315 / 105 / 105. TF-IDF обучается на train;
параметр C и порог ручной проверки выбираются на validation. Порог — 0.18.
Модель рассчитана на банковские темы; уверенность не калибрована.

Версии моделей и SHA-256 сохранены в [metadata.json](models/metadata.json),
разбиения — в [splits.json](data/splits.json). Docker устанавливает зависимости
из `requirements.lock`. Лицензии и источники — в [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Результаты

Замеры на Apple M1, 16 ГБ RAM, Docker с 4 CPU и 8 ГБ памяти.

<!-- RESULTS -->
| Метрика | Фактический результат |
|---|---:|
| Классификация текстов: accuracy / macro-F1, n=105 | 94.29% / 0.942 |
| Аудио → тема: accuracy / macro-F1, n=99 | 95.96% / 0.956 |
| Аудио: доля без ручной проверки / accuracy среди них | 94.95% / 98.94% |
| Аудио: среднее / p95 времени worker | 2.45 / 3.11 с |
| Аудио: средний real-time factor | 0.383 |
| Текстовый API: 20 запросов, concurrency 4 | 8.54 req/s |
| Текстовый API: mean / p95 end-to-end | 442 / 574 мс |
| Максимум наблюдаемой суммы памяти контейнеров, 12 замеров | 1538 MiB |
<!-- /RESULTS -->

Текстовый тест использует готовые расшифровки. Размер Whisper выбран на шести
демонстрационных аудиозаписях; итоговая аудиооценка проведена на оставшихся 99.
Время worker не включает очередь, end-to-end время включает polling каждые 150 мс.
Память — максимум 12 снимков контейнеров без расходов виртуальной машины.
Методика и исходные измерения — в [отчёте](results/VALIDATION.md).

## Обучение и проверки

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r training/requirements.txt pytest==8.3.5
python -m pytest tests -q
```

При запущенном Compose:

```bash
python scripts/smoke.py
python scripts/resilience.py
python scripts/check_grafana.py
python scripts/evaluate_audio.py
```

`smoke.py` проверяет API и ETL. `resilience.py` временно останавливает RabbitMQ
и проверяет восстановление очереди. `evaluate_audio.py` обрабатывает 99 записей
за несколько минут. Результаты сохраняются в `results/`.

Повторное обучение и обновление контейнеров:

```bash
python training/train.py
docker compose up --build -d api worker
```

## One-pager

PDF собирается из сохранённых метрик:

```bash
pip install -r docs/requirements.txt
python scripts/build_onepager.py
```

На Linux добавьте `--font-dir /usr/share/fonts/truetype/dejavu`.

## Остановка

```bash
docker compose stop
docker compose start
```

`docker compose down` удалит контейнеры и сохранит данные.
С флагом `-v` будут удалены также БД, очередь и кеш модели.
