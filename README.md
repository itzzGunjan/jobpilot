# jobpilot

**Finds jobs that match your resume on Naukri, LinkedIn, Glassdoor, big-tech career
sites and company career pages, and applies to them for you. No AI subscription, no
paid API: matching and screening answers are plain rules running on your laptop.**

It uses your own Google Chrome with a saved login, so you log in once by hand (OTP and
captcha included) and jobpilot works like you would, at a polite pace. It never solves
captchas or hides that it is automated.

## Live demo

A read-only demo with sample data runs at **(link coming after the first deploy)**. Click
"Explore the live demo" to look around. Applying is switched off there, because jobpilot
applies from your own computer.

Deploy your own (free): on [render.com](https://render.com) choose **New → Blueprint**, then
pick this repository. `render.yaml` builds the `Dockerfile` and starts the demo
(`JOBPILOT_DEMO=1`). Free instances sleep when idle, so the first visit can take about a
minute.

## What it does on each site

| Site | Finds jobs | Applies |
|---|---|---|
| **Naukri** | search pages (the JSON the site itself loads) | **automatically** on "Apply on Naukri" jobs, answering the screening chatbot from your profile |
| **Company career pages** on Greenhouse, Lever, Ashby, SmartRecruiters (Razorpay, Groww, CRED, Meesho, Zeta, Paytm, Freshworks, Swiggy, Sarvam, ...) | official public job-board APIs | fills the whole form, uploads your resume; you check it and press Submit (`--auto-submit` presses it too) |
| **Glassdoor** | search page | Easy Apply jobs: fills the Indeed application steps; you submit |
| **LinkedIn** | public job search | not automated (LinkedIn restricts accounts that use bots); `jobpilot review` opens each match for you |
| **Amazon, Google, Microsoft** | Amazon's job API; Google and Microsoft career pages | they're top-tier: jobpilot asks you, then opens the job for you to apply |

**Top-tier companies are never applied to without asking you.** The `ask_first` list in
`profile.yaml` (Google, Meta, Amazon, Apple, Netflix, Microsoft, Nvidia, Adobe, Uber,
Atlassian, Stripe, Databricks, OpenAI, Anthropic, Flipkart, ...) is checked before every
application on every site. Run by hand, jobpilot stops and asks "Apply to this one?". Run
on the daily schedule, it queues them and shows a Mac notification; `jobpilot review`
goes through them.

## How it decides what to apply to

Each job gets a score out of 100. There's no AI model involved:

- **Skills (50):** your skills are read from your resume PDF, using a vocabulary of about
  90 tech skills and their aliases (k8s = Kubernetes, LLMs = LLM, ...).
- **Title (25):** does the title match the roles you want?
- **Experience (15):** does the required range fit your years?
- **Location (10):** is it somewhere you want to work?

Hard "no"s happen whatever the score:
- senior, lead or manager titles
- jobs asking for many more years than you have
- jobs abroad
- jobs whose title and skills don't fit your profile

Only jobs at or above `min_score` (default 60) are applied to.

Screening questions such as notice period, CTC, years with Python, relocation, CGPA and
graduation year are answered from your profile. Questions it doesn't recognise ("Describe
a challenge you faced") are **never guessed**: the job is marked *needs you* with the
exact question.

## Setup

```bash
uv sync
uv run jobpilot init          # creates profile.yaml: fill in your details
uv run jobpilot check         # shows the skills it read from your resume
uv run jobpilot login naukri  # log in once in the Chrome window (also: glassdoor, indeed)
```

## Use

```bash
uv run jobpilot search                     # all sites; prints the best matches
uv run jobpilot apply --dry-run            # Naukri: go through the jobs without applying
uv run jobpilot apply --limit 5            # Naukri: apply to the top 5
uv run jobpilot apply --source companies   # career pages: fills forms, you press Submit
uv run jobpilot apply --source glassdoor   # Glassdoor Easy Apply
uv run jobpilot review                     # top-tier jobs + LinkedIn / big-tech matches
uv run jobpilot report                     # HTML report: applied, needs you, pending
uv run jobpilot ui                         # web interface on http://localhost:8765
uv run jobpilot schedule --at 10:30        # search + apply on Naukri every day
```

Everything is stored in `data/jobpilot.db`, so a job is never applied to twice. When
something unexpected happens on a page, a screenshot and the page's HTML go to
`data/debug/`.

## Web app, accounts and Google sign-in

`jobpilot ui` starts the web app at http://localhost:8765. People **sign up with Google
or with email and a password**. Each account gets its own private workspace in
`data/users/<id>/`: profile, resume, jobs database, application history and browser
login. Nobody can see anyone else's data. New accounts go through a short onboarding
(details, CTC, notice period, roles, places, resume upload).

If you already use jobpilot from the command line, sign up with the email in your
`profile.yaml`. The web app then opens your existing folder, with all your jobs and history.

**Turning on "Continue with Google"** (one time, free):

1. Go to https://console.cloud.google.com and create a project.
2. In **APIs & Services → OAuth consent screen**, choose *External*, fill in the app
   name and your email, and add yourself (and friends) as test users.
3. In **Credentials → Create credentials → OAuth client ID**, choose *Web application*
   and add the redirect URI `http://localhost:8765/auth/google/callback`.
4. Copy `.env.example` to `.env`, paste the two values, and start the app:

```bash
cp .env.example .env      # then fill in GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET
uv run jobpilot ui        # prints "Google sign-in: on"
```

`.env` is git-ignored, so the secret never goes to GitHub.

Without them, email sign-up still works and the Google button explains that it's off.
Passwords are stored as salted scrypt hashes. Sessions are signed cookies, with the key
in `data/secret.key`.

**Sharing it with others:** `uv run jobpilot ui --host 0.0.0.0` lets people on your
network use it. The applying itself runs in Chrome **on the computer running jobpilot**,
so each person logs in to Naukri in that browser. For a public website the browser part
would need to run on each person's own computer (a future desktop helper or extension).

The dashboard, in a beige style:

- **Overview:** figures, search and apply buttons, and a live log of the running task.
- **Jobs:** filter by status, site or text; Apply, or Approve & apply for top-tier (★) companies; Open and Mark applied for jobs you apply to yourself.
- **Waiting for you:** top-tier jobs held for your OK, and applications that hit a question jobpilot won't guess.
- **Profile:** CTC, notice period, experience and match score, saved back to `profile.yaml` with its comments kept.

Searching and applying run as the normal `jobpilot` command in the background, one at a time. That process has no terminal, so top-tier companies are only ever applied to when you click Approve.

## Limits and good manners

- Naukri allows about 50 applications a day; jobpilot stops at 45 and waits 15–40 s
  between applications.
- Sites change their pages. If an apply flow stops working, look in `data/debug/`.
- Automating your own account is against some sites' terms. jobpilot keeps volume low,
  only applies to jobs that really match you, and leaves LinkedIn alone. You are
  responsible for how you use it.

## Tests

```bash
uv run pytest   # 69 tests: matching, answers, tracker, and the apply flows run in
                # headless Chrome against fake Naukri-chatbot and Greenhouse-style pages
```
