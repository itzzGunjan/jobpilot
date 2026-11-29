"""Read the details a form needs from a resume's text: name, contact links, city,
experience in months, and education. Plain rules, like the rest of jobpilot.

Anything that isn't found clearly is left out rather than guessed; the person fills it
in themselves, and can edit every value that was filled in for them."""

from __future__ import annotations

import re
from datetime import date

from jobpilot import skills as skill_vocab

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
CITIES = ["Greater Noida", "New Delhi", "Delhi", "Gurugram", "Gurgaon", "Noida", "Faridabad",
          "Ghaziabad", "Bengaluru", "Bangalore", "Hyderabad", "Pune", "Mumbai", "Navi Mumbai",
          "Chennai", "Kolkata", "Ahmedabad", "Jaipur", "Chandigarh", "Mohali", "Indore",
          "Lucknow", "Kochi", "Coimbatore", "Bhubaneswar", "Patna", "Nagpur", "Bhopal",
          "Thiruvananthapuram", "Visakhapatnam", "Vadodara", "Surat", "Dehradun", "Mysuru"]
# Section headings: experience sections, and the ones that end any section.
EXPERIENCE_HEADING = re.compile(
    r"^((work|professional|industry|relevant) )?experience( and internships?)?$|"
    r"^employment( history)?$|^work history$", re.I)
OTHER_HEADING = re.compile(
    r"^(projects?|personal projects|academic projects|education|academics?|qualifications?|"
    r"(technical )?skills|certifications?( and achievements)?|achievements|awards|"
    r"publications|summary|profile|objective|about me|internships?|extra[- ]?curricular.*|"
    r"languages|interests|hobbies|positions of responsibility|volunteering|references)$", re.I)

_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MON}\s*[',]?\s*(\d{{4}}|\d{{2}})|(\d{{1,2}})\s*[/.-]\s*(\d{{4}}))"
_END = rf"(?:{_DATE}|(present|current|now|till date|to date|ongoing))"
RANGE = re.compile(rf"{_DATE}\s*(?:-|–|—|to|till|until)\s*{_END}", re.I)

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\d/])(\+?\d[\d\s().-]{8,16}\d)(?![\d/])")
LINKEDIN = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/([A-Za-z0-9_%-]+)", re.I)
GITHUB = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9-]+)", re.I)
URL = re.compile(r"(?:https?://)?(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:app|dev|io|me|com|in|"
                 r"site|tech|page|xyz|net|org)(?:/[^\s|,]*)?)", re.I)
NOT_PORTFOLIO = re.compile(r"linkedin|github\.com|leetcode|gmail|yahoo|outlook|hotmail|"
                           r"codechef|codeforces|hackerrank|geeksforgeeks|kaggle", re.I)
# Case-sensitive on purpose: "ME" in "about me" is not a degree.
DEGREE = re.compile(
    r"\b(B\.?\s?(?:Tech|TECH)|M\.?\s?(?:Tech|TECH)|B\.E\.?|M\.E\.?|B\.?Sc|M\.?Sc|BCA|MCA|MBA|"
    r"B\.?Com|M\.?Com|BBA|B\.?Des|Ph\.?D|Diploma|(?i:bachelor(?:'s)? of [a-z ]+)|"
    r"(?i:master(?:'s)? of [a-z ]+))")
EDUCATION_HEADING = re.compile(r"^(education|academics?|academic details|qualifications?|"
                               r"educational qualifications?)$", re.I)
COLLEGE = re.compile(r"(college|university|institute|iit|nit|iiit|bits|vidyalaya|school of)", re.I)
CGPA = re.compile(r"\b(?:c?gpa|cpi|sgpa)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*(10|4))?", re.I)
YEAR = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")


def _month_index(mon: str | None, year: str | None, num_month: str | None,
                 num_year: str | None) -> int | None:
    """Months since year 0 for 'Mar 2024', "Mar '24" or '03/2024'; None if not a date."""
    if mon:
        m, y = MONTHS[mon[:3].lower()], int(year)
        if y < 100:
            y += 2000
    else:
        m, y = int(num_month), int(num_year)
        if not 1 <= m <= 12:
            return None
    return y * 12 + m - 1


def experience_section(lines: list[str]) -> list[str]:
    """The lines under the Experience heading, up to the next heading."""
    out, inside = [], False
    for line in lines:
        bare = line.strip().strip(":").strip()
        if len(bare) <= 40 and EXPERIENCE_HEADING.match(bare):
            inside = True
            continue
        if inside and len(bare) <= 40 and OTHER_HEADING.match(bare):
            break
        if inside:
            out.append(line)
    return out


def experience_months(text: str, today: date | None = None) -> int | None:
    """Total months worked, from the date ranges in the Experience section.

    Overlapping jobs are counted once, and both end months count ("May 2026 - Nov 2026"
    is 7 months). Without dated jobs, a line like "2+ years of experience" is used."""
    today = today or date.today()
    now = today.year * 12 + today.month - 1
    spans = []
    for m in RANGE.finditer("\n".join(experience_section(text.splitlines()))):
        g = m.groups()  # start: mon, yy, mm, yyyy | end: mon, yy, mm, yyyy, present
        start = _month_index(g[0], g[1], g[2], g[3])
        end = now if g[8] else _month_index(g[4], g[5], g[6], g[7])
        if start is None or end is None or start > end or start > now:
            continue
        spans.append((start, min(end, now)))
    if spans:
        total, last = 0, -1
        for start, end in sorted(spans):  # merge overlaps
            start = max(start, last + 1)
            if end >= start:
                total += end - start + 1
                last = end
        return total
    stated = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(years?|yrs?)\s+(?:of\s+)?"
                       r"(?:professional |work |industry )?experience", text, re.I)
    return round(float(stated.group(1)) * 12) if stated else None


def _name(lines: list[str]) -> str | None:
    first = [line.strip() for line in lines[:2]]
    if len(first) == 2 and all(re.fullmatch(r"[A-Z][A-Za-z'-]+", w) for w in first):
        lines = [" ".join(first)]  # a big name split over two lines: "GUNJAN" / "KUMAR"
    for line in lines[:3]:
        words = line.strip().split()
        if 2 <= len(words) <= 4 and all(re.fullmatch(r"[A-Za-z][A-Za-z.'-]*", w) for w in words):
            return " ".join(w if any(c.islower() for c in w) else w.capitalize() for w in words)
    return None


def _phone(text: str) -> str | None:
    for m in PHONE.finditer(text):
        raw = m.group(1).strip()
        digits = re.sub(r"\D", "", raw)
        if 10 <= len(digits) <= 13:
            return raw if raw.startswith("+") or len(digits) != 10 else f"+91 {digits}"
    return None


def _education(lines: list[str]) -> dict:
    found: dict = {}
    for i, line in enumerate(lines):  # look below the Education heading when there is one
        if EDUCATION_HEADING.match(line.strip().strip(":").strip()):
            lines = lines[i + 1:]
            break
    for i, line in enumerate(lines):
        degree = DEGREE.search(line)
        if not degree:
            continue
        found["highest_qualification"] = re.sub(r"\s+", "", degree.group(1)) \
            if len(degree.group(1)) <= 8 else degree.group(1).strip()
        # The degree line without its dates, e.g. "B.Tech, Computer Science and Design".
        found["degree"] = re.sub(r"\s*(\(?\b(19|20)\d{2}\b.*)$", "", line).strip(" ,|-–")
        nearby = lines[max(0, i - 1): i + 3]
        for near in nearby:
            if COLLEGE.search(near) and not DEGREE.search(near):
                found["college"] = re.split(r"\s+(?:\||CGPA|GPA|\d{4})", near.strip())[0].strip(" ,|-–")
                break
        years = [int(y) for near in nearby for y in YEAR.findall(near)]
        if years:
            found["graduation_year"] = max(years)
        for near in nearby:
            cgpa = CGPA.search(near)
            if cgpa and float(cgpa.group(1)) <= float(cgpa.group(2) or 10):
                found["cgpa"] = float(cgpa.group(1))
                break
        break  # the first degree listed is normally the highest
    return found


def parse(text: str, today: date | None = None) -> dict:
    """The details found in a resume. Keys are profile.yaml field names; missing ones
    are simply absent. `skills` lists the skills jobpilot will match jobs against."""
    lines = [line for line in text.splitlines() if line.strip()]
    head = "\n".join(lines[:8])
    found: dict = {}
    if name := _name(lines):
        found["name"] = name
    if email := EMAIL.search(text):
        found["email"] = email.group(0)
    if phone := _phone(head) or _phone(text):
        found["phone"] = phone
    if linkedin := LINKEDIN.search(text):
        found["linkedin"] = f"https://www.linkedin.com/in/{linkedin.group(1).rstrip('/')}"
    if github := GITHUB.search(text):
        found["github"] = f"https://github.com/{github.group(1)}"
    for m in URL.finditer(head):
        if not NOT_PORTFOLIO.search(m.group(0)) and "@" not in head[max(0, m.start() - 1):m.start()]:
            found["portfolio"] = "https://" + m.group(1).rstrip("/.")
            break
    for city in CITIES:
        if re.search(rf"\b{city}\b", head, re.I):
            found["location"] = "Gurugram" if city == "Gurgaon" else (
                "Bengaluru" if city == "Bangalore" else city)
            break
    months = experience_months(text, today)
    if months is not None:
        found["experience_months"] = months
    found.update(_education(lines))
    found["skills"] = sorted(skill_vocab.extract(text))
    return found
