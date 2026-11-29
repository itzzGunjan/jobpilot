"""The apply flows against small fake pages that behave like Naukri's chatbot and a
Greenhouse/Indeed form. Runs in headless Chrome; skipped if Chrome isn't installed."""

import shutil
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from jobpilot import applier
from jobpilot.match import Job
from jobpilot.sources import naukri

CHROME = Path("/Applications/Google Chrome.app")
pytestmark = pytest.mark.skipif(not CHROME.exists() and not shutil.which("google-chrome"),
                                reason="needs Google Chrome")

NAUKRI_PAGE = """<html><body>
<h1>Python Developer</h1><button id="apply-button">Apply</button>
<div id="drawer" class="chatbot_DrawerContentWrapper" style="display:none">
  <ul id="msgs"></ul><div class="ssrc__radio-btn-container" id="opts"></div>
  <div class="textArea" contenteditable="true" id="box" style="min-height:20px;border:1px solid"></div>
  <div class="sendMsg" id="send">Save</div>
</div>
<script>
const qs = QUESTIONS; let i = 0; window.answers = [];
function ask() {
  if (i >= qs.length) { document.body.insertAdjacentHTML('beforeend',
    '<div class="toast">You have successfully applied to Python Developer</div>'); return; }
  const q = qs[i];
  msgs.insertAdjacentHTML('beforeend', `<li class="botItem"><div class="botMsg"><span>${q.q}</span></div></li>`);
  opts.innerHTML = ''; box.style.display = q.opts ? 'none' : 'block';
  (q.opts || []).forEach((o, k) => opts.insertAdjacentHTML('beforeend',
    `<input type="radio" name="r" id="o${k}" value="${o}"><label for="o${k}">${o}</label>`));
}
document.getElementById('apply-button').onclick = () => { drawer.style.display = 'block'; setTimeout(ask, 200); };
send.onclick = () => {
  const q = qs[i]; let a;
  if (q.opts) { const c = document.querySelector('input[name=r]:checked'); if (!c) return; a = c.value; }
  else { a = box.innerText.trim(); if (!a) return; box.innerText = ''; }
  window.answers.push(a); i++; setTimeout(ask, 300);
};
</script></body></html>"""

FORM_PAGE = """<html><body><form id="f" onsubmit="event.preventDefault();
  document.body.innerHTML = '<h1>Thank you for applying!</h1>'">
<section id="s1">
  <label for="first_name">First Name *</label><input id="first_name" required>
  <label for="last_name">Last Name *</label><input id="last_name" required>
  <label for="email">Email *</label><input id="email" type="email" required>
  <label for="phone">Phone</label><input id="phone" type="tel">
  <label for="resume">Resume/CV *</label><input id="resume" type="file" required>
  MULTISTEP
</section>
<section id="s2" STEP2STYLE>
  <label for="li">LinkedIn Profile</label><input id="li">
  <fieldset><legend>Are you willing to relocate? *</legend>
    <label><input type="radio" name="reloc" value="yes" required>Yes</label>
    <label><input type="radio" name="reloc" value="no">No</label></fieldset>
  <label for="np">Notice period *</label>
  <select id="np" required><option>Select...</option><option>Immediate</option>
    <option>30 days</option><option>60 days</option></select>
  EXTRA
  <label><input type="checkbox" name="consent" required> I agree to the privacy policy</label>
  <button type="submit">Submit Application</button>
</section></form></body></html>"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        yield b
        b.close()


def write(tmp_path: Path, name: str, html: str) -> str:
    f = tmp_path / name
    f.write_text(html, encoding="utf-8")
    return f.as_uri()


def naukri_job(url: str) -> Job:
    return Job(source="naukri", job_id="1", title="Python Developer", company="X", url=url,
               apply_type="naukri")


def test_naukri_chatbot_answers_and_applies(browser, tmp_path, profile, mine):
    questions = ('[{"q": "What is your notice period?"}, '
                 '{"q": "Are you willing to relocate?", "opts": ["Yes", "No"]}, '
                 '{"q": "How many years of experience do you have in Python?"}]')
    url = write(tmp_path, "job.html", NAUKRI_PAGE.replace("QUESTIONS", questions))
    page = browser.new_page()
    status, detail = naukri.apply(page, naukri_job(url), profile, mine)
    assert (status, detail) == ("applied", "answered 3 question(s)")
    assert page.evaluate("window.answers") == ["30 days", "Yes", "0.5"]


def test_naukri_unknown_question_is_left_for_you(browser, tmp_path, profile, mine):
    url = write(tmp_path, "job.html",
                NAUKRI_PAGE.replace("QUESTIONS", '[{"q": "Describe your biggest weakness"}]'))
    status, detail = naukri.apply(browser.new_page(), naukri_job(url), profile, mine)
    assert status == "needs_manual" and "weakness" in detail


def test_naukri_external_and_dry_run(browser, tmp_path, profile, mine):
    ext = write(tmp_path, "ext.html", '<button id="company-site-button">Apply on company site</button>')
    assert naukri.apply(browser.new_page(), naukri_job(ext), profile, mine)[0] == "external"
    url = write(tmp_path, "job.html", NAUKRI_PAGE.replace("QUESTIONS", "[]"))
    page = browser.new_page()
    assert naukri.apply(page, naukri_job(url), profile, mine, dry_run=True)[0] == "dry_run"
    assert page.locator(".toast").count() == 0  # nothing was clicked


def form_job(url: str) -> Job:
    return Job(source="greenhouse", job_id="g1", title="Software Engineer", company="Y",
               url=url, apply_type="greenhouse", apply_url=url)


def form_page(extra: str = "", multistep: bool = False) -> str:
    return (FORM_PAGE.replace("EXTRA", extra)
            .replace("MULTISTEP", '<button type="button" onclick="s1.hidden=true;s2.hidden=false">'
                                  "Continue</button>" if multistep else "")
            .replace("STEP2STYLE", "hidden" if multistep else ""))


@pytest.mark.parametrize("multistep", [False, True])
def test_form_is_filled_and_submitted(browser, tmp_path, profile, mine, multistep):
    url = write(tmp_path, "form.html", form_page(multistep=multistep))
    ctx = browser.new_context()
    status, detail, page = applier.apply(ctx, form_job(url), profile, mine,
                                         auto_submit=True, dry_run=False)
    assert status == "applied", detail
    assert "Thank you for applying" in page.content()


def test_form_values(browser, tmp_path, profile, mine):
    url = write(tmp_path, "form.html", form_page())
    ctx = browser.new_context()
    status, _, page = applier.apply(ctx, form_job(url), profile, mine,
                                    auto_submit=False, dry_run=False)
    assert status == "review"  # filled, waiting for you to press Submit
    assert page.input_value("#first_name") == "Test"
    assert page.input_value("#email") == "test@example.com"
    assert page.input_value("#phone") == "+91 90000 00000"
    assert page.eval_on_selector("#resume", "e => e.files[0].name") == "resume.pdf"
    assert page.is_checked("input[value=yes]")
    assert page.eval_on_selector("#np", "e => e.value") == "30 days"
    assert page.is_checked("input[name=consent]")


def test_form_with_unanswerable_required_question(browser, tmp_path, profile, mine):
    extra = '<label for="why">Why do you want to join us? *</label><textarea id="why" required></textarea>'
    url = write(tmp_path, "form.html", form_page(extra))
    status, detail, _ = applier.apply(browser.new_context(), form_job(url), profile, mine,
                                      auto_submit=True, dry_run=False)
    assert status == "needs_manual" and "Why do you want to join us" in detail
