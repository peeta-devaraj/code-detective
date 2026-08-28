// Detective Board. Single file, vanilla JS, no build step (section 11).

const state = {
  run: null,
  currentRepoSlug: null,
};

const $ = (sel) => document.querySelector(sel);

async function api(path, opts) {
  const resp = await fetch(path, opts);
  if (!resp.ok && resp.status !== 200) {
    let detail = resp.statusText;
    try {
      detail = (await resp.json()).detail || detail;
    } catch (_) {}
    const err = new Error(detail);
    err.status = resp.status;
    throw err;
  }
  return resp.json();
}

async function refreshHealth() {
  const badge = $("#backend-badge");
  try {
    const h = await api("/api/health");
    if (h.backend === "hosted") {
      badge.textContent = "Hosted API in use";
      badge.className = "text-xs px-2 py-1 rounded-full bg-amber-700 text-amber-100";
    } else if (h.model_ready) {
      badge.textContent = "Local, offline";
      badge.className = "text-xs px-2 py-1 rounded-full bg-emerald-800 text-emerald-100";
    } else {
      badge.textContent = "Local model not ready";
      badge.className = "text-xs px-2 py-1 rounded-full bg-red-800 text-red-100";
    }
  } catch (e) {
    badge.textContent = "Backend unreachable";
    badge.className = "text-xs px-2 py-1 rounded-full bg-red-800 text-red-100";
  }
}

async function loadRepos() {
  const repos = await api("/api/repos");
  const sel = $("#repo-select");
  sel.innerHTML = repos.map((r) => `<option value="${r.slug}">${r.name}</option>`).join("");
  if (repos.length) {
    state.currentRepoSlug = repos[0].slug;
    await loadCases(repos[0].slug);
  }
}

async function loadCases(slug) {
  const cases = await api(`/api/repos/${slug}/cases`);
  const sel = $("#case-select");
  sel.innerHTML = cases.map((c) => `<option value="${c.case_id}">${c.title}</option>`).join("");
}

function setLoading(stageText) {
  $("#diff-content").innerHTML = `<div class="state-panel">Reviewing…<br><span class="text-xs">${stageText}</span></div>`;
  $("#evidence-list").innerHTML = "";
  $("#case-list").innerHTML = "";
}

function renderError(code, message) {
  const help = {
    MODEL_UNAVAILABLE: "Start the local model with: OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve",
    SCHEMA_INVALID: "The model did not return valid analysis after two attempts.",
    DIFF_PARSE_FAILED: "Could not parse this as a unified diff.",
    TIMEOUT: "The model call exceeded the timeout.",
    INPUT_TOO_LARGE: "Input exceeds the configured size limits.",
  };
  $("#diff-content").innerHTML = `
    <div class="state-panel error">
      <div class="font-semibold">${code}</div>
      <div class="text-sm mt-1">${message || ""}</div>
      <div class="text-xs mt-2 text-slate-400">${help[code] || ""}</div>
      <button id="retry-btn" class="mt-3 bg-slate-700 hover:bg-slate-600 text-sm px-3 py-1 rounded">Retry</button>
    </div>`;
  $("#evidence-list").innerHTML = "";
  $("#case-list").innerHTML = "";
}

function severityBadge(sev) {
  return `<span class="badge ${sev}">${sev}</span>`;
}

function renderEvidence(run) {
  const list = $("#evidence-list");
  const rules = run.retrieval.rules || [];
  const findings = (run.findings || []).flatMap((f) => f.findings.filter((x) => x.in_diff));
  const items = [];
  rules.forEach((r) => {
    items.push(`<div class="evidence-card" data-evidence-id="rule-${r.rule_id}" data-kind="rule" data-ref="${r.rule_id}">
      <div class="font-semibold text-indigo-300">${r.rule_id}</div>
      <div class="text-xs text-slate-400">${r.match_reason}</div>
    </div>`);
  });
  findings.forEach((f, i) => {
    items.push(`<div class="evidence-card" data-evidence-id="finding-${i}" data-kind="finding">
      <div class="font-semibold text-amber-300">${f.tool} ${f.code}</div>
      <div class="text-xs text-slate-400">line ${f.line}: ${f.message}</div>
    </div>`);
  });
  list.innerHTML = items.join("") || `<div class="text-xs text-slate-500">No rules or static findings retrieved.</div>`;
}

function renderDiff(run) {
  const container = $("#diff-content");
  const fileDiff = run.diff.files.find((f) => f.change_type !== "skipped_non_python") || run.diff.files[0];
  if (!fileDiff) {
    container.innerHTML = `<div class="state-panel">No file content to show.</div>`;
    return;
  }
  const parseErrorFinding = (run.findings || [])
    .flatMap((f) => f.findings)
    .find((f) => f.tool === "syntax");
  const flaggedLines = new Set((run.issues || []).map((i) => i.issue.line));
  const addedLines = new Set(fileDiff.added_lines);
  const lines = (fileDiff.after_code || "").split("\n");

  const rows = lines
    .map((text, idx) => {
      const lineno = idx + 1;
      const classes = ["code-line"];
      if (addedLines.has(lineno)) classes.push("added");
      if (flaggedLines.has(lineno)) classes.push("flagged");
      const escaped = text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
      return `<div class="${classes.join(" ")}" data-line="${lineno}"><span class="gutter">${lineno}</span>${escaped}</div>`;
    })
    .join("");

  let banner = "";
  if (parseErrorFinding) {
    banner = `<div class="state-panel error mb-3">SYNTAX_ERROR_IN_RESULT<br><span class="text-xs">${parseErrorFinding.message} (line ${parseErrorFinding.line})</span></div>`;
  }

  container.innerHTML = `${banner}<div class="text-xs text-slate-500 mb-2">${fileDiff.path}${fileDiff.enclosing_symbol ? " · " + fileDiff.enclosing_symbol : ""}</div><div id="code-block">${rows}</div>`;
}

function renderIssueCard(vi, index) {
  const issue = vi.issue;
  const flagsHtml = (vi.flags || []).map((f) => `<span class="badge flag">${f}</span>`).join("");
  return `<div class="case-card" data-issue-index="${index}" data-line="${issue.line}" data-ref="${issue.citation.reference}">
    <div class="flex items-center justify-between">
      <span class="font-semibold">${issue.type}</span>
      ${severityBadge(issue.severity)}
    </div>
    <div class="text-xs text-slate-400 mt-1">line ${issue.line}${flagsHtml}</div>
    <div class="mt-2">${issue.description}</div>
    <div class="mt-2 text-xs bg-slate-950 border border-slate-800 rounded p-2">
      <span class="text-indigo-300">${issue.citation.reference}</span>: "${issue.citation.quote}"
    </div>
    ${issue.suggested_patch ? `<pre class="mt-2 text-xs bg-slate-950 border border-slate-800 rounded p-2 overflow-x-auto">${issue.suggested_patch}</pre>` : ""}
    ${issue.suggested_test ? `<pre class="mt-2 text-xs bg-slate-950 border border-slate-800 rounded p-2 overflow-x-auto">${issue.suggested_test}</pre>` : ""}
    <div class="mt-2 flex gap-2">
      <button class="accept-btn bg-emerald-700 hover:bg-emerald-600 text-xs px-2 py-1 rounded" data-index="${index}">Accept</button>
      <button class="reject-btn bg-red-800 hover:bg-red-700 text-xs px-2 py-1 rounded" data-index="${index}">Reject</button>
    </div>
  </div>`;
}

function renderCases(run) {
  const list = $("#case-list");

  if (run.status === "error") {
    renderError(run.error.code, run.error.message);
    return;
  }

  const hasRejectedOnly = run.issues.length === 0 && run.rejected_issues.length > 0;

  if (run.issues.length === 0 && !hasRejectedOnly) {
    list.innerHTML = `<div class="state-panel success">No rule violations found in the changed lines.<br>
      <span class="text-xs">${run.retrieval.rules.length} rule(s) considered, ${
      (run.findings || []).reduce((n, f) => n + f.findings.length, 0)
    } static finding(s) reviewed.</span></div>`;
    return;
  }

  let html = run.issues.map((vi, i) => renderIssueCard(vi, i)).join("");

  if (hasRejectedOnly) {
    html = `<div class="state-panel">Findings were suppressed because they could not be verified against a rule or existing code.</div>` + html;
  }

  if (run.rejected_issues.length > 0) {
    html += `<div class="mt-4 text-xs text-slate-500">
      ${run.rejected_issues.length} finding(s) suppressed by the citation validator:
      <ul class="list-disc ml-4 mt-1">
        ${run.rejected_issues.map((r) => `<li>line ${r.issue.line}: ${r.reason}</li>`).join("")}
      </ul>
    </div>`;
  }

  list.innerHTML = html;
}

function wireCardInteractions() {
  document.querySelectorAll(".case-card").forEach((card) => {
    card.addEventListener("mouseenter", () => highlightConnection(card));
    card.addEventListener("mouseleave", clearConnection);
  });
  document.querySelectorAll(".accept-btn").forEach((btn) =>
    btn.addEventListener("click", (e) => submitFeedback(e.target.dataset.index, "accept"))
  );
  document.querySelectorAll(".reject-btn").forEach((btn) =>
    btn.addEventListener("click", (e) => submitFeedback(e.target.dataset.index, "reject"))
  );
}

async function submitFeedback(issueIndex, verdict) {
  if (!state.run) return;
  await api("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ run_id: state.run.run_id, issue_index: Number(issueIndex), verdict }),
  });
  const card = document.querySelector(`.case-card[data-issue-index="${issueIndex}"]`);
  if (card) {
    card.classList.add("opacity-50");
    const label = document.createElement("div");
    label.className = "text-xs mt-2 text-slate-400";
    label.textContent = verdict === "accept" ? "Accepted" : "Rejected";
    card.appendChild(label);
  }
}

function clearConnection() {
  $("#connector-overlay").innerHTML = "";
  document.querySelectorAll(".evidence-card.active, .case-card.active, .code-line.flagged-hover").forEach((el) => {
    el.classList.remove("active", "flagged-hover");
  });
}

function highlightConnection(card) {
  clearConnection();
  card.classList.add("active");
  const line = card.dataset.line;
  const ref = card.dataset.ref;
  const lineEl = document.querySelector(`.code-line[data-line="${line}"]`);
  const evidenceEl = document.querySelector(`.evidence-card[data-ref="${ref}"]`);
  if (!lineEl) return;
  lineEl.scrollIntoView({ block: "nearest" });
  if (evidenceEl) evidenceEl.classList.add("active");

  const overlay = $("#connector-overlay");
  const boardRect = $("#board").getBoundingClientRect();
  const from = (evidenceEl || card).getBoundingClientRect();
  const to = lineEl.getBoundingClientRect();
  const x1 = from.right - boardRect.left;
  const y1 = from.top + from.height / 2 - boardRect.top;
  const x2 = to.left - boardRect.left;
  const y2 = to.top + to.height / 2 - boardRect.top;
  const midX = (x1 + x2) / 2;
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`);
  overlay.appendChild(path);
}

function render(run) {
  state.run = run;
  renderEvidence(run);
  renderDiff(run);
  renderCases(run);
  wireCardInteractions();
  $("#replay-btn").classList.toggle("hidden", run.mode !== "seeded");
}

async function runSeededCase() {
  const repoSlug = $("#repo-select").value;
  const caseId = $("#case-select").value;
  setLoading("running static analysis…");
  try {
    const run = await api("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "seeded", repo_slug: repoSlug, case_id: caseId }),
    });
    render(run);
  } catch (e) {
    renderError("MODEL_UNAVAILABLE", e.message);
  }
}

async function runReplay() {
  if (!state.run) return;
  setLoading("replaying fixed diff…");
  try {
    const run = await api(`/api/review/${state.run.run_id}/replay`, { method: "POST" });
    render(run);
  } catch (e) {
    renderError("MODEL_UNAVAILABLE", e.message);
  }
}

async function runChallenge() {
  const text = $("#challenge-input").value;
  setLoading("reviewing pasted input…");
  try {
    const run = await api("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "pasted", diff_text: text }),
    });
    render(run);
  } catch (e) {
    if (e.status === 413) {
      renderError("INPUT_TOO_LARGE", e.message);
    } else {
      renderError("MODEL_UNAVAILABLE", e.message);
    }
  }
}

async function checkLocalRepo() {
  const repoPath = $("#localrepo-path").value.trim();
  const statusEl = $("#localrepo-status");
  statusEl.textContent = "checking…";
  try {
    const result = await api("/api/custom-repo/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_path: repoPath }),
    });
    statusEl.textContent = `OK -- current ref: ${result.current_ref || "?"}, uncommitted changes: ${result.has_uncommitted_changes}`;
    statusEl.className = "text-xs mt-2 text-emerald-400";
  } catch (e) {
    statusEl.textContent = e.message;
    statusEl.className = "text-xs mt-2 text-red-400";
  }
}

async function runLocalRepo() {
  const repoPath = $("#localrepo-path").value.trim();
  const baseRef = $("#localrepo-base-ref").value.trim() || undefined;
  const headRef = $("#localrepo-head-ref").value.trim() || undefined;
  setLoading("reviewing local repo diff…");
  try {
    const run = await api("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "custom", repo_path: repoPath, base_ref: baseRef, head_ref: headRef }),
    });
    render(run);
  } catch (e) {
    if (e.status === 400) {
      renderError("DIFF_PARSE_FAILED", e.message);
    } else if (e.status === 413) {
      renderError("INPUT_TOO_LARGE", e.message);
    } else {
      renderError("MODEL_UNAVAILABLE", e.message);
    }
  }
}

$("#repo-select").addEventListener("change", (e) => loadCases(e.target.value));
$("#run-case-btn").addEventListener("click", runSeededCase);
$("#replay-btn").addEventListener("click", runReplay);
$("#challenge-btn").addEventListener("click", () => $("#challenge-panel").classList.toggle("hidden"));
$("#challenge-close-btn").addEventListener("click", () => $("#challenge-panel").classList.add("hidden"));
$("#challenge-run-btn").addEventListener("click", runChallenge);
$("#localrepo-btn").addEventListener("click", () => $("#localrepo-panel").classList.toggle("hidden"));
$("#localrepo-close-btn").addEventListener("click", () => $("#localrepo-panel").classList.add("hidden"));
$("#localrepo-check-btn").addEventListener("click", checkLocalRepo);
$("#localrepo-run-btn").addEventListener("click", runLocalRepo);
document.addEventListener("click", (e) => {
  if (e.target.id === "retry-btn") runSeededCase();
});
window.addEventListener("resize", clearConnection);
$("#diff-col").addEventListener("scroll", clearConnection);

refreshHealth();
loadRepos();
