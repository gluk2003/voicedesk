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
report = f"""# Результаты VoiceDesk

9 декабря 2026 года. Apple M1, 16 ГБ RAM, Docker/Colima Linux ARM64:
{env["docker_cpus"]} CPU и {env["docker_memory_bytes"] / 2**30:.2f} GiB памяти.

{table}

## Методика

После удаления дублей MINDS-14 ru-RU разделён на 315 train, 105 validation
и 105 test. TF-IDF обучен на train. C={m["selected_C"]} выбран по validation macro-F1.
Порог {m["threshold"]:.2f} даёт на validation покрытие
{m["validation_auto_coverage"] * 100:.2f}% и accuracy {m["validation_auto_accuracy"] * 100:.2f}%
среди принятых обращений. На тестовых текстах эти значения составили
{m["test_auto_coverage"] * 100:.2f}% и {m["test_auto_accuracy"] * 100:.2f}%.

На шести демонстрационных записях tiny определил тему верно в
{tiny["intent_accuracy"] * 100:.1f}% случаев, small — в {s["audio_summary"]["intent_accuracy"] * 100:.1f}%.
После выбора small аудио проверено на остальных {a["n"]} записях.
Отказов обработки: {a["failed"]}; на ручную проверку направлено {a["review_count"]}.
В прогоне tiny порог маршрутизации был 0.10, поэтому покрытие между этими
прогонами напрямую не сравнивается. Разбиение по дикторам не контролировалось.

WER к текстам датасета — {a["wer_vs_dataset_transcripts"] * 100:.2f}%.
В MINDS-14 тексты получены Google ASR, поэтому это расхождение с автоматической
расшифровкой, а не с ручным эталоном ([статья](https://aclanthology.org/2021.emnlp-main.591.pdf)).

Текстовый прогон: {b["n"]} запросов, concurrency {b["concurrency"]},
общая длительность {b["elapsed_seconds"]:.2f} с. End-to-end время включает
polling каждые {b["poll_interval_ms"]} мс. Сам классификатор в среднем занимал
{b["mean_processing_ms"]:.2f} мс.

Аудио обрабатывалось последовательно с загруженной моделью за {a["elapsed_seconds"]:.1f} с.
Время worker включает декодирование, ASR и классификацию, но не очередь.
Память измерена {len(resources)} снимками docker stats: {min(totals):.0f}–{max(totals):.0f} MiB
для контейнеров, до {worker:.0f} MiB для worker. Расходы VM и Docker Engine не учтены.
Это короткие локальные замеры на одном банковском датасете.

## Проверки

Прошли четыре unit-теста, обработка текста и аудио, валидация неверных файлов,
сохранение обратной связи и ETL по расписанию. После остановки RabbitMQ запрос
остался в outbox и был обработан после восстановления брокера. Повторная доставка
завершённого ID не изменила результат. Все 10 панелей Grafana выполнили запросы.

## Измерения

| Файл | Содержимое |
|---|---|
| [metadata.json](../models/metadata.json) | Параметры и метрики классификатора |
| [smoke.json](smoke.json) | API, 6 аудиопримеров, 20 текстовых запросов |
| [audio-evaluation.json](audio-evaluation.json) | Ответы и задержки на 99 аудиозаписях |
| [resilience.json](resilience.json) | Восстановление после сбоя брокера |
| [grafana-check.json](grafana-check.json) | Запросы панелей Grafana |
| [resource-samples.json](resource-samples.json) | Снимки CPU и памяти |
| [environment.json](environment.json) | Платформа и лимиты контейнеров |
| [unit-tests.txt](unit-tests.txt) | Результат pytest |
"""
(ROOT / "results/VALIDATION.md").write_text(report)
print("Validation report and README updated from measured results")
