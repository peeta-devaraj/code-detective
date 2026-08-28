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
      badge.className = "badge badge-amber";
    } else if (h.model_ready) {
      badge.textContent = "Local, offline";
      badge.className = "badge badge-green";
    } else {
      badge.textContent = "Local model not ready";
      badge.className = "badge badge-red";
    }
  } catch (e) {
    badge.textContent = "Backend unreachable";
    badge.className = "badge badge-red";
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

function hideSummaryBar() {
  $("#summary-bar").classList.remove("visible");
}

function setLoading(stageText) {
  hideSummaryBar();
  $("#diff-content").innerHTML = `
    <div class="state-card">
      <div class="state-card-header">&#128260; Review in progress</div>
      <div class="state-card-body">
        <div class="spinner"></div>
        <div class="state-title">Reviewing Changes</div>
        <div class="state-sub">${stageText}</div>
      </div>
    </div>`;
  $("#evidence-list").innerHTML = "";
  $("#case-list").innerHTML = "";
}

function renderError(code, message) {
  hideSummaryBar();
  const help = {
    MODEL_UNAVAILABLE: "Start the local model with: OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve",
    SCHEMA_INVALID: "The model did not return valid analysis after two attempts.",
    DIFF_PARSE_FAILED: "Could not parse this as a unified diff.",
    INVALID_REPO_PATH: "Check the path exists, is a git repo, and isn't one of the locked demo repos.",
    TIMEOUT: "The model call exceeded the timeout.",
    INPUT_TOO_LARGE: "Input exceeds the configured size limits.",
  };
  $("#diff-content").innerHTML = `
    <div class="state-card error">
      <div class="state-card-header">&#9888; Error</div>
      <div class="state-card-body">
        <div class="state-icon-circle error">&#10007;</div>
        <div class="state-title">${code}</div>
        <div class="state-sub" style="font-family:var(--font-sans);margin-top:6px">${message || ""}</div>
        <div class="state-sub" style="margin-top:10px">${help[code] || ""}</div>
        <button id="retry-btn" class="btn btn-secondary" style="margin-top:16px">Retry</button>
      </div>
    </div>`;
  $("#evidence-list").innerHTML = "";
  $("#case-list").innerHTML = "";
}

const SEVERITY_ICON = { high: "&#9888;", medium: "&#9679;", low: "&#128161;" };
const SEVERITY_LABEL = { high: "critical", medium: "warning", low: "suggestion" };

function computeScore(run) {
  const counts = { high: 0, medium: 0, low: 0 };
  for (const vi of run.issues || []) counts[vi.issue.severity] = (counts[vi.issue.severity] || 0) + 1;
  const score = Math.max(0, 100 - (counts.high * 15 + counts.medium * 6 + counts.low * 2));
  return { score, counts };
}

function renderSummaryBar(run) {
  const bar = $("#summary-bar");
  if (run.status === "error") {
    hideSummaryBar();
    return;
  }
  const { score, counts } = computeScore(run);
  bar.classList.add("visible");

  const ring = $("#score-ring-value");
  const circumference = 2 * Math.PI * 27;
  const fraction = score / 100;
  ring.setAttribute("stroke-dasharray", `${circumference * fraction} ${circumference}`);
  ring.style.stroke = score >= 80 ? "var(--green)" : score >= 50 ? "var(--amber)" : "var(--red)";
  $("#score-ring-label").textContent = score;

  const totalStatic = (run.findings || []).reduce((n, f) => n + f.findings.length, 0);
  if (counts.high + counts.medium + counts.low === 0) {
    $("#summary-title").textContent = "No Issues Found";
    $("#summary-sub").textContent = `${run.retrieval.rules.length} rule(s) considered, ${totalStatic} static finding(s) reviewed.`;
  } else {
    $("#summary-title").textContent = "Review Complete";
    $("#summary-sub").textContent = `${run.issues.length} validated issue(s), ${run.rejected_issues.length} suppressed by the citation validator.`;
  }

  $("#stat-critical").textContent = counts.high;
  $("#stat-warnings").textContent = counts.medium;
  $("#stat-suggestions").textContent = counts.low;
}

function renderEvidence(run) {
  const list = $("#evidence-list");
  const rules = run.retrieval.rules || [];
  const findings = (run.findings || []).flatMap((f) => f.findings.filter((x) => x.in_diff));
  const items = [];
  rules.forEach((r) => {
    items.push(`<div class="evidence-card" data-ref="${r.rule_id}">
      <div class="ev-title">${r.rule_id}</div>
      <div class="ev-sub">${r.match_reason}</div>
    </div>`);
  });
  findings.forEach((f, i) => {
    items.push(`<div class="evidence-card finding" data-ref="finding-${i}">
      <div class="ev-title">${f.tool} ${f.code}</div>
      <div class="ev-sub">line ${f.line}: ${f.message}</div>
    </div>`);
  });
  list.innerHTML = items.join("") || `<div class="ev-sub">No rules or static findings retrieved.</div>`;
}

function renderDiff(run) {
  const container = $("#diff-content");
  const fileDiff = run.diff.files.find((f) => f.change_type !== "skipped_non_python") || run.diff.files[0];
  if (!fileDiff) {
    container.innerHTML = `<div class="state-card"><div class="state-card-body">No file content to show.</div></div>`;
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
      const marker = addedLines.has(lineno) ? "+" : " ";
      return `<div class="${classes.join(" ")}" data-line="${lineno}"><span class="gutter">${marker} ${lineno}</span>${escaped}</div>`;
    })
    .join("");

  let banner = "";
  if (parseErrorFinding) {
    banner = `<div class="state-card error" style="max-width:none;margin:0 0 14px"><div class="state-card-header">&#9888; SYNTAX_ERROR_IN_RESULT</div><div class="state-card-body" style="padding:16px;text-align:left"><div class="state-sub" style="font-family:var(--font-sans)">${parseErrorFinding.message} (line ${parseErrorFinding.line})</div></div></div>`;
  }

  container.innerHTML = `${banner}<div class="diff-file-label">${fileDiff.path}${fileDiff.enclosing_symbol ? " &middot; " + fileDiff.enclosing_symbol : ""}</div><div id="code-block">${rows}</div>`;
}

function renderIssueCard(vi, index) {
  const issue = vi.issue;
  const sevKey = SEVERITY_LABEL[issue.severity] || "suggestion";
  const flagsHtml = (vi.flags || []).map((f) => `<span class="case-flag">${f.replace(/_/g, " ")}</span>`).join("");
  return `<div class="case-card sev-${issue.severity}" data-issue-index="${index}" data-line="${issue.line}" data-ref="${issue.citation.reference}">
    <div class="case-head">
      <span class="case-icon sev-${issue.severity}">${SEVERITY_ICON[issue.severity] || "&#128161;"}</span>
      <div>
        <div class="case-title">${issue.type.replace(/_/g, " ")}</div>
        <div class="case-meta">line ${issue.line} &middot; ${sevKey}</div>
      </div>
    </div>
    ${flagsHtml ? `<div class="case-flags">${flagsHtml}</div>` : ""}
    <div class="case-section-label">Why it matters</div>
    <div class="case-body">${issue.description}</div>
    <div class="case-citation"><span class="cite-ref">${issue.citation.reference}</span>: &ldquo;${issue.citation.quote}&rdquo;</div>
    ${issue.suggested_patch ? `<div class="case-section-label">Suggested fix</div><div class="code-suggestion">${issue.suggested_patch.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</div>` : ""}
    ${issue.suggested_test ? `<div class="case-section-label">Suggested test</div><div class="code-suggestion">${issue.suggested_test.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</div>` : ""}
    <div class="case-actions">
      <button class="pill-btn accept accept-btn" data-index="${index}">Accept</button>
      <button class="pill-btn reject reject-btn" data-index="${index}">Reject</button>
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
    const totalStatic = (run.findings || []).reduce((n, f) => n + f.findings.length, 0);
    list.innerHTML = `<div class="state-card success" style="margin:20px auto">
      <div class="state-card-header">&#10003; No issues found</div>
      <div class="state-card-body">
        <div class="state-icon-circle success">&#10003;</div>
        <div class="state-title">No rule violations found</div>
        <div class="state-sub" style="font-family:var(--font-sans);margin-top:6px">${run.retrieval.rules.length} rule(s) considered, ${totalStatic} static finding(s) reviewed.</div>
      </div>
    </div>`;
    return;
  }

  let html = run.issues.map((vi, i) => renderIssueCard(vi, i)).join("");

  if (hasRejectedOnly) {
    html = `<div class="state-card" style="margin:0 0 16px;max-width:none">
      <div class="state-card-body" style="padding:18px;text-align:left">
        <div class="state-title" style="font-size:14px">Findings were suppressed</div>
        <div class="state-sub" style="font-family:var(--font-sans);margin-top:6px">They could not be verified against a rule or existing code.</div>
      </div>
    </div>` + html;
  }

  if (run.rejected_issues.length > 0) {
    html += `<div class="rejected-list">
      ${run.rejected_issues.length} finding(s) suppressed by the citation validator:
      <ul style="margin:6px 0 0;padding-left:16px">
        ${run.rejected_issues.map((r) => `<li>line ${r.issue.line}: ${r.reason.replace(/_/g, " ")}</li>`).join("")}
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
    card.style.opacity = "0.5";
    const label = document.createElement("div");
    label.className = "case-meta";
    label.style.marginTop = "8px";
    label.textContent = verdict === "accept" ? "Accepted" : "Rejected";
    card.appendChild(label);
  }
}

function clearConnection() {
  $("#connector-overlay").innerHTML = "";
  document.querySelectorAll(".evidence-card.active, .case-card.active").forEach((el) => {
    el.classList.remove("active");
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
  renderSummaryBar(run);
  renderEvidence(run);
  renderDiff(run);
  renderCases(run);
  wireCardInteractions();
  $("#replay-btn").style.display = run.mode === "seeded" ? "" : "none";
}

async function runSeededCase() {
  const repoSlug = $("#repo-select").value;
  const caseId = $("#case-select").value;
  setLoading("running static analysis&hellip;");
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
  setLoading("replaying fixed diff&hellip;");
  try {
    const run = await api(`/api/review/${state.run.run_id}/replay`, { method: "POST" });
    render(run);
  } catch (e) {
    renderError("MODEL_UNAVAILABLE", e.message);
  }
}

async function runChallenge() {
  const text = $("#challenge-input").value;
  setLoading("reviewing pasted input&hellip;");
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
  statusEl.style.color = "var(--text-faint)";
  try {
    const result = await api("/api/custom-repo/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_path: repoPath }),
    });
    statusEl.textContent = `OK -- current ref: ${result.current_ref || "?"}, uncommitted changes: ${result.has_uncommitted_changes}`;
    statusEl.style.color = "var(--green)";
  } catch (e) {
    statusEl.textContent = e.message;
    statusEl.style.color = "var(--red)";
  }
}

async function runLocalRepo() {
  const repoPath = $("#localrepo-path").value.trim();
  const baseRef = $("#localrepo-base-ref").value.trim() || undefined;
  const headRef = $("#localrepo-head-ref").value.trim() || undefined;
  setLoading("reviewing local repo diff&hellip;");
  try {
    const run = await api("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "custom", repo_path: repoPath, base_ref: baseRef, head_ref: headRef }),
    });
    render(run);
  } catch (e) {
    if (e.status === 400) {
      renderError("INVALID_REPO_PATH", e.message);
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
