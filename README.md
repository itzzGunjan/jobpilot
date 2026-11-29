# jobpilot

[![CI](https://github.com/itzzGunjan/jobpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/itzzGunjan/jobpilot/actions/workflows/ci.yml)

**Finds jobs that match your resume on Naukri, LinkedIn, Glassdoor, big-tech career
sites and company career pages, and applies to them for you. No AI subscription, no
paid API: matching and screening answers are plain rules running on your own computer.**

It uses your own Google Chrome with a saved login, so you log in once by hand (OTP and
captcha included) and jobpilot works like you would, at a polite pace. It never solves
captchas or hides that it is automated, and it **always asks you before applying to
top-tier companies** like Google, Meta, Amazon or Microsoft.

**Live demo: [jobpilot-demo-sxwm.onrender.com](https://jobpilot-demo-sxwm.onrender.com)**
is a read-only version with sample data. Click *Explore the live demo* to look around.
Applying is switched off there, because jobpilot applies from your own computer. It runs
on Render's free plan, so the first visit after a quiet spell takes about a minute to wake up.

---

## Contents

- [Getting started on Windows](#getting-started-on-windows)
- [Getting started on macOS](#getting-started-on-macos)
- [First-time setup in the browser (Windows and Mac)](#first-time-setup-in-the-browser)
- [Using it every day](#using-it-every-day)
- [Stopping, updating, and moving to a new computer](#stopping-updating-and-moving-to-a-new-computer)
- [If something goes wrong](#if-something-goes-wrong)
- [What stays private](#what-stays-private)
- [How it works](#how-it-works) · [Command line](#command-line) · [Google sign-in](#turning-on-continue-with-google) · [Deploying the demo](#deploying-the-demo) · [Tests](#tests)

**What you need:** a Windows or Mac computer, **Google Chrome**, an internet connection,
your **resume as a PDF**, and about 10 minutes for the first setup.

---

## Getting started on Windows

**1. Install Google Chrome**, if you don't have it: https://www.google.com/chrome

**2. Install uv.** uv is a small tool that installs Python and everything jobpilot needs
for you. Press the **Windows key**, type `PowerShell`, open it, paste this line and press
Enter:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

When it finishes, **close PowerShell**, so the next window knows about uv.

**3. Download jobpilot.** On https://github.com/itzzGunjan/jobpilot click the green
**Code** button, then **Download ZIP**. Right-click the downloaded file, choose
**Extract All**, and pick a place you'll remember, for example `Documents`.

**4. Open PowerShell inside the jobpilot folder.** Open the extracted `jobpilot` folder
(the one that contains `README.md`). Click the address bar at the top of the window, type
`powershell` and press Enter. A PowerShell window opens in that folder.

**5. Start jobpilot:**

```powershell
uv run jobpilot ui
```

The first start takes a minute or two while Python and the libraries are downloaded.
Your browser then opens **http://localhost:8765**.

> Keep this PowerShell window open while you use jobpilot. Closing it stops the app.

Now continue with [First-time setup in the browser](#first-time-setup-in-the-browser).

---

## Getting started on macOS

**1. Install Google Chrome**, if you don't have it: https://www.google.com/chrome

**2. Open Terminal.** Press **Cmd + Space**, type `Terminal`, press Enter.

**3. Install uv.** uv is a small tool that installs Python and everything jobpilot needs
for you. Paste this line and press Enter:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

When it finishes, **close Terminal (Cmd + Q) and open it again**, so it knows about uv.

**4. Download jobpilot** into your Documents folder:

```bash
cd ~/Documents
git clone https://github.com/itzzGunjan/jobpilot.git
```

If your Mac asks to install "command line developer tools", click **Install**, wait, and
run the `git clone` line again. Or download the ZIP from GitHub instead (**Code → Download
ZIP**), double-click it, and move the `jobpilot` folder to Documents.

**5. Start jobpilot:**

```bash
cd ~/Documents/jobpilot
uv run jobpilot ui
```

The first start takes a minute or two. Your browser then opens **http://localhost:8765**.

> Keep this Terminal window open while you use jobpilot. Closing it stops the app.

---

## First-time setup in the browser

These steps are the same on Windows and Mac.

**1. Create your account.** Click **Create account** and enter your name, email and a
password (at least 8 characters). Or use **Continue with Google** if it has been
[turned on](#turning-on-continue-with-google).

**2. Set up your profile.** Start by choosing your resume (PDF). jobpilot reads it on your
computer and fills in what it finds: name, phone, city, LinkedIn, GitHub, portfolio, work
experience, degree, college, graduation year and CGPA. Filled boxes are tinted green: check
them and change anything. Anything it can't read clearly is left empty for you, rather
than guessed. Then fill the rest:

| Field | Why |
|---|---|
| Name, phone, city, LinkedIn, GitHub, portfolio | Filled into application forms |
| Work experience, in years **and months** (e.g. 0 years 7 months) | Skips jobs that ask for far more than you have; answers "years" and "months of experience" questions |
| Degree, college, graduation year, CGPA | Answers education questions |
| Current CTC, expected CTC, notice period | The questions almost every employer asks |
| Roles you want (e.g. `python developer, backend developer`) | What to search for |
| Places (e.g. `bengaluru, pune, remote`) | Where to search |
| Your resume (PDF) | jobpilot reads your skills from it and uploads it with applications |

Click **Create my workspace**. Everything stays editable later on the **Profile** page;
replacing your resume there offers its details for any empty boxes.

Experience is worked out from the dates under your resume's *Experience* heading
("May 2026 - Present" counts May to this month), with overlapping jobs counted once.
Dates under *Projects* or *Education* don't count.

**3. Log in to Naukri, once.** Go to **Profile → Log in to Naukri**. A Chrome window opens.
Log in there yourself, with OTP if Naukri asks, then **close that Chrome window**.
jobpilot remembers the login; it never sees your password. Glassdoor and Indeed work the
same way and are optional.

**4. Find jobs.** Go to **Overview → Search now**. The *Activity log* shows progress. A full
search takes a few minutes. When it's done, the **Jobs** tab lists your matches, each with a
score out of 100 and the reasons behind it.

**5. Try a dry run.** On **Overview**, click **Dry run**. jobpilot goes through the best
Naukri matches **without applying**, so you can see what it would do.

**6. Apply.** Set *Applications this run* to **1**, click **Apply now**, and watch the log.
When you're happy, use a bigger number (up to 45 a day).

**7. Check what needs you.** The **Waiting** tab shows:

- **Top-tier companies** (★): jobpilot never applies to these on its own. Click
  *Approve & apply*, or *Open* to apply yourself.
- **Needs you:** a screening question jobpilot won't guess, such as "Why do you want to join
  us?". Open the job and finish it yourself.

---

## Using it every day

1. Start jobpilot:
   - **Windows:** open the jobpilot folder, type `powershell` in the address bar, then run
     `uv run jobpilot ui`.
   - **Mac:** in Terminal, run `cd ~/Documents/jobpilot` and then `uv run jobpilot ui`.
2. **Sign in** with your email and password.
3. **Overview → Search now** finds jobs posted in the last 7 days.
4. **Apply now** applies to the best new matches. Jobs you already applied to are never
   repeated.
5. Look at **Waiting** for top-tier jobs and questions that need you.

### Let it run by itself every day (scheduling)

jobpilot can search Naukri and apply to new matches **every day at a fixed time**, even
when the web app is closed. Top-tier companies still wait for your OK.

**The easy way: from the web app.** Go to **Profile → Daily autopilot**, pick a time, and
click **Turn on**. **Turn off** stops it. Each account has its own schedule.

**Or from the command line,** in the jobpilot folder:

| What you want | Command |
|---|---|
| Run every day at 10:30 | `uv run jobpilot schedule --at 10:30` |
| Run every day at 9 pm | `uv run jobpilot schedule --at 21:00` |
| Change the time | run the same command with the new time (it replaces the old one) |
| Turn it off | `uv run jobpilot schedule --off` |
| Schedule a web-app account | `uv run jobpilot schedule --at 10:30 --email you@example.com` |
| Turn off a web-app account's schedule | `uv run jobpilot schedule --off --email you@example.com` |
| Run it once now, the same way the schedule does | `uv run jobpilot run` (or `uv run jobpilot run --email you@example.com`) |

Without `--email`, the schedule uses the command-line profile (`profile.yaml` in the
jobpilot folder). With `--email`, it uses that web-app account's own profile, jobs and
Naukri login.

**What happens at that time:**
1. jobpilot searches Naukri for new jobs.
2. It applies to the best new matches, up to your *applications per run* and at most 45 a
   day.
3. It writes everything to the log, and the results show up in the web app.

**Where it lives on each computer:**

| | Windows | macOS |
|---|---|---|
| Runs with | Task Scheduler (task named `jobpilot-…`) | launchd (`~/Library/LaunchAgents/com.jobpilot-….plist`) |
| Needs | the computer on and you signed in to Windows | the Mac on (asleep is fine if it's plugged in; it runs when it wakes) |
| Check it | open **Task Scheduler** and look for `jobpilot-…` | `launchctl list \| grep jobpilot` |
| Log | `data/daily.log` (web accounts: `data/users/<id>/data/daily.log`) | same |

On Linux, `jobpilot schedule` prints a ready-made line for `crontab -e`.

---

## Stopping, updating, and moving to a new computer

**Stop jobpilot:** in its PowerShell or Terminal window, press **Ctrl + C**.

**Update to the latest version:**

- **Mac (installed with git clone):** `cd ~/Documents/jobpilot` and then `git pull`.
- **Windows or ZIP:** download the new ZIP and extract it. Then **copy the `data` folder**
  from your old jobpilot folder into the new one. It holds your account, jobs and logins.

**New computer:** install as above, then copy your old `data` folder into the new jobpilot
folder.

---

## If something goes wrong

| What you see | What to do |
|---|---|
| `uv` is not recognized / command not found | Close PowerShell or Terminal and open it again. If it still fails, repeat the uv install step. |
| The browser didn't open | Open **http://localhost:8765** yourself. |
| "address already in use" | jobpilot is already running in another window. Use that one, or start on another port: `uv run jobpilot ui --port 8780`. |
| "Not logged in to Naukri" in the log | **Profile → Log in to Naukri** and log in again. Naukri sometimes logs people out. |
| "Before applying, add your current CTC…" | Fill those fields on the **Profile** page and click **Save changes**. |
| A job stays in **Needs you** | jobpilot met a question it won't guess. Open the job and finish it yourself. |
| "Google sign-in isn't set up" | Use email and password, or [turn Google on](#turning-on-continue-with-google). |
| Glassdoor asks "are you human?" | Tick the box in the Chrome window. jobpilot never tries to get around these checks. |
| Something odd happened on a job site | Screenshots and page copies are saved in `data/debug/` (or `data/users/<id>/data/debug/`). |

---

## What stays private

- Everything stays **on your computer**: your account, profile, resume, applications and
  job-site logins, in the `data/` folder.
- jobpilot **never sees your job-site passwords**. You log in yourself in the Chrome window it
  opens, and only the browser's normal "stay logged in" cookie is kept.
- Account passwords are stored as salted scrypt hashes, never as plain text.
- Several people can use one jobpilot. Each account has its own private workspace
  (`data/users/<id>/`), and nobody can see anyone else's data.
- **Share jobpilot through GitHub, not by zipping your folder.** Your `data/` folder and
  `profile.yaml` hold your logins and personal details, and they're excluded from GitHub on
  purpose.

---

## How it works

### What it does on each site

| Site | Finds jobs | Applies |
|---|---|---|
| **Naukri** | search pages (the JSON the site itself loads) | **automatically** on "Apply on Naukri" jobs, answering the screening chatbot from your profile |
| **Company career pages** on Greenhouse, Lever, Ashby, SmartRecruiters (Razorpay, Groww, CRED, Meesho, Zeta, Paytm, Freshworks, Swiggy, Sarvam, ...) | official public job-board APIs | fills the whole form and uploads your resume; you check it and press Submit |
| **Glassdoor** | search page | Easy Apply jobs: fills the Indeed application steps; you submit |
| **LinkedIn** | public job search | not automated (LinkedIn restricts accounts that use bots); jobpilot opens each match for you |
| **Amazon, Google, Microsoft** | Amazon's job API; Google and Microsoft career pages | top-tier: jobpilot asks you, then opens the job for you to apply |

**Top-tier companies are never applied to without asking you.** The `ask_first` list
(Google, Meta, Amazon, Apple, Netflix, Microsoft, Nvidia, Adobe, Uber, Atlassian, Stripe,
Databricks, OpenAI, Anthropic, Flipkart, ...) is checked before every application on every
site.

### How it decides what to apply to

Each job gets a score out of 100, with no AI model involved:

- **Skills (50):** your skills are read from your resume PDF, using a vocabulary of about
  90 tech skills and their aliases (k8s = Kubernetes, LLMs = LLM, ...).
- **Title (25):** does the title match the roles you want?
- **Experience (15):** does the required range fit your years?
- **Location (10):** is it somewhere you want to work?

Some jobs are always rejected, whatever the score:

- senior, lead or manager titles
- jobs asking for many more years than you have
- jobs abroad
- jobs whose title and skills don't fit your profile

Only jobs at or above the minimum score (default 60, changeable on the Profile page) are
applied to.

Screening questions such as notice period, CTC, years with Python, relocation, CGPA and
graduation year are answered from your profile. Questions it doesn't recognise are **never
guessed**.

### Limits and good manners

- Naukri allows about 50 applications a day. jobpilot stops at 45 and waits 15–40 seconds
  between applications.
- Job sites change their pages. If an apply flow stops working, look in `data/debug/`.
- Automating your own account is against some sites' terms. jobpilot keeps volume low,
  only applies to jobs that really match you, and leaves LinkedIn alone. You are
  responsible for how you use it.

---

## Command line

Everything in the web app also works from the terminal, using `profile.yaml` in the
jobpilot folder (create it with `uv run jobpilot init`):

```bash
uv run jobpilot check                      # skills read from your resume, missing details
uv run jobpilot login naukri               # log in once (also: glassdoor, indeed)
uv run jobpilot search                     # all sites; prints the best matches
uv run jobpilot apply --dry-run            # Naukri: go through the jobs without applying
uv run jobpilot apply --limit 5            # Naukri: apply to the top 5
uv run jobpilot apply --source companies   # career pages: fills forms, you press Submit
uv run jobpilot apply --source glassdoor   # Glassdoor Easy Apply
uv run jobpilot review                     # top-tier jobs + LinkedIn / big-tech matches
uv run jobpilot rescore                    # score saved jobs again after editing profile.yaml
uv run jobpilot report                     # HTML report: applied, needs you, pending
uv run jobpilot ui                         # the web app on http://localhost:8765
uv run jobpilot schedule --at 10:30        # search + apply on Naukri every day (--off to stop)
```

If you sign up in the web app with the same email as in `profile.yaml`, the web app opens
that same folder, with all your jobs and history.

---

## Turning on "Continue with Google"

Optional and free; email sign-up works without it.

1. Go to https://console.cloud.google.com with your Google account and create a project.
2. Open **Google Auth Platform** (search for it at the top) → **Get started**. Enter the
   app name and your email, choose **External**, and finish.
3. Under **Audience → Test users**, add the Google accounts that may sign in. Or click
   **Publish app** to allow anyone.
4. Under **Clients → Create client**, choose **Web application** and add this authorized
   redirect URI: `http://localhost:8765/auth/google/callback`
5. Copy the **Client ID** and **Client secret** into a `.env` file in the jobpilot folder:

   ```bash
   cp .env.example .env        # Windows: copy .env.example .env
   ```

   ```
   GOOGLE_CLIENT_ID=paste-the-client-id
   GOOGLE_CLIENT_SECRET=paste-the-client-secret
   ```

6. Start jobpilot again. It prints `Google sign-in: on`.

`.env` is excluded from GitHub, so the secret stays on your computer. To share Google
sign-in with a friend, send them the two values privately; never put them on GitHub.

---

## Deploying the demo

The public demo is the same app in read-only mode (`JOBPILOT_DEMO=1`), with sample data and
no sign-ups. On [render.com](https://render.com), choose **New → Blueprint** and pick this
repository. `render.yaml` builds the `Dockerfile`, and the free plan is enough. Free
instances sleep when idle, so the first visit can take about a minute.

---

## CI/CD

Every push to `main` and every pull request runs [GitHub Actions](.github/workflows/ci.yml):

1. **Lint:** `ruff check` on the code and tests.
2. **Tests on Linux, Windows and macOS** (`pytest`), so the Windows guide stays true.
3. **Docker:** builds the demo image, starts it, and checks that `/healthz`, the demo login
   and the sample dashboard answer.

**CD:** Render redeploys the public demo **only after all of these pass**
(`autoDeployTrigger: checksPass` in `render.yaml`). A red build never reaches the live demo.

## Tests

```bash
uv run pytest   # 87 tests: matching, answers, accounts, privacy between users, the demo,
                # and the apply flows in headless Chrome against fake Naukri and Greenhouse pages
```
