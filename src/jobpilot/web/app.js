// jobpilot web interface. Plain JS, no build step.

const $ = (selector) => document.querySelector(selector);

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

const AUTO = new Set(["naukri", "glassdoor_easy", "greenhouse", "lever", "ashby", "smartrecruiters"]);

const STATUS = {
  pending: "Not tried",
  applied: "Applied",
  ask_you: "Waiting for your OK",
  needs_manual: "Needs you",
  external: "Company site",
  skipped: "Skipped",
  failed: "Failed",
};

async function api(path, options = {}) {
  const isForm = options.body instanceof FormData;
  const response = await fetch(path, {
    headers: isForm ? {} : { "Content-Type": "application/json" },
    ...options,
    body: isForm ? options.body : options.body ? JSON.stringify(options.body) : undefined,
  });
  if (response.status === 401) {
    // Signed out (or the session expired): go to the sign-in page and stop here quietly.
    location.href = "/login";
    return new Promise(() => {});
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? "Please check the highlighted fields." : data.detail;
    throw new Error(detail || response.statusText);
  }
  return data;
}

// ------------------------------------------------------------------ account

let me = null;

function initials(name) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0].toUpperCase()).join("");
}

function renderUser() {
  $("#user-name").textContent = me.name.split(" ")[0];
  $("#user-email").textContent = me.email;
  $("#avatar").innerHTML = me.picture
    ? `<img src="${esc(me.picture)}" alt="" referrerpolicy="no-referrer">`
    : esc(initials(me.name));
}

$("#user-button").addEventListener("click", (event) => {
  event.stopPropagation();
  const menu = $("#user-menu");
  menu.hidden = !menu.hidden;
  $("#user-button").setAttribute("aria-expanded", String(!menu.hidden));
});
document.addEventListener("click", () => {
  $("#user-menu").hidden = true;
  $("#user-button").setAttribute("aria-expanded", "false");
});
$("#logout").addEventListener("click", async () => {
  await fetch("/auth/logout", { method: "POST" });
  location.href = "/login";
});

// ------------------------------------------------------------------ onboarding

function showOnboarding() {
  VIEWS.forEach((name) => ($(`#view-${name}`).hidden = true));
  $("#view-onboarding").hidden = false;
  document.querySelector(".tabs").hidden = true;
  const form = $("#onboard-form");
  if (!form.elements.name.value) form.elements.name.value = me.name;
}

// Labels for the details a resume can fill in, in form order.
const FOUND_LABELS = {
  name: "name", phone: "phone", location: "city", experience_months: "experience",
  linkedin: "LinkedIn", github: "GitHub", portfolio: "portfolio", degree: "degree",
  college: "college", graduation_year: "graduation year", cgpa: "CGPA",
};

const splitMonths = (months) => [Math.floor(months / 12), months % 12];
const joinMonths = (form) =>
  Number(form.elements.exp_years.value || 0) * 12 + Number(form.elements.exp_months.value || 0);

// Fill a form from what the resume says. A field the person has typed in is never
// overwritten; the rest are filled and tinted so they know to check them.
function fillFromResume(form, found, { onlyEmpty = false } = {}) {
  const filled = [];
  const put = (name, value) => {
    const input = form.elements[name];
    if (!input || value === undefined || value === null || value === "") return false;
    if (input.dataset.touched) return false;
    if (onlyEmpty && input.value !== "" && input.value !== "0") return false;
    input.value = value;
    input.classList.add("is-auto");
    return true;
  };
  for (const [field, label] of Object.entries(FOUND_LABELS)) {
    if (field === "experience_months") {
      if (found.experience_months === undefined) continue;
      const [years, months] = splitMonths(found.experience_months);
      const a = put("exp_years", years);
      const b = put("exp_months", months);
      if (a || b) filled.push(label);
    } else if (put(field, found[field])) {
      filled.push(label);
    }
  }
  put("highest_qualification", found.highest_qualification);
  return filled;
}

function markTouched(form) {
  form.addEventListener("input", (event) => {
    event.target.dataset.touched = "1";
    event.target.classList.remove("is-auto");
  });
}
markTouched($("#onboard-form"));

let resumeUploaded = false;

$("#onboard-form").elements.resume.addEventListener("change", async (event) => {
  const file = event.target.files[0];
  const note = $("#autofill-note");
  $("#dropzone-title").textContent = file ? file.name : "Choose your resume (PDF)";
  $("#dropzone").classList.toggle("has-file", Boolean(file));
  resumeUploaded = false;
  if (!file) return;
  note.hidden = false;
  note.classList.remove("is-warn");
  note.textContent = "Reading your resume…";
  try {
    const upload = new FormData();
    upload.append("file", file);
    const result = await api("/api/resume", { method: "POST", body: upload });
    resumeUploaded = true;
    const form = $("#onboard-form");
    // The account name is only a placeholder: the resume's name may replace it.
    if (form.elements.name.value === me.name) delete form.elements.name.dataset.touched;
    const filled = fillFromResume(form, result.found || {});
    const missing = Object.entries(FOUND_LABELS)
      .filter(([field]) => (result.found || {})[field] === undefined)
      .map(([, label]) => label);
    const skills = (result.found?.skills || []).length;
    note.innerHTML = filled.length
      ? `Filled <b>${filled.length}</b> details from your resume (${esc(filled.join(", "))}) and found <b>${skills}</b> skills. ` +
        `They're tinted green: check them and change anything. ` +
        (missing.length ? `Please fill the rest yourself: ${esc(missing.join(", "))}, and the CTC and notice period.` : "Please add your CTC and notice period.")
      : `Couldn't read details from this PDF (found ${skills} skills). Please fill the form yourself.`;
    note.classList.toggle("is-warn", !filled.length);
  } catch (err) {
    note.textContent = err.message;
    note.classList.add("is-warn");
  }
});

$("#onboard-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const error = $("#onboard-error");
  const list = (value) => value.split(",").map((item) => item.trim()).filter(Boolean);
  const number = (value) => (value === "" ? null : Number(value));
  const resume = form.elements.resume.files[0];
  error.hidden = true;
  if (!form.elements.name.value.trim() || !form.elements.location.value.trim()) {
    error.textContent = "Please add your name and city.";
    error.hidden = false;
    return;
  }
  if (!resume) {
    error.textContent = "Please choose your resume (PDF).";
    error.hidden = false;
    return;
  }
  if (Number(form.elements.exp_months.value || 0) > 11) {
    error.textContent = "Months should be 0 to 11; put whole years in the years box.";
    error.hidden = false;
    return;
  }
  const submit = $("#onboard-submit");
  submit.disabled = true;
  submit.textContent = "Setting up…";
  try {
    if (!resumeUploaded) {
      const upload = new FormData();
      upload.append("file", resume);
      await api("/api/resume", { method: "POST", body: upload });
    }
    await api("/api/onboarding", {
      method: "POST",
      body: {
        name: form.elements.name.value.trim(),
        phone: form.elements.phone.value.trim(),
        location: form.elements.location.value.trim(),
        linkedin: form.elements.linkedin.value.trim(),
        github: form.elements.github.value.trim(),
        portfolio: form.elements.portfolio.value.trim(),
        experience_months: joinMonths(form),
        highest_qualification: form.elements.highest_qualification.value.trim(),
        degree: form.elements.degree.value.trim(),
        college: form.elements.college.value.trim(),
        graduation_year: number(form.elements.graduation_year.value),
        cgpa: number(form.elements.cgpa.value),
        current_ctc_lpa: number(form.elements.current_ctc_lpa.value),
        expected_ctc_lpa: number(form.elements.expected_ctc_lpa.value),
        notice_period_days: number(form.elements.notice_period_days.value),
        keywords: list(form.elements.keywords.value),
        locations: list(form.elements.locations.value),
      },
    });
    location.hash = "overview";
    location.reload();
  } catch (err) {
    error.textContent = err.message;
    error.hidden = false;
    submit.disabled = false;
    submit.textContent = "Create my workspace";
  }
});

// ------------------------------------------------------------------ views

const VIEWS = ["overview", "jobs", "waiting", "profile"];

function show(view) {
  if (!VIEWS.includes(view)) view = "overview";
  VIEWS.forEach((name) => {
    $(`#view-${name}`).hidden = name !== view;
  });
  document.querySelectorAll(".tabs a").forEach((link) => {
    link.classList.toggle("on", link.dataset.view === view);
  });
  const loaders = { overview: loadOverview, jobs: loadJobs, waiting: loadWaiting, profile: loadProfile };
  loaders[view]();
}

window.addEventListener("hashchange", () => show(location.hash.slice(1)));

// ------------------------------------------------------------------ overview

function greeting(name) {
  const hour = new Date().getHours();
  const part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  return `${part}, ${esc(name.split(" ")[0])}`;
}

function stat(value, label, note, tone) {
  return `
    <div class="stat stat--${tone}">
      <h5>${label}</h5>
      <div class="stat__value">${value}</div>
      <p class="stat__note">${note}</p>
    </div>`;
}

async function loadOverview() {
  const s = await api("/api/summary");
  const c = s.counts;

  $("#greeting").innerHTML = greeting(s.name);
  $("#hero-lede").textContent = s.counts.applied
    ? `${c.applied} applications sent so far. ${s.pending} strong matches are ready, and ${c.ask_you} top-tier job${c.ask_you === 1 ? " is" : "s are"} waiting for your decision.`
    : `${s.pending} jobs match your resume out of ${s.total.toLocaleString("en-IN")} seen. Run a search, then apply to the best ones.`;

  $("#dial-value").textContent = s.applied_today;
  $("#dial").style.setProperty("--p", Math.min(100, (s.applied_today / 45) * 100));
  $("#waiting-count").textContent = c.ask_you || "";

  const missing = $("#missing");
  missing.hidden = !s.missing.length;
  const NAMES = { current_ctc_lpa: "current CTC", expected_ctc_lpa: "expected CTC", notice_period_days: "notice period" };
  const fields = s.missing.map((m) => `<strong>${esc(NAMES[m] || m)}</strong>`).join(", ");
  missing.innerHTML = `<span>Almost ready. Before applying, add your ${fields} on the <a href="#profile">Profile</a> page.</span>`;

  $("#figures").innerHTML = [
    stat(c.applied, "Applied", "all time", "sage"),
    stat(c.ask_you, "Waiting for you", "top-tier companies", "rose"),
    stat(c.needs_manual, "Needs you", "questions it won't guess", "ochre"),
    stat(s.pending, "Matches", `score ${s.min_score}+ not tried yet`, "terra"),
    stat(s.total.toLocaleString("en-IN"), "Jobs seen", "across all sites", "ink"),
  ].join("");

  const { jobs } = await api("/api/jobs?status=applied&limit=6");
  $("#recent").innerHTML = jobs.length
    ? jobs.map(jobCard).join("")
    : `<div class="empty">No applications yet. They'll appear here as jobpilot applies.</div>`;
}

$("#search-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const sources = [...document.querySelectorAll("#search-form input:checked")].map((input) => input.value);
  if (sources.length) run({ action: "search", sources });
});

$("#apply-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run({ action: "apply", limit: Number($("#apply-limit").value) || 10 });
});

$("#dry-run").addEventListener("click", () => {
  run({ action: "dry_run", limit: Number($("#apply-limit").value) || 10 });
});

$("#stop").addEventListener("click", () => api("/api/run/stop", { method: "POST" }));

// ------------------------------------------------------------------ background tasks

let logFrom = 0;
let pollTimer = null;

async function run(body) {
  try {
    await api("/api/run", { method: "POST", body });
  } catch (error) {
    if (error.message.startsWith("busy")) setRunState(`still busy: ${error.message.slice(6)}`, true);
    else flash(error.message);
    return;
  }
  logFrom = 0;
  $("#log").textContent = "";
  // Searching and applying jump to the log; single-job actions and logins stay on this page.
  const staysHere = body.key || ["login", "schedule_on", "schedule_off"].includes(body.action);
  if (!staysHere && location.hash.slice(1) !== "overview") location.hash = "overview";
  poll();
}

function flash(message) {
  const box = $("#flash");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(flash.timer);
  flash.timer = setTimeout(() => (box.hidden = true), 6000);
}

function setRunState(text, busy) {
  $("#runstate-text").textContent = text;
  $("#runstate").classList.toggle("busy", busy);
}

function poll() {
  clearTimeout(pollTimer);
  api(`/api/run?since=${logFrom}`).then((state) => {
    if (state.lines.length) {
      const log = $("#log");
      log.textContent += (log.textContent ? "\n" : "") + state.lines.join("\n");
      log.scrollTop = log.scrollHeight;
      logFrom = state.next;
    }
    const label = state.running ? `running · ${state.task}` : state.task ? `done · ${state.task}` : "idle";
    setRunState(label, state.running);
    $("#stop").hidden = !state.running;
    document.querySelectorAll("#search-form button, #apply-form button").forEach((button) => {
      button.disabled = state.running;
    });
    if (state.running) {
      pollTimer = setTimeout(poll, 1000);
    } else if (state.task) {
      show(location.hash.slice(1) || "overview"); // refresh the numbers
    }
  });
}

// ------------------------------------------------------------------ job cards

function scoreRing(score) {
  const tone = score >= 85 ? "high" : score >= 70 ? "mid" : "low";
  return `<div class="score score--${tone}" style="--p:${score}" title="match score">${score}</div>`;
}

function actions(job) {
  if (["applied", "skipped"].includes(job.status)) return "";
  const button = (label, act, style) =>
    `<button class="btn btn--tiny ${style}" data-act="${act}" data-key="${esc(job.key)}">${label}</button>`;
  const out = [];
  if (AUTO.has(job.apply_type) && job.status !== "needs_manual") {
    out.push(button(job.top_tier ? "Approve &amp; apply" : "Apply", "apply_job", "btn--terra"));
  } else {
    out.push(button("Open", "open_job", "btn--outline"));
    out.push(button("Mark applied", "applied", "btn--sage"));
  }
  out.push(button("Skip", "skipped", "btn--outline"));
  return out.join("");
}

function jobCard(job) {
  const where = (job.locations || []).join(", ").slice(0, 60);
  const star = job.top_tier ? `<span class="star" title="top-tier: asks you first">★</span>` : "";
  const note = job.rejected
    ? `<p class="job__note warn">Not a match: ${esc(job.rejected)}</p>`
    : job.detail
      ? `<p class="job__note ${job.status === "needs_manual" ? "warn" : ""}">${esc(job.detail)}</p>`
      : `<p class="job__note">${esc(job.reasons)}</p>`;
  return `
    <div class="job">
      ${scoreRing(job.score)}
      <div class="job__main">
        <a class="job__title" href="${esc(job.url)}" target="_blank" rel="noopener">${esc(job.title)}</a>
        <div class="job__meta">
          <span>${esc(job.company)} ${star}</span>
          ${where ? `<span class="sep">·</span><span>${esc(where)}</span>` : ""}
          <span class="pill pill--source">${esc(job.source)}</span>
          <span class="pill pill--${esc(job.status)}">${STATUS[job.status] || esc(job.status)}</span>
        </div>
        ${note}
      </div>
      <div class="job__actions">${actions(job)}</div>
    </div>`;
}

function jobList(jobs, emptyText) {
  return jobs.length ? jobs.map(jobCard).join("") : `<div class="empty">${emptyText}</div>`;
}

document.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-act]");
  if (!button) return;
  const { act, key } = button.dataset;
  if (act === "applied" || act === "skipped") {
    try {
      await api(`/api/jobs/${encodeURIComponent(key)}/status`, { method: "POST", body: { status: act } });
      button.closest(".job").remove();
    } catch (error) {
      flash(error.message);
    }
    return;
  }
  button.disabled = true;
  button.textContent = act === "open_job" ? "Opened in Chrome" : "Working…";
  run({ action: act, key });
});

let filterTimer = null;

async function loadJobs() {
  const params = new URLSearchParams({
    status: $("#f-status").value,
    source: $("#f-source").value,
    q: $("#f-q").value,
    limit: 300,
  });
  const { jobs } = await api(`/api/jobs?${params}`);
  $("#jobs-count").textContent = `${jobs.length}${jobs.length === 300 ? "+" : ""} jobs`;
  $("#jobs-table").innerHTML = jobList(jobs, "Nothing here. Try another filter, or run a search.");
}

$("#filters").addEventListener("input", () => {
  clearTimeout(filterTimer);
  filterTimer = setTimeout(loadJobs, 250);
});
$("#filters").addEventListener("submit", (event) => event.preventDefault());

async function loadWaiting() {
  const [ask, manual] = await Promise.all([
    api("/api/jobs?status=ask_you"),
    api("/api/jobs?status=needs_manual"),
  ]);
  $("#ask-table").innerHTML = jobList(ask.jobs, "No top-tier jobs are waiting.");
  $("#manual-table").innerHTML = jobList(manual.jobs, "Nothing needs you right now.");
  $("#waiting-count").textContent = ask.jobs.length || "";
}

// ------------------------------------------------------------------ profile

const PROFILE_FIELDS = [
  "current_ctc_lpa", "expected_ctc_lpa", "notice_period_days", "min_score", "max_per_run",
];
const ABOUT_FIELDS = [
  "name", "email", "phone", "location", "linkedin", "github", "portfolio",
  "degree", "college", "graduation_year", "cgpa",
];
markTouched($("#about-form"));

const tags = (items) => items.map((item) => `<span class="tag">${esc(item)}</span>`).join("");

async function loadProfile() {
  const p = await api("/api/profile");
  const form = $("#profile-form");
  PROFILE_FIELDS.forEach((name) => {
    form.elements[name].value = p[name] ?? "";
  });
  const [years, months] = splitMonths(p.experience_months ?? 0);
  form.elements.exp_years.value = years;
  form.elements.exp_months.value = months;

  const about = $("#about-form");
  ABOUT_FIELDS.forEach((name) => {
    about.elements[name].value = p[name] ?? "";
    about.elements[name].classList.remove("is-auto");
    delete about.elements[name].dataset.touched;
  });

  $("#skills").innerHTML = tags(p.skills);
  $("#ask-first").innerHTML = tags(p.ask_first);
  $("#resume-state").textContent = p.resume_uploaded ? p.resume.split("/").pop() : "No resume uploaded yet";
  $("#searching").innerHTML = `
    <div class="def">
      <div><h5>Roles</h5><div class="tags">${tags(p.keywords)}</div></div>
      <div><h5>Places</h5><div class="tags">${tags(p.locations)}</div></div>
      <div><h5>Company career pages</h5><p class="muted small">${esc(p.companies.join(", "))}</p></div>
    </div>`;
}

$("#profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const body = {};
  for (const name of PROFILE_FIELDS) {
    const value = form.elements[name].value;
    body[name] = value === "" ? null : Number(value);
  }
  if (Number(form.elements.exp_months.value || 0) > 11) {
    $("#saved").textContent = "Months should be 0 to 11";
    return;
  }
  body.experience_months = joinMonths(form);
  try {
    await api("/api/profile", { method: "POST", body });
    $("#saved").textContent = "Saved to profile.yaml";
  } catch (error) {
    $("#saved").textContent = `Not saved: ${error.message}`;
  }
});

$("#about-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const body = {};
  for (const name of ABOUT_FIELDS) {
    if (name === "email") continue;
    const value = form.elements[name].value.trim();
    body[name] = ["graduation_year", "cgpa"].includes(name)
      ? (value === "" ? null : Number(value))
      : value;
  }
  try {
    await api("/api/profile", { method: "POST", body });
    $("#about-saved").textContent = "Saved";
    loadProfile();
  } catch (error) {
    $("#about-saved").textContent = `Not saved: ${error.message}`;
  }
});

document.querySelectorAll("[data-login]").forEach((button) => {
  button.addEventListener("click", () => {
    run({ action: "login", site: button.dataset.login });
    flash(`A Chrome window is opening. Log in to ${button.textContent.replace("Log in to ", "")} there, then close it.`);
  });
});

$("#schedule-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run({ action: "schedule_on", at: $("#schedule-at").value });
  flash(`Turning on the daily run at ${$("#schedule-at").value}. The result appears in the activity log.`);
});
$("#schedule-off").addEventListener("click", () => {
  run({ action: "schedule_off" });
  flash("Turning off the daily run.");
});

$("#resume-input").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const upload = new FormData();
  upload.append("file", file);
  try {
    const result = await api("/api/resume", { method: "POST", body: upload });
    await loadProfile();
    // Offer what the new resume says for the empty boxes; nothing is saved until Save.
    const filled = fillFromResume($("#about-form"), result.found || {}, { onlyEmpty: true });
    $("#resume-state").textContent = `${file.name} uploaded`;
    if (filled.length) {
      $("#about-saved").textContent = `Filled ${filled.join(", ")} from the new resume. Check, then press Save.`;
    }
  } catch (error) {
    $("#resume-state").textContent = error.message;
  }
});

// ------------------------------------------------------------------ start

(async function start() {
  me = await api("/api/me");
  renderUser();
  if (me.demo) $("#demo-banner").hidden = false;
  if (!me.onboarded) {
    showOnboarding();
    return;
  }
  show(location.hash.slice(1));
  poll();
})();
