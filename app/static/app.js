const $ = (id) => document.getElementById(id);
const labels = [
  "abroad",
  "address",
  "app_error",
  "atm_limit",
  "balance",
  "business_loan",
  "card_issues",
  "cash_deposit",
  "direct_debit",
  "freeze",
  "high_value_payment",
  "joint_account",
  "latest_transactions",
  "pay_bill",
];
const names = [
  "Оплата за границей",
  "Изменение адреса",
  "Ошибка приложения",
  "Лимит банкомата",
  "Баланс",
  "Кредит для бизнеса",
  "Проблемы с картой",
  "Внесение наличных",
  "Автоплатёж",
  "Блокировка карты",
  "Крупный перевод",
  "Совместный счёт",
  "Последние операции",
  "Оплата счёта",
];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const pct = (x) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);
const ms = (x) =>
  x == null
    ? "—"
    : x > 1000
      ? `${(x / 1000).toFixed(2)} с`
      : `${Math.round(x)} мс`;
const date = (x) =>
  new Date(x).toLocaleString("ru-RU", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
let current = null,
  sampleAudio = null,
  latest = [],
  model = null;
function notice(text) {
  $("notice").hidden = !text;
  $("notice").textContent = text || "";
}
async function api(path, options) {
  const r = await fetch(path, options);
  if (!r.ok) {
    let d;
    try {
      d = await r.json();
    } catch {}
    throw new Error(
      typeof d?.detail === "string" ? d.detail : `Ошибка запроса (${r.status})`,
    );
  }
  return r.json();
}
function route(r) {
  if (r.status === "failed") return "Ошибка";
  if (r.status === "queued") return "В очереди";
  if (r.status === "processing") return "В работе";
  return r.needs_review ? "Ручная проверка" : "Предложен маршрут";
}
function badge(r) {
  return `<span class="badge ${r.status === "failed" ? "error" : r.status === "done" ? (r.needs_review ? "review" : "good") : ""}">${route(r)}</span>`;
}
async function accepted(promise, audio = null) {
  notice("");
  sampleAudio = audio;
  const r = await promise;
  current = r.id;
  await refreshResult();
  await refreshHistory();
}
$("text-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await accepted(
      api("/api/requests/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: $("text").value }),
      }),
    );
  } catch (e) {
    notice(e.message);
  }
};
$("audio-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = $("audio").files[0];
  if (!f) return;
  if (f.size > 10 * 1024 * 1024) {
    notice("Файл должен быть не больше 10 МБ");
    return;
  }
  const data = new FormData();
  data.append("file", f);
  try {
    await accepted(api("/api/requests/audio", { method: "POST", body: data }));
  } catch (e) {
    notice(e.message);
  }
};
$("audio").onchange = () => {
  $("file-name").textContent =
    $("audio").files[0]?.name || "Выбрать аудиозапись";
};
for (const type of ["text", "audio"])
  $(type + "-tab").onclick = () => {
    for (const t of ["text", "audio"]) {
      $(t + "-form").hidden = t !== type;
      $(t + "-tab").classList.toggle("selected", t === type);
    }
  };
async function refreshResult() {
  if (!current) return;
  const r = await api("/api/requests/" + current);
  $("result-status").outerHTML = badge(r).replace(
    "<span ",
    '<span id="result-status" ',
  );
  const body = $("result-body");
  if (r.status === "queued" || r.status === "processing") {
    body.innerHTML = `<div class="empty"><span class="empty-icon">⌁</span><h3>${r.status === "queued" ? "Обращение в очереди" : "Обрабатываем обращение"}</h3><p>Результат обновится автоматически.<br>Первое распознавание включает загрузку модели в память.</p></div>`;
    return;
  }
  if (r.status === "failed") {
    body.innerHTML = `<div class="empty"><h3>Не удалось обработать</h3><p>${esc(r.error)}</p></div>`;
    return;
  }
  body.innerHTML = `${sampleAudio ? `<audio controls src="${esc(sampleAudio)}"></audio>` : ""}<div class="eyebrow">${r.kind === "audio" ? "РАСШИФРОВКА" : "ТЕКСТ ОБРАЩЕНИЯ"}</div><p class="transcript">${esc(r.transcript)}</p><div class="route"><div><p>Предложенная тема</p><strong>${esc(r.intent_name)}</strong></div><div class="confidence"><p>Оценка модели</p><strong>${pct(r.confidence)}</strong></div></div><div class="review-note">${r.needs_review ? "Низкая уверенность. Оператору нужно проверить тему обращения." : "Тема выбрана автоматически. Оператор может подтвердить или исправить её ниже."}</div><p class="fine-print">Время модели: ${ms(r.latency_ms)}${r.audio_seconds ? " · аудио " + r.audio_seconds.toFixed(1) + " с" : ""}. Оценка уверенности не является гарантией правильного ответа.</p><div class="feedback"><select id="feedback-intent" aria-label="Правильная тема">${labels.map((l, i) => `<option value="${l}" ${l === (r.feedback_intent || r.intent) ? "selected" : ""}>${names[i]}</option>`).join("")}</select><button class="subtle" id="feedback-send">${r.feedback_intent ? "Обновить оценку" : "Подтвердить тему"}</button></div><p id="feedback-note" class="muted">${r.feedback_intent ? "Оценка оператора сохранена." : "Укажите правильную тему для оценки качества."}</p>`;
  $("feedback-send").onclick = async () => {
    try {
      await api(`/api/requests/${r.id}/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ intent: $("feedback-intent").value }),
      });
      $("feedback-note").textContent = "Оценка оператора сохранена.";
      await refreshAnalytics();
    } catch (e) {
      notice(e.message);
    }
  };
}
async function refreshHistory() {
  const q = new URLSearchParams({ limit: 30 });
  if ($("status-filter").value) q.set("status", $("status-filter").value);
  if ($("intent-filter").value) q.set("intent", $("intent-filter").value);
  latest = await api("/api/requests?" + q);
  $("history-count").textContent = `Последние ${latest.length}`;
  $("history-body").innerHTML = latest.length
    ? latest
        .map(
          (r) =>
            `<tr data-id="${r.id}" tabindex="0"><td>${date(r.created_at)}</td><td title="${esc(r.transcript || r.input_text || "Аудиозапись")}">${esc(r.transcript || r.input_text || "Аудиозапись")}</td><td>${esc(r.intent_name || "—")}</td><td>${badge(r)}</td><td>${ms(r.latency_ms)}</td></tr>`,
        )
        .join("")
    : '<tr><td colspan="5" class="muted">Пока нет обращений. Отправьте первое выше.</td></tr>';
  for (const row of $("history-body").querySelectorAll("[data-id]")) {
    const open = async () => {
      current = row.dataset.id;
      sampleAudio = null;
      await refreshResult();
      $("result-body").scrollIntoView({ behavior: "smooth", block: "center" });
    };
    row.onclick = open;
    row.onkeydown = (e) => {
      if (e.key === "Enter") open();
    };
  }
}
async function refreshAnalytics() {
  const a = await api("/api/analytics"),
    s = a.summary;
  const stats = [
    ["Всего обращений", s.total],
    ["Обработано", s.completed],
    ["На ручную проверку", s.review],
    ["Среднее время модели", ms(s.avg_latency_ms)],
  ];
  $("stats").innerHTML = stats
    .map(
      ([l, v]) =>
        `<div class="stat"><span>${l}</span><strong>${v}</strong></div>`,
    )
    .join("");
  const max = Math.max(1, ...a.by_intent.map((x) => x.count));
  $("bars").innerHTML = a.by_intent.length
    ? a.by_intent
        .map(
          (x) =>
            `<div class="bar-row"><span>${esc(x.intent_name)}</span><div class="bar-track"><div class="bar-fill" style="width:${(100 * x.count) / max}%"></div></div><span>${x.count}</span></div>`,
        )
        .join("")
    : '<p class="fine-print">Распределение появится после первых обращений.</p>';
  $("quality").innerHTML =
    `<div class="quality-item"><span>Accuracy на тестовых текстах · ${model?.test_total || "—"} примеров</span><strong>${pct(model?.test_accuracy)}</strong></div><div class="quality-item"><span>Macro-F1 на тестовых текстах</span><strong>${model?.test_macro_f1?.toFixed(3) || "—"}</strong></div><div class="quality-item"><span>Accuracy по оценкам операторов · оценок: ${s.feedback_count}</span><strong>${pct(s.feedback_accuracy)}</strong></div><p class="fine-print">Тестовая метрика измеряет классификацию готовых расшифровок. Ошибки распознавания аудио могут снижать качество всего сценария. Оценки операторов отражают только размеченные ими обращения.</p><p class="fine-print">В очереди и обработке: ${s.pending} · Ошибки: ${s.failed}</p>`;
  $("etl-time").textContent = a.etl
    ? "Обновлено " + date(a.etl.completed_at)
    : "Первое обновление в течение минуты";
  $("hourly").innerHTML = a.hourly.length
    ? a.hourly
        .map(
          (r) =>
            `<tr><td>${date(r.hour)}</td><td>${r.total}</td><td>${r.completed}</td><td>${r.review}</td><td>${r.failed}</td><td>${ms(r.p95_latency_ms)}</td></tr>`,
        )
        .join("")
    : '<tr><td colspan="6" class="muted">Витрина обновляется каждую минуту.</td></tr>';
}
for (const nav of document.querySelectorAll("[data-view]"))
  nav.onclick = async () => {
    for (const b of document.querySelectorAll("[data-view]"))
      b.classList.toggle("active", b === nav);
    $("inbox-view").hidden = nav.dataset.view !== "inbox";
    $("analytics-view").hidden = nav.dataset.view !== "analytics";
    if (nav.dataset.view === "analytics")
      try {
        await refreshAnalytics();
      } catch (e) {
        notice(e.message);
      }
  };
$("refresh").onclick = () => refreshHistory().catch((e) => notice(e.message));
$("status-filter").onchange = $("refresh").onclick;
$("intent-filter").onchange = $("refresh").onclick;
(async () => {
  try {
    model = await api("/api/model");
    const samples = await api("/api/samples");
    $("samples").innerHTML = samples
      .slice(0, 3)
      .map(
        (s) =>
          `<button class="sample" data-sample="${s.id}" title="${esc(s.text)}">▷ ${s.id}. ${esc(s.name)}</button>`,
      )
      .join("");
    for (const b of $("samples").querySelectorAll("button"))
      b.onclick = async () => {
        try {
          await accepted(
            api("/api/samples/" + b.dataset.sample, { method: "POST" }),
            "/api/samples/" + b.dataset.sample + "/audio",
          );
        } catch (e) {
          notice(e.message);
        }
      };
    labels.forEach((l, i) => $("intent-filter").add(new Option(names[i], l)));
    await refreshHistory();
    await refreshAnalytics();
  } catch (e) {
    notice(e.message);
  }
})();
let polling = false;
setInterval(async () => {
  if (polling || document.hidden) return;
  polling = true;
  try {
    if (current) {
      const row = latest.find((x) => x.id === current);
      if (!row || !["done", "failed"].includes(row.status))
        await refreshResult();
    }
    await refreshHistory();
    if (!$("analytics-view").hidden) await refreshAnalytics();
  } catch (e) {
    notice("Нет связи с сервисом. Проверьте, что он запущен.");
  } finally {
    polling = false;
  }
}, 2000);
