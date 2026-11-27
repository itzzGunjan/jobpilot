import pytest

from jobpilot.answers import answer, best_option


@pytest.mark.parametrize("question,expected", [
    ("What is your notice period?", "30 days"),
    ("Notice period (in days)", "30"),
    ("Can you join immediately?", "No"),
    ("What is your current CTC?", "6 LPA"),
    ("Expected CTC (in Lakhs)", "10"),
    ("Expected salary in INR per annum", "1000000"),
    ("How many years of experience do you have?", "0.5"),
    ("How many years of experience do you have in Python?", "0.5"),
    ("Years of experience in Kubernetes", "0"),
    ("Are you willing to relocate to Bengaluru?", "Yes"),
    ("What is your current location?", "Gurugram"),
    ("Your CGPA?", "7.29"),
    ("Year of graduation", "2026"),
    ("Are you comfortable working from office 5 days a week?", "Yes"),
    ("Do you have experience with FastAPI?", "Yes"),
    ("Do you have experience with Salesforce Apex?", None),
    ("Have you worked on Kafka?", "No"),
    ("Describe your biggest weakness", None),
])
def test_answers(profile, mine, question, expected):
    assert answer(question, profile, mine) == expected


def test_profile_rules_win(profile, mine):
    profile.answers[0].pattern = "notice"
    profile.answers[0].answer = "15 days, negotiable"
    assert answer("What is your notice period?", profile, mine) == "15 days, negotiable"


def test_missing_details_are_not_guessed(profile, mine):
    profile.notice_period_days = None
    profile.expected_ctc_lpa = None
    assert answer("What is your notice period?", profile, mine) is None
    assert answer("Expected CTC?", profile, mine) is None


@pytest.mark.parametrize("reply,options,expected", [
    ("Yes", ["Yes", "No"], 0),
    ("No", ["yes", "no"], 1),
    ("30 days", ["Immediate", "15 days or less", "1 month", "30 days"], 3),
    ("30", ["0-15 days", "16-30 days", "31-60 days"], 1),
    ("0.5", ["Less than 1 year", "1-3 years", "3+ years"], 0),
    ("7", ["1-3 years", "3-5 years", "5+ years"], 2),
    ("Gurugram", ["Gurugram", "Bengaluru"], 0),
    ("purple", ["Yes", "No"], None),
])
def test_best_option(reply, options, expected):
    assert best_option(reply, options) == expected
