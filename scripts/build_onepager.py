"""Render the one-page project brief from measured results (ReportLab)."""

import json
from pathlib import Path
import argparse
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--font-dir", default="/System/Library/Fonts/Supplemental")
args = p.parse_args()
f = Path(args.font_dir)
# On Linux pass a directory with DejaVuSans.ttf and DejaVuSans-Bold.ttf.
regular = f / "Arial.ttf" if (f / "Arial.ttf").exists() else f / "DejaVuSans.ttf"
bold = (
    f / "Arial Bold.ttf"
    if (f / "Arial Bold.ttf").exists()
    else f / "DejaVuSans-Bold.ttf"
)
pdfmetrics.registerFont(TTFont("Body", str(regular)))
pdfmetrics.registerFont(TTFont("Bold", str(bold)))
m = json.loads((ROOT / "models/metadata.json").read_text())
s = json.loads((ROOT / "results/smoke.json").read_text())
W, H = 595.28, 841.89
c = canvas.Canvas(str(ROOT / "docs/one-pager.pdf"), pagesize=(W, H))
c.setTitle("VoiceDesk — маршрутизация голосовых обращений")
c.setAuthor("VoiceDesk")
ink = HexColor("#233933")
green = HexColor("#29644e")
gray = HexColor("#68766b")
line = HexColor("#dce4d8")
paper = HexColor("#f8f9f5")
c.setFillColor(paper)
c.rect(0, 0, W, H, fill=1, stroke=0)


def text(x, y, value, size=10, font="Body", color=ink):
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawString(x, y, value)


def para(x, y, value, width=507, size=10, leading=15, color=ink, font="Body"):
    lines = simpleSplit(value, font, size, width)
    for v in lines:
        text(x, y, v, size, font, color)
        y -= leading
    return y


def rule(y):
    c.setStrokeColor(line)
    c.line(44, y, W - 44, y)


def section(y, number, title):
    text(44, y, number, 9, "Bold", green)
    text(70, y, title, 13, "Bold")
    return y - 23


text(44, 799, "VOICE → TEXT → INTENT", 9, "Bold", green)
text(44, 754, "VoiceDesk", 39, "Bold")
text(45, 728, "Маршрутизация голосовых обращений в поддержку", 13, "Body", gray)
rule(710)
y = section(685, "01", "Проблема и решение")
y = para(
    44,
    y,
    "Оператор тратит время на первичную сортировку обращений. VoiceDesk распознаёт короткую запись на русском, предлагает одну из 14 банковских тем и отправляет неуверенные случаи на ручную проверку.",
)
y = para(
    44,
    y - 5,
    "Ценность: меньше ручной сортировки и переводов между отделами. Это бизнес-гипотеза; экономический эффект в реальной поддержке не измерялся.",
    size=9,
    leading=13,
    color=gray,
)
y = section(y - 25, "02", "Работающий сервис")
for title, detail in [
    ("Пользователь", "Загрузка аудио или текста → статус → расшифровка и тема."),
    ("Оператор", "История, фильтры, исправление темы, аналитика обращений."),
    ("Система", "FastAPI → PostgreSQL outbox → RabbitMQ → ML worker → PostgreSQL."),
]:
    text(44, y, title, 9, "Bold", green)
    y = para(126, y, detail, width=425, size=9, leading=14) - 9

y = para(
    44,
    y,
    "Dagster каждую минуту строит почасовую витрину. Grafana показывает ошибки, время обработки, ручную проверку и качество по оценкам операторов. Доставка переживает сбой брокера; повторный ID не создаёт новый результат.",
    size=9,
    leading=14,
)
y = section(y - 25, "03", "Данные и компактные модели")
y = para(
    44,
    y,
    "MINDS-14 ru-RU (PolyAI, CC BY 4.0): 539 исходных записей, 525 уникальных текстов. Train / validation / test: 315 / 105 / 105. TF-IDF + Logistic Regression; готовый Whisper small INT8 на CPU, без дообучения ASR.",
    size=9,
    leading=14,
)
y -= 13
# Three equal metric columns with deliberately distinct denominators.
a = json.loads((ROOT / "results/audio-evaluation.json").read_text())["summary"]
b = s["text_benchmark"]
metrics = [
    (f"{m['test_accuracy'] * 100:.1f}%", "Accuracy тем", "105 текстов датасета"),
    (f"{a['accuracy'] * 100:.1f}%", "Аудио → тема", f"{a['n']} тестовых записей"),
    (
        f"{b['throughput_requests_s']:.1f} req/s",
        "Текстовый API",
        "20 запросов, concurrency 4",
    ),
]
for x, (value, label, denom) in zip([44, 219, 394], metrics):
    text(x, y, value, 23, "Bold", green)
    text(x, y - 19, label, 9, "Bold")
    text(x, y - 34, denom, 8, "Body", gray)
y -= 57
y = para(
    44,
    y,
    f"Macro-F1 текстов: {m['test_macro_f1']:.3f}. WER к текстам датасета: {a['wer_vs_dataset_transcripts'] * 100:.1f}%. Тексты датасета получены ASR. Оценка ограничена банковским датасетом. Оценки уверенности не калиброваны; ошибки ASR влияют на маршрутизацию.",
    size=8.5,
    leading=12,
    color=gray,
)
y = section(y - 24, "04", "Запуск и воспроизводимость")
y = para(44, y, "docker compose up --build -d", size=12, font="Bold", leading=17)
y = para(
    44,
    y - 3,
    "MacBook Air M1, 16 ГБ RAM; Docker 4 CPU / 8 ГБ. GPU и API-ключи не нужны. Модели и данные закреплены по revision; исходные измерения, тесты и сценарий восстановления включены в репозиторий.",
    size=9,
    leading=14,
)
rule(66)
text(44, 46, "github.com/gluk2003/voicedesk", 10, "Bold", green)
c.linkURL("https://github.com/gluk2003/voicedesk", (44, 42, 300, 57), relative=0)
text(
    44,
    30,
    "Финальный проект · Проектирование систем машинного обучения · 09.12.2026",
    8,
    "Body",
    gray,
)
if y < 80:
    raise RuntimeError(f"Content reaches footer: y={y}")
c.save()
print(f"Created one-page PDF; content bottom={y:.1f}")
