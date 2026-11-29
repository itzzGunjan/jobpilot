"""Answer screening questions ("What is your notice period?", "Years of experience in
Python?") from your profile, with plain rules. Unknown questions return None, and the
application is left for you to finish by hand rather than guessing."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from jobpilot import skills as skill_vocab
from jobpilot.config import Profile


def _years(value: float) -> str:
    return f"{round(value, 1):g}"  # 7 months -> "0.6"


def answer(question: str, profile: Profile, mine: set[str]) -> str | None:
    q = question.lower().strip()

    # Your own rules in profile.yaml win over the built-in ones.
    for rule in profile.answers:
        if re.search(rule.pattern, q, re.IGNORECASE):
            return rule.answer

    p = profile
    if re.search(r"notice period|join(ing)? (us )?(in|within)|how soon can you join|"
                 r"earliest .*join|serving notice|join immediately|immediate(ly)? join", q):
        if p.notice_period_days is None:
            return None
        days = p.notice_period_days
        if re.search(r"immediate", q):
            return "Yes" if days <= 15 else "No"
        return f"{days}" if re.search(r"\bdays?\b|number", q) else f"{days} days"
    if re.search(r"expected (ctc|salary|compensation|package)|salary expectation", q):
        return None if p.expected_ctc_lpa is None else _lakhs(p.expected_ctc_lpa, q)
    if re.search(r"current (ctc|salary|compensation|package)|present (ctc|salary)", q):
        return None if p.current_ctc_lpa is None else _lakhs(p.current_ctc_lpa, q)
    if re.search(r"months? of (total |relevant |work )?experience|experience in months|"
                 r"how many months", q):
        asked = skill_vocab.extract(q) | skill_vocab.extract(q, trusted_list=True)
        asked.discard("llm evaluation")
        if asked and not (asked & mine):
            return "0"
        return str(p.experience_months or 0)
    if re.search(r"(how many|total|overall|number of) years|years of (total |relevant |work )?"
                 r"experience|experience in years|total experience|work experience", q):
        # "Years of experience in X": your total if X is one of your skills, else 0.
        asked = skill_vocab.extract(q) | skill_vocab.extract(q, trusted_list=True)
        asked.discard("llm evaluation")  # "evaluation" etc. are not what's being asked
        if asked and not (asked & mine):
            return "0"
        return _years(p.experience_years)
    if re.search(r"current (location|city)|where are you (currently )?(based|located)|"
                 r"which city", q):
        return p.location
    if re.search(r"relocat", q):
        return "Yes" if p.willing_to_relocate else "No"
    if re.search(r"linkedin", q):
        return p.linkedin or None
    if re.search(r"github", q):
        return p.github or None
    if re.search(r"portfolio|website", q):
        return p.portfolio or p.github or None
    if re.search(r"highest (qualification|education|degree)|qualification", q):
        return p.highest_qualification or p.degree or None
    if re.search(r"graduat|passing year|year of passing|batch", q):
        return str(p.graduation_year) if p.graduation_year else None
    if re.search(r"cgpa|gpa|percentage|aggregate", q):
        return f"{p.cgpa:g}" if p.cgpa is not None else None
    if re.search(r"college|university|institute", q):
        return p.college or None
    if re.search(r"current (company|employer|organi[sz]ation)", q):
        return p.current_company or None
    if re.search(r"current (designation|title|role)", q):
        return p.current_title or None
    if re.search(r"date of birth|\bdob\b", q):
        return p.date_of_birth
    if re.search(r"\bgender\b", q):
        return p.gender
    if re.search(r"phone|mobile|contact number", q):
        return p.phone
    if re.search(r"e-?mail", q):
        return p.email
    if re.search(r"\b(full )?name\b", q):
        return p.name
    # "Are you comfortable with / willing to / okay with ...?" -> Yes
    if re.search(r"^(are|is) you (comfortable|willing|okay|ok|open|available|fine|able)|"
                 r"^(can|will) you (work|commute|join|relocate)|^do you agree", q):
        return "Yes"
    # "Do you have experience with X?" -> Yes only if X is in your skills.
    m = re.search(r"(do|have) you (have )?(any )?(hands-on |prior |working )?"
                  r"(experience|worked|knowledge)", q)
    if m:
        asked = skill_vocab.extract(q) | skill_vocab.extract(q, trusted_list=True)
        if asked:
            return "Yes" if asked & mine else "No"
    return None


def _lakhs(lpa: float, question: str) -> str:
    q = question.lower()
    if re.search(r"\blpa\b|lakh|lacs|\blac\b", q):
        return f"{lpa:g}"
    if re.search(r"inr|rupees|per annum|annual|in numbers|amount|₹", q):
        return str(int(round(lpa * 100000)))
    return f"{lpa:g} LPA"


def best_option(text: str, options: list[str]) -> int | None:
    """Index of the option that best matches an answer like "Yes" or "30 days"."""
    if not options:
        return None
    t = text.lower().strip()
    norm = [o.lower().strip() for o in options]
    for i, o in enumerate(norm):
        if o == t:
            return i
    for i, o in enumerate(norm):
        if t and (o.startswith(t) or t in o.split()):
            return i
    # Numbers: pick the range that contains the value ("0-15 days", "1-2 years").
    num = re.search(r"\d+(\.\d+)?", t)
    if num:
        value = float(num.group())
        for i, o in enumerate(norm):
            r = re.findall(r"\d+(?:\.\d+)?", o)
            if len(r) >= 2 and float(r[0]) <= value <= float(r[1]):
                return i
            if len(r) == 1 and ("less" in o or "<" in o or "below" in o) and value < float(r[0]):
                return i
            if len(r) == 1 and ("more" in o or "+" in o or "above" in o) and value >= float(r[0]):
                return i
    scores = [SequenceMatcher(None, t, o).ratio() for o in norm]
    best = max(range(len(options)), key=scores.__getitem__)
    return best if scores[best] >= 0.6 else None
