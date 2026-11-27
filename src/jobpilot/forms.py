"""Fill any job application form (Greenhouse, Lever, Ashby, Indeed/Glassdoor Easy Apply)
from your profile: read each field's label, decide the value, fill it. Required fields
it can't answer are reported instead of being guessed."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from playwright.sync_api import Frame, Locator, Page

from jobpilot.answers import answer, best_option
from jobpilot.config import Profile

LABEL_JS = """el => {
  const clean = t => (t || '').replace(/\\s+/g, ' ').trim();
  if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
  const by = el.getAttribute('aria-labelledby');
  if (by) { const t = by.split(' ').map(id => document.getElementById(id)?.innerText).join(' ');
            if (clean(t)) return clean(t); }
  if (el.labels && el.labels.length) return clean(el.labels[0].innerText);
  const box = el.closest(
    'fieldset, [class*=field], [class*=question], [class*=Question], label, li, .form-group');
  if (box) { const legend = box.querySelector('legend, label, [class*=label], [class*=Label]');
             if (legend && clean(legend.innerText)) return clean(legend.innerText).slice(0, 300);
             return clean(box.innerText).slice(0, 300); }
  return clean(el.getAttribute('placeholder') || el.getAttribute('name') || '');
}"""

FIELDS = "input:not([type=hidden]):not([type=submit]):not([type=button]), textarea, select"
DONE_TEXT = re.compile(
    r"application (has been |was )?(submitted|received|sent)|thank(s| you) for (applying|"
    r"your application|your interest)|successfully applied|you('| ha)ve applied", re.I)
SUBMIT = re.compile(r"^\s*(submit( (your )?application)?|send application|apply( now)?)\s*$", re.I)
NEXT = re.compile(r"^\s*(continue|next|review( your application)?|save and continue)\s*$", re.I)


@dataclass
class FillResult:
    filled: list[str] = field(default_factory=list)
    unknown_required: list[str] = field(default_factory=list)


def _value_for(label: str, kind: str, profile: Profile, mine: set[str]) -> str | None:
    lab = label.lower()
    p = profile
    direct = [
        (r"first name|given name", p.first_name),
        (r"last name|surname|family name", p.last_name),
        (r"^(full )?name\b|your name|candidate name|\bname\s*\*?$", p.name),
        (r"e-?mail", p.email),
        (r"phone|mobile|contact number", p.phone),
        (r"linkedin", p.linkedin),
        (r"github", p.github),
        (r"portfolio|personal (web)?site|website|other (link|url)", p.portfolio or p.github),
        (r"current (company|employer)|^company$|organi[sz]ation", p.current_company),
        (r"(current )?(location|city)", p.location),
    ]
    for pattern, value in direct:
        if re.search(pattern, lab) and value:
            return value
    if kind == "email":
        return p.email
    if kind == "tel":
        return p.phone
    return answer(label, profile, mine)


def _required(el: Locator, label: str) -> bool:
    return bool(el.evaluate("e => e.required || e.getAttribute('aria-required') === 'true'")) \
        or label.rstrip().endswith("*")


def fill(scope: Page | Frame, profile: Profile, mine: set[str]) -> FillResult:
    result = FillResult()
    seen_groups: set[str] = set()
    fields = scope.locator(FIELDS)
    for i in range(fields.count()):
        el = fields.nth(i)
        label = "?"
        try:
            if not el.is_visible() and el.get_attribute("type") != "file":
                continue
            kind = (el.get_attribute("type") or el.evaluate("e => e.tagName")).lower()
            label = el.evaluate(LABEL_JS)
            if kind == "file":
                if re.search(r"resume|cv|curriculum", f"{label} {el.get_attribute('name')}", re.I):
                    el.set_input_files(str(profile.resume_pdf))
                    result.filled.append("resume")
                continue
            if kind in ("radio", "checkbox"):
                name = el.get_attribute("name") or label
                if name in seen_groups:
                    continue
                seen_groups.add(name)
                _choose(scope, el, name, kind, profile, mine, result)
                continue
            if kind == "select":
                _select(el, label, profile, mine, result)
                continue
            if el.input_value():
                continue
            value = _value_for(label, kind, profile, mine)
            if value is None:
                if _required(el, label):
                    result.unknown_required.append(label)
                continue
            el.fill(str(value))
            if el.get_attribute("role") == "combobox":  # react-select style dropdowns
                scope.wait_for_timeout(600)
                el.press("Enter")
            result.filled.append(label[:60])
        except Exception as exc:  # one odd field shouldn't stop the whole form
            result.unknown_required.append(f"{label} ({exc!r:.60})")
    return result


def _choose(scope, el: Locator, name: str, kind: str, profile, mine, result: FillResult) -> None:
    group = scope.locator(f"input[type={kind}][name=\"{name}\"]") if el.get_attribute("name") \
        else el
    question = el.evaluate("""e => { const f = e.closest('fieldset, [role=radiogroup], [class*=question]');
        const l = f && f.querySelector('legend, [class*=label], label');
        return (l ? l.innerText : (f ? f.innerText : '')).replace(/\\s+/g,' ').trim().slice(0, 300); }""")
    options = [group.nth(j).evaluate(
        "e => (e.labels && e.labels[0] ? e.labels[0].innerText : e.value || '').trim()")
        for j in range(group.count())]
    if any(group.nth(j).is_checked() for j in range(group.count())):
        return
    if kind == "checkbox" and group.count() == 1 and re.search(
            r"agree|consent|acknowledge|confirm|accept|terms|privacy", f"{question} {options[0]}", re.I):
        group.nth(0).check()
        result.filled.append(question[:60] or options[0][:60])
        return
    reply = answer(question, profile, mine)
    idx = best_option(reply, options) if reply else None
    if idx is None:
        if _required(group.nth(0), question):
            result.unknown_required.append(question or name)
        return
    group.nth(idx).check()
    result.filled.append(f"{question[:50]} -> {options[idx][:20]}")


def _select(el: Locator, label: str, profile, mine, result: FillResult) -> None:
    if el.evaluate("e => e.selectedIndex > 0"):
        return
    options = el.evaluate("e => Array.from(e.options).map(o => o.text.trim())")
    reply = _value_for(label, "select", profile, mine)
    idx = best_option(reply, options[1:]) if reply else None  # option 0 is usually "Select..."
    if idx is None:
        if _required(el, label):
            result.unknown_required.append(label)
        return
    el.select_option(index=idx + 1)
    result.filled.append(f"{label[:50]} -> {options[idx + 1][:20]}")


def button(scope: Page | Frame, pattern: re.Pattern[str]) -> Locator | None:
    buttons = scope.locator("button, input[type=submit], [role=button]")
    for i in range(buttons.count()):
        b = buttons.nth(i)
        try:
            text = b.inner_text() if b.evaluate("e => e.tagName") != "INPUT" else b.input_value()
            if b.is_visible() and pattern.match(text or "") and b.is_enabled():
                return b
        except Exception:
            continue
    return None


def submitted(scope: Page | Frame) -> bool:
    try:
        return bool(DONE_TEXT.search(scope.locator("body").inner_text(timeout=3000)))
    except Exception:
        return False
