"use strict";

const $ = (id) => document.getElementById(id);

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// Markdown بسیار ساده: **پررنگ**، فهرست‌ها و سرتیترها؛ همه چیز اول escape می‌شود.
function renderMarkdown(text) {
  const lines = escapeHtml(text).split("\n");
  let html = "", inList = false;
  for (let line of lines) {
    line = line.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "$1");
    const item = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (item) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${item[1]}</li>`;
      continue;
    }
    if (inList) { html += "</ul>"; inList = false; }
    const head = line.match(/^#{1,4}\s+(.*)$/);
    if (head) html += `<h4>${head[1]}</h4>`;
    else if (line.trim()) html += `<p>${line}</p>`;
  }
  if (inList) html += "</ul>";
  return html;
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data = null;
  try { data = await response.json(); } catch { /* بدنهٔ غیر JSON */ }
  if (!response.ok) {
    const detail = data && data.detail;
    const message = Array.isArray(detail) ? detail.map((d) => d.msg).join("؛ ") : detail;
    throw new Error(message || `خطای سرور (${response.status})`);
  }
  return data;
}

function showError(message) {
  $("error").textContent = message;
  $("error").classList.toggle("hidden", !message);
}

function busy(button, on, label) {
  button.disabled = on;
  if (on) { button.dataset.label = button.textContent; button.textContent = label; }
  else if (button.dataset.label) button.textContent = button.dataset.label;
}

async function refreshStatus() {
  try {
    const h = await api("/health");
    const s = $("status");
    s.className = "status " + (h.ollama_available ? "ok" : "down");
    s.textContent = h.ollama_available
      ? `Ollama فعال — مدل پاسخ: ${h.model}` + (h.embedding_model ? ` | embedding: ${h.embedding_model}` : "")
      : "Ollama در دسترس نیست؛ جست‌وجو کار می‌کند ولی پاسخ مدل تولید نمی‌شود (ollama serve را اجرا کنید).";
    if (h.document_loaded) { showDocInfo(h.document); loadAnalysis(); }
  } catch (e) {
    $("status").className = "status down";
    $("status").textContent = "سرور در دسترس نیست.";
  }
}

function showDocInfo(info) {
  const parts = [];
  if (info.pdf) parts.push(`PDF: ${info.pdf} (${info.page_count} صفحه)`);
  if (info.excel) parts.push(`Excel: ${info.excel} (${info.table_count} جدول)`);
  parts.push(`${info.chunk_count} قطعهٔ قابل جست‌وجو`);
  parts.push(info.semantic_search ? "جست‌وجوی ترکیبی (واژه‌ای + معنایی)" : "فقط جست‌وجوی واژه‌ای");
  let html = "✔ " + escapeHtml(parts.join(" | "));
  for (const w of info.warnings || []) html += `<div class="warn">${escapeHtml(w)}</div>`;
  $("doc-info").innerHTML = html;
}

const GRADE = { "قوت": "قوت", "ضعف": "ضعف", "خنثی": "متوسط" };

async function loadAnalysis() {
  let data;
  try { data = await api("/analysis"); } catch { return; }
  const card = $("analysis-card");
  const a = data.analysis;
  const audit = data.audit;
  if (!a && !audit) { card.classList.add("hidden"); return; }
  card.classList.remove("hidden");

  let auditHtml = "";
  if (a && a.period) auditHtml += `دورهٔ مالی: <b>${escapeHtml(a.period)}</b> در مقایسه با ${escapeHtml(a.previous_period || "—")} — مبالغ به میلیون ریال. `;
  if (audit && audit.opinion) auditHtml += `نوع اظهارنظر حسابرس (تشخیص خودکار از متن): <b>${escapeHtml(audit.opinion.type)}</b> (صفحه ${audit.opinion.page}).`;
  $("audit").innerHTML = auditHtml || "اطلاعات دوره یا نظر حسابرس در دسترس نیست.";

  const list = (id, items) => {
    $(id).innerHTML = items.length ? items.map((t) => `<li>${escapeHtml(t)}</li>`).join("") : "<li class='muted'>موردی نیست</li>";
  };
  list("strengths", data.summary.strengths);
  list("weaknesses", data.summary.weaknesses);

  const indicators = a ? a.indicators : [];
  $("indicators").querySelector("tbody").innerHTML = indicators.map((i) => `
    <tr><td>${escapeHtml(i.name)}${i.note ? `<div class="muted">${escapeHtml(i.note)}</div>` : ""}</td>
    <td class="num">${escapeHtml(i.display)}</td>
    <td>${i.assessment ? `<span class="tag ${i.assessment}">${GRADE[i.assessment]}</span>` : "—"}</td>
    <td>${escapeHtml(i.formula)}</td><td>${escapeHtml(i.source)}</td></tr>`).join("");
  const fmt = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("en-US"));
  $("items").querySelector("tbody").innerHTML = Object.values(a ? a.items : {}).map((i) => `
    <tr><td>${escapeHtml(i.name)}</td><td class="num">${fmt(i.current)}</td><td class="num">${fmt(i.previous)}</td>
    <td>${escapeHtml(i.source)}</td></tr>`).join("");
  $("analysis-disclaimer").textContent = data.disclaimer;
}

async function afterLoad(info) {
  showDocInfo(info);
  $("answer-box").classList.add("hidden");
  await loadAnalysis();
}

$("upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showError("");
  const pdf = $("pdf").files[0], excel = $("excel").files[0];
  if (!pdf && !excel) { showError("یک فایل PDF یا Excel انتخاب کنید."); return; }
  const form = new FormData();
  if (pdf) form.append("file", pdf);
  if (excel) form.append("tables", excel);
  const button = $("upload-btn");
  busy(button, true, "در حال پردازش… (بار اول ممکن است یک دقیقه طول بکشد)");
  try { await afterLoad(await api("/documents", { method: "POST", body: form })); }
  catch (e) { showError(e.message); }
  finally { busy(button, false); }
});

$("sample-btn").addEventListener("click", async () => {
  showError("");
  const button = $("sample-btn");
  busy(button, true, "در حال پردازش گزارش نمونه…");
  try { await afterLoad(await api("/documents/sample", { method: "POST" })); }
  catch (e) { showError(e.message); }
  finally { busy(button, false); }
});

$("examples").addEventListener("click", (event) => {
  if (event.target.tagName === "BUTTON") {
    $("question").value = event.target.textContent;
    $("question").focus();
  }
});

$("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showError("");
  const question = $("question").value.trim();
  if (!question) { showError("سؤال را بنویسید."); return; }
  const button = $("ask-btn");
  busy(button, true, "در حال تولید پاسخ…");
  try {
    const data = await api("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, top_k: Number($("top-k").value) || 5 }),
    });
    $("answer-box").classList.remove("hidden");
    $("answer").innerHTML = renderMarkdown(data.answer);
    const warn = $("answer-warn");
    if (data.unverified_numbers && data.unverified_numbers.length) {
      warn.textContent = "هشدار: این اعداد در شواهد یا شاخص‌ها پیدا نشدند؛ با گزارش اصلی تطبیق دهید: " + data.unverified_numbers.join("، ");
      warn.classList.remove("hidden");
    } else warn.classList.add("hidden");
    $("answer-disclaimer").textContent = data.disclaimer || "";
    $("answer-disclaimer").classList.toggle("hidden", !data.disclaimer);
    $("usage").textContent = data.usage
      ? `مدل: ${data.usage.model} | زمان: ${data.usage.latency_seconds} ثانیه | توکن ورودی: ${data.usage.prompt_tokens ?? "—"} | توکن خروجی: ${data.usage.completion_tokens ?? "—"}`
      : "";
    $("evidence").innerHTML = data.evidence.length
      ? data.evidence.map((e, i) => `<li><div class="cite">[شاهد ${i + 1}] ${escapeHtml(e.citation)}</div><pre>${escapeHtml(e.text)}</pre></li>`).join("")
      : "<li class='muted'>شاهد متنی مرتبطی پیدا نشد (پاسخ فقط بر اساس شاخص‌های محاسبه‌شده است، اگر موجود باشد).</li>";
  } catch (e) { showError(e.message); }
  finally { busy(button, false); }
});

refreshStatus();
