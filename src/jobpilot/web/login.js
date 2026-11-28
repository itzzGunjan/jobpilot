// Sign in / create account.

const $ = (selector) => document.querySelector(selector);

const COPY = {
  login: {
    title: "Welcome back",
    sub: "Sign in to see your matches and applications.",
    submit: "Sign in",
    autocomplete: "current-password",
  },
  signup: {
    title: "Create your account",
    sub: "Free, private, and set up in two minutes.",
    submit: "Create account",
    autocomplete: "new-password",
  },
};

const ERRORS = {
  google_not_configured: "Google sign-in isn't set up on this computer yet. Use email for now.",
  google_cancelled: "Google sign-in was cancelled. Try again, or use email.",
  google_failed: "Google sign-in didn't work. Try again in a moment.",
  google_unverified: "That Google account's email isn't verified.",
};

let mode = location.hash === "#signup" ? "signup" : "login";

function setMode(next) {
  mode = next;
  const copy = COPY[mode];
  document.querySelectorAll(".segmented button").forEach((button) => {
    const on = button.dataset.mode === mode;
    button.classList.toggle("on", on);
    button.setAttribute("aria-selected", String(on));
  });
  $("#auth-title").textContent = copy.title;
  $("#auth-sub").textContent = copy.sub;
  $("#submit").textContent = copy.submit;
  $("#name-field").hidden = mode !== "signup";
  $("#auth-form").elements.password.autocomplete = copy.autocomplete;
  showError("");
  history.replaceState(null, "", mode === "signup" ? "#signup" : location.pathname + location.search);
}

function showError(message) {
  const error = $("#error");
  error.textContent = message;
  error.hidden = !message;
}

document.querySelectorAll(".segmented button").forEach((button) => {
  button.addEventListener("click", () => setMode(button.dataset.mode));
});

$("#auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const body = {
    email: form.elements.email.value.trim(),
    password: form.elements.password.value,
    name: form.elements.name.value.trim(),
  };
  if (!body.email || !body.password) return showError("Enter your email and password.");
  if (mode === "signup" && body.password.length < 8) return showError("Use a password of at least 8 characters.");

  const submit = $("#submit");
  submit.disabled = true;
  submit.textContent = mode === "signup" ? "Creating your account…" : "Signing in…";
  try {
    const response = await fetch(`/auth/${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = Array.isArray(data.detail) ? "Please check the form." : data.detail;
      throw new Error(detail || "Something went wrong.");
    }
    location.href = "/";
  } catch (error) {
    showError(error.message);
    submit.disabled = false;
    submit.textContent = COPY[mode].submit;
  }
});

// Google availability, demo mode, and errors coming back from the Google flow.
fetch("/auth/config").then((r) => r.json()).then(({ google, demo }) => {
  if (demo) {
    $("#auth-normal").hidden = true;
    $("#demo-box").hidden = false;
    $("#demo-enter").addEventListener("click", async () => {
      $("#demo-enter").disabled = true;
      $("#demo-enter").textContent = "Opening the demo…";
      await fetch("/auth/demo", { method: "POST" });
      location.href = "/";
    });
    return;
  }
  if (!google) {
    $("#google").classList.add("is-disabled");
    $("#google").addEventListener("click", (event) => {
      event.preventDefault();
      $("#google-hint").hidden = false;
    });
  }
});

const errorCode = new URLSearchParams(location.search).get("error");
setMode(mode);
if (errorCode) showError(ERRORS[errorCode] || "Sign-in didn't work. Try again.");
