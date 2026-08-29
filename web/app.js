// Detective Board. Single file, vanilla JS, no build step (section 11).

const state = {
  run: null,
  currentRepoSlug: null,
  rulebook: {}, // rule_id -> {rule_id, title, tags, linter_codes, text, rationale, example_bad, example_good}
  mode: "seeded",
  stepperTimer: null,
  lastRunFn: null,
  verdicts: {}, // issueIndex -> "accept" | "reject", for the currently displayed run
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

async function loadRulebook() {
  try {
    const rules = await api("/api/rulebook");
    state.rulebook = Object.fromEntries(rules.map((r) => [r.rule_id, r]));
  } catch (e) {
    state.rulebook = {};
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

// ---------- mode tabs ----------

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll(".mode-tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.mode === mode));
  document.querySelectorAll(".mode-panel").forEach((panel) => panel.classList.add("hidden"));
  $(`#mode-${mode}`).classList.remove("hidden");
  resetBoard();
}

// ---------- "ready" state: shown whenever the board no longer matches the
// current selection (new mode, new repo, new case) so results never sit on
// screen looking current when they aren't. ----------

function resetBoard() {
  stopStepperAnimation();
  $("#pipeline-stepper").classList.add("hidden");
  hideSummaryBar();
  $("#connector-overlay").innerHTML = "";
  $("#evidence-list").innerHTML = "";
  $("#case-list").innerHTML = "";
  $("#diff-content").innerHTML = `
    <div class="state-card">
      <div class="state-card-body">
        <div class="state-icon-circle" style="background:var(--bg-inset);color:var(--text-faint)">&#9998;</div>
        <div class="state-title">Ready to Review</div>
        <div class="state-sub" style="font-family:var(--font-sans);margin-top:6px">Pick a case above and click Run to see results here.</div>
      </div>
    </div>`;
  state.run = null;
}

// ---------- pipeline stepper ----------

const PIPELINE_STAGES = [
  { key: "diff", label: "Diff Parsed" },
  { key: "analysis", label: "Static Analysis" },
  { key: "retrieval", label: "Rule &amp; Precedent Retrieval" },
  { key: "llm", label: "LLM Review" },
  { key: "validation", label: "Citation Validation" },
];

function stepperStepHtml(stage, statusClass, detail) {
  const iconByStatus = { done: "&#10003;", active: "", pending: "" };
  return `<div class="stepper-step ${statusClass}">
    <div class="stepper-step-head"><span class="stepper-dot">${iconByStatus[statusClass] || ""}</span><span class="stepper-label">${stage.label}</span></div>
    ${detail ? `<div class="stepper-detail">${detail}</div>` : ""}
  </div>`;
}

function renderStepperLoading(activeIndex) {
  const el = $("#pipeline-stepper");
  el.classList.remove("hidden");
  const track = document.createElement("div");
  track.className = "stepper-track";
  track.innerHTML = PIPELINE_STAGES.map((stage, i) => {
    const statusClass = i < activeIndex ? "done" : i === activeIndex ? "active" : "pending";
    return stepperStepHtml(stage, statusClass, null);
  }).join("");
  el.innerHTML = "";
  el.appendChild(track);
}

function startStepperAnimation() {
  stopStepperAnimation();
  let i = 0;
  renderStepperLoading(i);
  state.stepperTimer = setInterval(() => {
    if (i < 3) i += 1; // hold on "LLM Review" (index 3) until the real response lands
    renderStepperLoading(i);
  }, 1100);
}

function stopStepperAnimation() {
  if (state.stepperTimer) {
    clearInterval(state.stepperTimer);
    state.stepperTimer = null;
  }
}

function renderStepperComplete(run) {
  const el = $("#pipeline-stepper");
  if (run.status === "error") {
    el.classList.add("hidden");
    return;
  }
  el.classList.remove("hidden");
  const lat = run.meta.latency_ms || {};
  const backendNote = run.meta.backend === "hosted_fallback" ? "hosted fallback used" : "local model";
  const fileCount = (run.diff.files || []).length;
  const details = {
    diff: `${fileCount} file${fileCount === 1 ? "" : "s"} parsed`,
    analysis: `${lat.analysis ?? "?"} ms`,
    retrieval: `${lat.retrieval ?? "?"} ms`,
    llm: `${lat.llm ?? "?"} ms &middot; ${run.meta.attempts} attempt(s) &middot; ${backendNote}`,
    validation: `${run.issues.length} accepted, ${run.rejected_issues.length} rejected`,
  };
  const track = document.createElement("div");
  track.className = "stepper-track";
  track.innerHTML = PIPELINE_STAGES.map((stage) => stepperStepHtml(stage, "done", details[stage.key])).join("");
  el.innerHTML = "";
  el.appendChild(track);
  el.insertAdjacentHTML(
    "beforeend",
    `<div class="stepper-total"><span class="stepper-label" style="color:var(--text-faint)">Total ${lat.total ?? "?"} ms</span></div>`
  );
}

function setLoading(stageText) {
  hideSummaryBar();
  startStepperAnimation();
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
  stopStepperAnimation();
  $("#pipeline-stepper").classList.add("hidden");
  hideSummaryBar();
  const help = {
    MODEL_UNAVAILABLE: "Start the local model with: OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve",
    SCHEMA_INVALID: "The model did not return valid analysis after two attempts.",
    DIFF_PARSE_FAILED: "Could not parse this as a unified diff.",
    INVALID_REPO_PATH: "Check the path exists, is a git repo, and isn't one of the locked demo repos.",
    TIMEOUT: "The model call exceeded the timeout.",
    INPUT_TOO_LARGE: "Input exceeds the configured size limits.",
    EMPTY_INPUT: "Nothing to review yet.",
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

const SEVERITY_LABEL = { high: "critical", medium: "warning", low: "suggestion" };

function computeScore(run) {
  // A rejected finding is dismissed as not applicable, so it stops counting
  // against the score/stat tiles the instant you reject it -- an accepted
  // finding stays counted (it's a confirmed real issue, just acknowledged).
  const counts = { high: 0, medium: 0, low: 0 };
  (run.issues || []).forEach((vi, i) => {
    if (state.verdicts[i] === "reject") return;
    counts[vi.issue.severity] = (counts[vi.issue.severity] || 0) + 1;
  });
  const score = Math.max(0, 100 - (counts.high * 15 + counts.medium * 6 + counts.low * 2));
  return { score, counts };
}

function scoreLabel(score) {
  if (score >= 90) return "Excellent";
  if (score >= 80) return "Good";
  if (score >= 50) return "Needs Attention";
  return "Critical Issues";
}

function renderSummaryBar(run) {
  const bar = $("#summary-bar");
  if (run.status === "error") {
    hideSummaryBar();
    return;
  }
  const { score, counts } = computeScore(run);
  const wasVisible = bar.classList.contains("visible");
  bar.classList.add("visible");

  const ring = $("#score-ring-value");
  const circumference = 2 * Math.PI * 27;
  const fraction = score / 100;
  ring.setAttribute("stroke-dasharray", `${circumference * fraction} ${circumference}`);
  const scoreColor = score >= 80 ? "var(--green)" : score >= 50 ? "var(--amber)" : "var(--red)";
  ring.style.stroke = scoreColor;
  $("#score-ring-label").textContent = score;
  $("#score-ring-label").style.color = scoreColor;

  const scoreRingWrap = $(".score-ring-wrap");
  if (!wasVisible) {
    scoreRingWrap.classList.remove("score-pop");
    void scoreRingWrap.offsetWidth; // restart the animation on a fresh run
    scoreRingWrap.classList.add("score-pop");
  }

  const badgeParts = [];
  if (counts.high) badgeParts.push(`${counts.high} Critical`);
  if (counts.medium) badgeParts.push(`${counts.medium} Warning${counts.medium === 1 ? "" : "s"}`);
  if (counts.low) badgeParts.push(`${counts.low} Suggestion${counts.low === 1 ? "" : "s"}`);
  const badgeLine = badgeParts.length ? badgeParts.join(" &middot; ") : "No open issues";

  const totalStatic = (run.findings || []).reduce((n, f) => n + f.findings.length, 0);
  const resolvedCount = Object.keys(state.verdicts).length;
  $("#summary-title").innerHTML = `${score} / 100 &middot; <span style="color:${scoreColor}">${scoreLabel(score)}</span>`;
  $("#summary-scoreline").innerHTML = badgeLine;
  if (run.issues.length === 0) {
    $("#summary-sub").textContent = `${run.retrieval.rules.length} rule(s) considered, ${totalStatic} static finding(s) reviewed.`;
  } else if (counts.high + counts.medium + counts.low === 0) {
    $("#summary-sub").textContent = `${run.issues.length} issue(s) reviewed. All accepted or dismissed.`;
  } else {
    const resolvedNote = resolvedCount > 0 ? ` (${resolvedCount} resolved)` : "";
    $("#summary-sub").textContent = `${run.issues.length} validated issue(s)${resolvedNote}, ${run.rejected_issues.length} suppressed by the citation validator.`;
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
    const rule = state.rulebook[r.rule_id];
    // Only link to a diff line / finding card when a real accepted issue
    // actually cites this rule -- a rule can be retrieved without ever
    // being cited, and we don't fake a connection that doesn't exist.
    const citingIndex = (run.issues || []).findIndex((vi) => vi.issue.citation.reference === r.rule_id);
    const lineAttr = citingIndex >= 0 ? ` data-line="${run.issues[citingIndex].issue.line}" data-case-index="${citingIndex}"` : "";
    items.push(`<div class="evidence-card" data-ref="${r.rule_id}"${lineAttr}>
      <div class="ev-title">${r.rule_id}${rule ? ` &middot; ${rule.title}` : ""}</div>
      <div class="ev-sub">matched on: ${r.match_reason}</div>
      ${rule ? `<div class="ev-detail">${rule.text}</div>` : ""}
    </div>`);
  });
  findings.forEach((f, i) => {
    // Static findings carry a real line number even with no LLM finding
    // attached to them, so the diff-line link is always genuine here.
    items.push(`<div class="evidence-card finding" data-ref="finding-${i}" data-line="${f.line}">
      <div class="ev-title">${f.tool} ${f.code}</div>
      <div class="ev-sub">line ${f.line}: ${f.message}</div>
    </div>`);
  });
  list.innerHTML = items.join("") || `<div class="ev-sub">No rules or static findings retrieved.</div>`;
}

// Small hand-rolled Python tokenizer for visual syntax highlighting. Not a
// real parser, just regex-based coloring -- good enough for a code review
// UI and adds zero dependencies.
const PY_KEYWORDS = new Set([
  "def", "return", "if", "elif", "else", "for", "while", "in", "not", "and", "or",
  "import", "from", "as", "class", "try", "except", "finally", "raise", "with",
  "pass", "break", "continue", "lambda", "yield", "global", "nonlocal", "assert",
  "del", "is", "None", "True", "False", "async", "await",
]);

function highlightPython(escapedLine) {
  // operates on already-HTML-escaped text, so &amp;/&lt; are single tokens we skip over
  const tokenPattern = /(&(?:amp|lt|gt);|#.*$|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;
  return escapedLine.replace(tokenPattern, (tok) => {
    if (tok.startsWith("&")) return tok;
    if (tok.startsWith("#")) return `<span class="tok-comment">${tok}</span>`;
    if (tok.startsWith('"') || tok.startsWith("'")) return `<span class="tok-string">${tok}</span>`;
    if (/^\d/.test(tok)) return `<span class="tok-number">${tok}</span>`;
    if (PY_KEYWORDS.has(tok)) return `<span class="tok-keyword">${tok}</span>`;
    return tok;
  });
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
      return `<div class="${classes.join(" ")}" data-line="${lineno}"><span class="gutter">${marker} ${lineno}</span>${highlightPython(escaped)}</div>`;
    })
    .join("");

  let banner = "";
  if (parseErrorFinding) {
    banner = `<div class="state-card error" style="max-width:none;margin:0 0 14px"><div class="state-card-header">&#9888; SYNTAX_ERROR_IN_RESULT</div><div class="state-card-body" style="padding:16px;text-align:left"><div class="state-sub" style="font-family:var(--font-sans)">${parseErrorFinding.message} (line ${parseErrorFinding.line})</div></div></div>`;
  }

  container.innerHTML = `${banner}<div class="diff-file-label"><span>${fileDiff.path}${fileDiff.enclosing_symbol ? " &middot; " + fileDiff.enclosing_symbol : ""}</span><button id="copy-diff-btn" class="copy-btn" type="button">Copy</button></div><div id="code-block">${rows}</div>`;
  const copyBtn = $("#copy-diff-btn");
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(fileDiff.after_code || "");
        copyBtn.textContent = "Copied";
        setTimeout(() => (copyBtn.textContent = "Copy"), 1400);
      } catch (e) {
        copyBtn.textContent = "Failed";
        setTimeout(() => (copyBtn.textContent = "Copy"), 1400);
      }
    });
  }
}

function findingTitle(issue) {
  if (issue.citation.type === "rule") {
    const rule = state.rulebook[issue.citation.reference];
    if (rule) return rule.title;
  }
  return issue.type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function diffLikeHtml(text) {
  const escaped = text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const looksLikeDiff = /^[+-]/m.test(text);
  if (!looksLikeDiff) return escaped;
  return escaped
    .split("\n")
    .map((line) => {
      if (line.startsWith("+")) return `<span class="diff-add-line">${line}</span>`;
      if (line.startsWith("-")) return `<span class="diff-del-line">${line}</span>`;
      return line;
    })
    .join("\n");
}

function renderIssueCard(vi, index) {
  const issue = vi.issue;
  const sevKey = SEVERITY_LABEL[issue.severity] || "suggestion";
  const flagsHtml = (vi.flags || []).map((f) => `<span class="case-flag">${f.replace(/_/g, " ")}</span>`).join("");

  let impactHtml = "";
  if (issue.citation.type === "rule") {
    const rule = state.rulebook[issue.citation.reference];
    if (rule && rule.rationale) {
      impactHtml = `<div class="case-section-label">Why it matters</div><div class="case-body">${rule.rationale}</div>`;
    }
  } else {
    impactHtml = `<div class="case-section-label">Why it matters</div><div class="case-body">This cites existing code in your own repository, not a fixed rule. It means the same pattern (or a departure from it) was found elsewhere in this codebase, so the change is inconsistent with how the rest of the project already handles this.</div>`;
  }

  const showApplyFix = state.mode === "seeded" && issue.suggested_patch;

  return `<div class="case-card sev-${issue.severity}" data-issue-index="${index}" data-line="${issue.line}" data-ref="${issue.citation.reference}">
    <div class="case-head">
      <span class="severity-pill sev-${issue.severity}">${sevKey}</span>
      <span class="case-meta">line ${issue.line}</span>
    </div>
    <div class="case-title">${findingTitle(issue)}</div>
    ${flagsHtml ? `<div class="case-flags">${flagsHtml}</div>` : ""}
    <div class="case-section-label">Explanation</div>
    <div class="case-body">${issue.description}</div>
    ${impactHtml}
    <div class="case-section-label">Evidence</div>
    <div class="case-citation"><span class="cite-ref">${issue.citation.reference}</span>: &ldquo;${issue.citation.quote}&rdquo;</div>
    ${issue.suggested_patch ? `<div class="case-section-label">Suggested fix</div><div class="code-suggestion">${diffLikeHtml(issue.suggested_patch)}</div>` : ""}
    ${issue.suggested_test ? `<div class="case-section-label">Suggested test</div><div class="code-suggestion">${issue.suggested_test.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</div>` : ""}
    <div class="case-actions">
      <button class="pill-btn accept accept-btn" data-index="${index}">Accept</button>
      <button class="pill-btn reject reject-btn" data-index="${index}">Reject</button>
      ${showApplyFix ? `<button class="pill-btn apply-fix-btn" data-index="${index}">Apply &amp; Re-review</button>` : ""}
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
  document.querySelectorAll(".evidence-card[data-line]").forEach((card) => {
    card.addEventListener("mouseenter", () => highlightFromEvidence(card));
    card.addEventListener("mouseleave", clearConnection);
  });
  document.querySelectorAll(".accept-btn").forEach((btn) =>
    btn.addEventListener("click", (e) => submitFeedback(e.target.dataset.index, "accept"))
  );
  document.querySelectorAll(".reject-btn").forEach((btn) =>
    btn.addEventListener("click", (e) => submitFeedback(e.target.dataset.index, "reject"))
  );
  document.querySelectorAll(".apply-fix-btn").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      guardedRun("#run-case-btn", runReplay)();
    })
  );
}

async function submitFeedback(issueIndex, verdict) {
  if (!state.run) return;
  const card = document.querySelector(`.case-card[data-issue-index="${issueIndex}"]`);
  const actions = card ? card.querySelector(".case-actions") : null;
  if (actions) {
    actions.querySelectorAll("button").forEach((b) => (b.disabled = true));
  }
  try {
    await api("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ run_id: state.run.run_id, issue_index: Number(issueIndex), verdict }),
    });
    if (card) card.classList.add("feedback-given");
    if (actions) {
      actions.innerHTML = `<span class="verdict-badge ${verdict}">${verdict === "accept" ? "&#10003; Accepted" : "&#10007; Rejected"}</span>`;
    }
    state.verdicts[Number(issueIndex)] = verdict;
    renderSummaryBar(state.run); // score/stat tiles update instantly, no page action needed
    maybeShowNextReviewPrompt();
  } catch (e) {
    if (actions) actions.querySelectorAll("button").forEach((b) => (b.disabled = false));
  }
}

// ---------- "Next Review" -- appears once every finding has a verdict (or
// immediately for a clean run with nothing to resolve), so moving to the
// next review never requires reaching back to the sidebar. ----------

function allFindingsResolved(run) {
  if (!run || run.status === "error") return false;
  if (run.issues.length === 0) return true;
  return Object.keys(state.verdicts).length >= run.issues.length;
}

function maybeShowNextReviewPrompt() {
  const existing = $("#next-review-bar");
  if (existing) existing.remove();
  if (!allFindingsResolved(state.run)) return;
  const isSeeded = state.mode === "seeded";
  const wrap = document.createElement("div");
  wrap.id = "next-review-bar";
  wrap.innerHTML = `
    <div class="next-review-text">&#10003; This review is done</div>
    <button id="next-review-btn" class="btn btn-primary">${isSeeded ? "Next Review &rarr;" : "Start New Review"}</button>`;
  $("#case-list").appendChild(wrap);
  $("#next-review-btn").addEventListener("click", goToNextReview);
}

async function goToNextReview() {
  if (state.mode === "seeded") {
    const sel = $("#case-select");
    if (sel.options.length > 1) sel.selectedIndex = (sel.selectedIndex + 1) % sel.options.length;
    await guardedRun("#run-case-btn", runSeededCase)();
  } else if (state.mode === "pasted") {
    $("#challenge-input").value = "";
    resetBoard();
    $("#challenge-input").focus();
  } else {
    resetBoard();
    $("#localrepo-base-ref").value = "";
    $("#localrepo-head-ref").value = "";
    $("#localrepo-status").textContent = "";
    $("#localrepo-path").focus();
  }
}

function clearConnection() {
  $("#connector-overlay").innerHTML = "";
  document.querySelectorAll(".evidence-card.active, .case-card.active, .code-line.line-active").forEach((el) => {
    el.classList.remove("active", "line-active");
  });
}

function drawConnector(fromEl, toEl) {
  const overlay = $("#connector-overlay");
  const boardRect = $("#board").getBoundingClientRect();
  const from = fromEl.getBoundingClientRect();
  const to = toEl.getBoundingClientRect();
  const x1 = from.right - boardRect.left;
  const y1 = from.top + from.height / 2 - boardRect.top;
  const x2 = to.left - boardRect.left;
  const y2 = to.top + to.height / 2 - boardRect.top;
  const midX = (x1 + x2) / 2;
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`);
  overlay.appendChild(path);
}

// Finding -> Evidence + Diff line (hover a case card in "The Case" column).
function highlightConnection(card) {
  clearConnection();
  card.classList.add("active");
  const line = card.dataset.line;
  const ref = card.dataset.ref;
  const lineEl = document.querySelector(`.code-line[data-line="${line}"]`);
  const evidenceEl = document.querySelector(`.evidence-card[data-ref="${ref}"]`);
  if (!lineEl) return;
  lineEl.classList.add("line-active");
  lineEl.scrollIntoView({ block: "nearest" });
  if (evidenceEl) evidenceEl.classList.add("active");
  drawConnector(evidenceEl || card, lineEl);
}

// Evidence -> Diff line + Finding (hover a card in the "Evidence" column).
// Only wired for cards that carry a real data-line -- a rule that was
// retrieved but never cited by anything has nothing genuine to connect to.
function highlightFromEvidence(card) {
  const line = card.dataset.line;
  if (!line) return;
  clearConnection();
  card.classList.add("active");
  const lineEl = document.querySelector(`.code-line[data-line="${line}"]`);
  if (!lineEl) return;
  lineEl.classList.add("line-active");
  lineEl.scrollIntoView({ block: "nearest" });
  const caseIndex = card.dataset.caseIndex;
  const caseEl = caseIndex != null ? document.querySelector(`.case-card[data-issue-index="${caseIndex}"]`) : null;
  if (caseEl) caseEl.classList.add("active");
  drawConnector(card, lineEl);
}

function render(run) {
  state.run = run;
  state.verdicts = {};
  stopStepperAnimation();
  renderStepperComplete(run);
  renderSummaryBar(run);
  renderEvidence(run);
  renderDiff(run);
  renderCases(run);
  wireCardInteractions();
  $("#replay-btn").style.display = run.mode === "seeded" ? "" : "none";
  maybeShowNextReviewPrompt();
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
  if (!text.trim()) {
    renderError("EMPTY_INPUT", "Paste a diff or a Python snippet before running a review.");
    return;
  }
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

async function browseLocalRepo() {
  const btn = $("#localrepo-browse-btn");
  const statusEl = $("#localrepo-status");
  if (btn.disabled) return;
  btn.disabled = true;
  const originalLabel = btn.textContent;
  btn.textContent = "Waiting for dialog…";
  try {
    const result = await api("/api/custom-repo/browse", { method: "POST" });
    if (result.path) {
      $("#localrepo-path").value = result.path;
      await checkLocalRepo();
    }
  } catch (e) {
    statusEl.textContent = e.message;
    statusEl.style.color = "var(--red)";
  } finally {
    btn.disabled = false;
    btn.textContent = originalLabel;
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
  if (!repoPath) {
    renderError("EMPTY_INPUT", "Enter a repo path before running a review.");
    return;
  }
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

// Guards a run button against double-clicks / rapid resubmission: disables
// it while its request is in flight (an already-disabled button ignores the
// click outright, so a fast double-click can't fire two concurrent, ~20s
// LLM calls), and always re-enables afterward, success or failure.
function guardedRun(btnSelector, fn) {
  const wrapped = async () => {
    const btn = $(btnSelector);
    if (btn.disabled) return;
    state.lastRunFn = wrapped; // so "Retry" re-runs THIS action, not always the seeded case
    btn.disabled = true;
    try {
      await fn();
    } finally {
      btn.disabled = false;
    }
  };
  return wrapped;
}

document.querySelectorAll(".mode-tab").forEach((tab) =>
  tab.addEventListener("click", () => setMode(tab.dataset.mode))
);
$("#repo-select").addEventListener("change", (e) => {
  resetBoard();
  loadCases(e.target.value);
});
$("#case-select").addEventListener("change", resetBoard);
$("#run-case-btn").addEventListener("click", guardedRun("#run-case-btn", runSeededCase));
$("#replay-btn").addEventListener("click", guardedRun("#replay-btn", runReplay));
$("#challenge-run-btn").addEventListener("click", guardedRun("#challenge-run-btn", runChallenge));
$("#localrepo-run-btn").addEventListener("click", guardedRun("#localrepo-run-btn", runLocalRepo));
$("#localrepo-check-btn").addEventListener("click", checkLocalRepo);
$("#localrepo-browse-btn").addEventListener("click", browseLocalRepo);
document.addEventListener("click", (e) => {
  if (e.target.id === "retry-btn" && state.lastRunFn) state.lastRunFn();
});
window.addEventListener("resize", clearConnection);
$("#diff-col").addEventListener("scroll", clearConnection);

// ---------- command palette (Ctrl+K) ----------

function primaryRunBtnId() {
  return { seeded: "#run-case-btn", pasted: "#challenge-run-btn", custom: "#localrepo-run-btn" }[state.mode];
}

function commandList(query) {
  const cmds = [];
  const runLabel = { seeded: "Run seeded case", pasted: "Review pasted snippet", custom: "Review local repo" }[state.mode];
  cmds.push({ label: runLabel, run: () => $(primaryRunBtnId()).click() });
  if (state.run && state.run.mode === "seeded") {
    cmds.push({ label: "Replay fixed diff", run: () => $("#replay-btn").click() });
  }
  if (state.run && (state.run.issues || []).some((vi) => vi.issue.severity === "high")) {
    cmds.push({
      label: "Show critical issues",
      run: () => {
        const el = document.querySelector(".case-card.sev-high");
        if (el) {
          el.scrollIntoView({ block: "center" });
          highlightConnection(el);
        }
      },
    });
  }
  cmds.push({ label: "Switch to Seeded Case", run: () => setMode("seeded") });
  cmds.push({ label: "Switch to Judge Challenge Mode", run: () => setMode("pasted") });
  cmds.push({ label: "Switch to Local Repo", run: () => setMode("custom") });

  const asNumber = Number(query.trim());
  if (query.trim() && Number.isInteger(asNumber) && document.querySelector(`.code-line[data-line="${asNumber}"]`)) {
    cmds.unshift({
      label: `Jump to line ${asNumber}`,
      run: () => {
        const el = document.querySelector(`.code-line[data-line="${asNumber}"]`);
        el.scrollIntoView({ block: "center" });
        el.classList.add("line-active");
        setTimeout(() => el.classList.remove("line-active"), 1200);
      },
    });
  }

  if (!query.trim()) return cmds;
  return cmds.filter((c) => c.label.toLowerCase().includes(query.trim().toLowerCase()));
}

function renderCmdk(query) {
  const list = $("#cmdk-list");
  const cmds = commandList(query);
  list.innerHTML =
    cmds.map((c, i) => `<div class="cmdk-item${i === 0 ? " active" : ""}" data-index="${i}">${c.label}</div>`).join("") ||
    `<div class="cmdk-empty">No matching command</div>`;
  list.querySelectorAll(".cmdk-item").forEach((el) =>
    el.addEventListener("click", () => {
      cmds[Number(el.dataset.index)].run();
      closeCmdk();
    })
  );
  list.dataset.commands = cmds.length;
}

function openCmdk() {
  $("#cmdk-overlay").classList.remove("hidden");
  const input = $("#cmdk-input");
  input.value = "";
  renderCmdk("");
  input.focus();
}

function closeCmdk() {
  $("#cmdk-overlay").classList.add("hidden");
}

$("#cmdk-input").addEventListener("input", (e) => renderCmdk(e.target.value));
$("#cmdk-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    const active = $(".cmdk-item.active");
    if (active) active.click();
  } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const items = [...document.querySelectorAll(".cmdk-item")];
    const curIdx = items.findIndex((el) => el.classList.contains("active"));
    if (!items.length) return;
    items[curIdx]?.classList.remove("active");
    const next = e.key === "ArrowDown" ? (curIdx + 1) % items.length : (curIdx - 1 + items.length) % items.length;
    items[next].classList.add("active");
  }
});
$("#cmdk-overlay").addEventListener("click", (e) => {
  if (e.target.id === "cmdk-overlay") closeCmdk();
});
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    if ($("#cmdk-overlay").classList.contains("hidden")) openCmdk();
    else closeCmdk();
  } else if (e.key === "Escape") {
    closeCmdk();
  }
});

resetBoard();
refreshHealth();
loadRulebook();
loadRepos();
