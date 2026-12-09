"""Build the concise validation report and README table from raw measurements."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(p):
    return json.loads((ROOT / p).read_text())


m = read("models/metadata.json")
s = read("results/smoke.json")
a = read("results/audio-evaluation.json")["summary"]
tiny = read("results/smoke-tiny.json")["audio_summary"]
b = s["text_benchmark"]
resources = read("results/resource-samples.json")
env = read("results/environment.json")


def mib(value):
    raw = value.split("/")[0].strip()
    n, unit = re.match(r"([\d.]+)(\w+)", raw).groups()
    return (
        float(n)
        * {
            "B": 1 / 2**20,
            "KiB": 1 / 1024,
            "MiB": 1,
            "GiB": 1024,
            "kB": 1000 / 2**20,
            "MB": 1000**2 / 2**20,
            "GB": 1000**3 / 2**20,
        }[unit]
    )


totals = [sum(mib(c["MemUsage"]) for c in x["containers"]) for x in resources]
worker = max(
    mib(c["MemUsage"])
    for x in resources
    for c in x["containers"]
    if c["Name"] == "voicedesk-worker-1"
)
resource = {
    "samples": len(resources),
    "max_observed_total_mib": max(totals),
    "min_observed_total_mib": min(totals),
    "max_observed_worker_mib": worker,
    "note": "Sum of docker stats reported memory for VoiceDesk containers; excludes VM/engine overhead and is not a continuous peak measurement.",
}
(ROOT / "results/resource-summary.json").write_text(json.dumps(resource, indent=2))
table = f"""| Метрика | Фактический результат |
|---|---:|
| Классификация текстов: accuracy / macro-F1, n=105 | {m["test_accuracy"] * 100:.2f}% / {m["test_macro_f1"]:.3f} |
| Аудио → тема: accuracy / macro-F1, n={a["n"]} | {a["accuracy"] * 100:.2f}% / {a["macro_f1"]:.3f} |
| Аудио: доля без ручной проверки / accuracy среди них | {a["auto_coverage"] * 100:.2f}% / {a["auto_accuracy"] * 100:.2f}% |
| Аудио: среднее / p95 времени worker | {a["mean_processing_ms"] / 1000:.2f} / {a["p95_processing_ms"] / 1000:.2f} с |
| Аудио: средний real-time factor | {a["mean_real_time_factor"]:.3f} |
| Текстовый API: {b["n"]} запросов, concurrency {b["concurrency"]} | {b["throughput_requests_s"]:.2f} req/s |
| Текстовый API: mean / p95 end-to-end | {b["mean_end_to_end_ms"]:.0f} / {b["p95_end_to_end_ms"]:.0f} мс |
| Максимум наблюдаемой суммы памяти контейнеров, {len(resources)} замеров | {max(totals):.0f} MiB |
"""
p = ROOT / "README.md"
t = p.read_text()
t = re.sub(
    r"<!-- RESULTS -->.*?<!-- /RESULTS -->",
    "<!-- RESULTS -->\n" + table + "<!-- /RESULTS -->",
    t,
    flags=re.S,
)
p.write_text(t)
report = f"""# Проверка VoiceDesk

Дата: 9 декабря 2026 года. Apple M1, 16 ГБ RAM; Docker/Colima Linux ARM64,
{env["docker_cpus"]} vCPU, {env["docker_memory_bytes"] / 2**30:.2f} GiB памяти виртуальной машины.
Все результаты получены исполнением сохранённого кода. GPU и внешний inference API не использовались.

{table}

## Качество модели

Текстовый classifier: {m["split_sizes"]["train"]} train, {m["split_sizes"]["validation"]} validation,
{m["split_sizes"]["test"]} test. TF-IDF обучен только на train. C={m["selected_C"]} выбран
по validation macro-F1. Порог {m["threshold"]:.2f} выбран только на validation при цели 98% accuracy
среди автоматически принятых. На validation покрытие {m["validation_auto_coverage"] * 100:.2f}%,
accuracy {m["validation_auto_accuracy"] * 100:.2f}%; на test текстов покрытие
{m["test_auto_coverage"] * 100:.2f}%, accuracy среди принятых {m["test_auto_accuracy"] * 100:.2f}%.
Цель validation не гарантирует такой же результат на новых данных.

Для ASR сначала проверены шесть фиксированных демонстрационных записей. Tiny распознал
верную тему в {tiny["intent_accuracy"] * 100:.1f}% случаев, small — в
{s["audio_summary"]["intent_accuracy"] * 100:.1f}%. Small выбран после просмотра этих
шести записей; их результат нельзя считать независимым финальным тестом.
Исходный прогон tiny сохранён в `smoke-tiny.json`; порог маршрутизации в нём был 0.10,
поэтому сравнение покрытий маршрутизации между прогонами не является чистым ASR-экспериментом.
Размер текстовой модели, её C и правила извлечения признаков в этом сравнении одинаковы.

После фиксации small проверены оставшиеся **{a["n"]}** тестовых аудиозаписей,
исключая шесть демонстрационных row ID. Ошибок выполнения: **{a["failed"]}**.
Accuracy учитывает все записи, включая технические отказы как ошибки.
На ручную проверку направлено {a["review_count"]}. Это один небольшой банковский
датасет; доверительная оценка обобщения и независимость по дикторам не заявляются.

WER относительно текстов датасета: **{a["wer_vs_dataset_transcripts"] * 100:.2f}%**.
Это расхождение с ASR-транскриптами MINDS-14, а не WER относительно ручного эталона.
В датасете встречаются некорректные расшифровки; оценивать по ним абсолютное качество
распознавания нельзя. Источник: [MINDS-14, Speech Transcription](https://aclanthology.org/2021.emnlp-main.591.pdf).

## Скорость и ресурсы

Текстовый мини-бенчмарк: {b["n"]} запросов из test, concurrency={b["concurrency"]},
{b["elapsed_seconds"]:.2f} с суммарно. End-to-end время измерено клиентом от отправки
до получения готового результата, включая polling каждые {b["poll_interval_ms"]} мс.
Это короткий локальный прогон, а не длительный нагрузочный тест или production SLO.
Среднее время самой классификации worker — {b["mean_processing_ms"]:.2f} мс.

Аудиооценка выполнена последовательно с уже загруженной моделью, за
{a["elapsed_seconds"]:.1f} с. Latency worker включает декодирование, ASR и классификацию,
но не ожидание в очереди. p95 — эмпирическая порядковая статистика сохранённых замеров.
Средний real-time factor {a["mean_real_time_factor"]:.3f} означает отношение времени
обработки к длительности аудио, усреднённое по записям.

Снято {len(resources)} снимков `docker stats` во время работы. Сумма памяти контейнеров
менялась от {min(totals):.0f} до {max(totals):.0f} MiB; worker максимум {worker:.0f} MiB.
Это максимум наблюдаемых снимков, не непрерывный пик. Память виртуальной машины,
Docker Engine и ОС в сумму не входит. Лимиты контейнеров и отсутствие OOM на момент
проверки записаны в `environment.json`.

## Проверенные сценарии

- 4 unit-теста: отсутствие одинаковых текстов между splits, все 14 классов в splits,
  воспроизведение сохранённых метрик, соответствие ID классов и ручная проверка чужого словаря.
- Swagger, главная страница, валидация пустого/короткого текста, inference текста и аудио.
- Битое аудио и запись длиннее 60 с завершаются ошибкой, не блокируя дальнейшую очередь.
- Все 6 встроенных аудиопримеров проходят полный API → outbox → RabbitMQ → worker → PostgreSQL путь.
- Feedback сохраняется; недопустимая тема отклоняется. Ошибки не скрыты в истории.
- Dagster сам запускает ETL по расписанию, витрина догоняет количество записей в БД.
- RabbitMQ остановлен: запрос принят в outbox. После запуска брокера запрос обработан.
- Повторная публикация завершённого ID не меняет время готового результата.
- Все 10 provisioned Grafana-панелей выполняют SQL без ошибок.
- Браузер: отправка текста, просмотр результата из истории, аналитика и график тем;
  ошибок JavaScript в просмотренной сессии нет. Снимок интерфейса: `docs/interface.jpg`.

## Файлы доказательств

| Файл | Содержимое |
|---|---|
| `../models/metadata.json` | Данные, SHA-256, splits, выбор C/порога, все метрики текстов |
| `smoke.json` | Проверки API, 6 аудиозаписей, все 20 измеренных текстовых запросов |
| `audio-evaluation.json` | 99 ID, исходные тексты/метки, распознавания, ошибки, задержки |
| `resilience.json` | Состояния запроса до и после сбоя брокера, повторная доставка |
| `grafana-check.json` | Результат выполнения запросов каждой панели |
| `resource-samples.json` | 12 исходных снимков памяти и CPU контейнеров |
| `environment.json`, `runtime.json` | Платформа, лимиты, версии runtime и INT8 support |
| `unit-tests.txt` | Результат pytest |

Повторные прогоны добавляют демонстрационные записи в БД; значения UI/Grafana могут
отличаться от конкретного снимка в отчёте. Все учебные данные публичные и атрибутированы.
"""
(ROOT / "results/VALIDATION.md").write_text(report)
print("Validation report and README updated from measured results")
