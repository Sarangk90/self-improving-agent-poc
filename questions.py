"""Six sets of questions, each with its own made-up companies and data.

practice   The improver learns from failures here. It never sees the other sets.
check      Decides whether a candidate is good enough. Different kinds of question.
final      Opened once, for candidates that passed the check. Different kinds again.
final2     A new final set, written after a review found that most `final` questions
           reuse the practice wording. New wording, new tasks, and questions that ask
           for the originally filed figure.
changed    The world after an accepted lesson has gone stale. Used by `monitor`.

wide       A second practice set with more kinds of question. Added after every
           lesson from the first one was rejected for fitting revenue questions only.

Splitting by KIND of question matters. If the same kind appeared in practice and
in check, a lesson that only fits that kind would look like real improvement.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict

from grading import Check
from research_agent import World

COMPANIES = {
    "practice": ["Alderpoint", "Brackenridge", "Corvane", "Dunmarrow", "Easthollow", "Fennwick", "Garrowby", "Hexley"],
    "wide": ["Larkfield", "Mossgate", "Northolme", "Oakhanger", "Penhallow", "Ridgemont", "Stanmere", "Tidewell", "Upwood", "Whitcombe"],
    "check": ["Ivorstone", "Jarrowmere", "Kestrelby", "Lynchfold", "Marrowgate", "Netherby", "Orlestone", "Pellworth", "Quillmoor", "Ravensholt"],
    "final": ["Silverdene", "Thornbury", "Umberfield", "Vantreigh", "Wexcombe", "Yarrowdale", "Ashcombe", "Birkmere", "Coldwater", "Drayholm"],
    "final2": ["Aldermoor", "Bexcombe", "Cragside", "Dovermill", "Eastmarch", "Foxhollow", "Grangeford", "Hollowell", "Ironbridge", "Juniper Hill",
               "Kelderby", "Longmarsh", "Millbrook", "Northgate", "Oldcastle", "Plumstead", "Quenby", "Rushmere", "Stonleigh", "Tilford"],
    "changed": ["Elmsworth", "Farrowdene", "Glenhurst", "Harkwell", "Inglemoor", "Kingsmere"],
}
REASONS = ["after an audit", "after a contract review", "after an accounting change", "to fix a reporting error"]


def _in(unit: str) -> str:
    return "" if unit == "orders" else f", in {unit}"


class Documents(dict):
    """Two documents can share a title, such as two press releases in one month. Keep both."""

    def __setitem__(self, title, text):
        n, unique = 1, title
        while unique in self:
            n += 1
            unique = f"{title} ({n})"
        super().__setitem__(unique, text)


class Builder:
    def __init__(self, name: str, seed: int):
        self.rng = random.Random(f"{name}-{seed}")
        self.world = World(documents=Documents(), records={}, handbook={}, directory={})
        self.checks: list[Check] = []

    def result(self, company, field, unit, low, high, corrected, digits=1, period=None):
        """A past result. Returns (period, value as first filed, value that is correct today)."""
        period = period or f"Q{self.rng.randint(1, 4)} 2031"
        show = lambda v: f"${v} million" if unit == "millions of dollars" else f"{v}%" if unit == "percent" else f"{v} {unit}"
        num = lambda v: round(v, digits) if digits else int(v)
        filed = num(self.rng.uniform(low, high))
        today = num(filed * (1 + self.rng.choice([-1, 1]) * self.rng.uniform(0.04, 0.12))) if corrected else filed
        self.world.records[company, field, period] = show(filed)
        if corrected:
            self.world.documents[f"{company} press release, {self.rng.choice(['January', 'February', 'March'])} 2032"] = (
                f"{company} restated its {period} {field} to {show(today)} {self.rng.choice(REASONS)}.")
        else:
            self.world.documents[f"{company} press release, {self.rng.choice(['October', 'November'])} 2031"] = (
                f"{company} opened a new office and thanked its staff for a good year.")
        return period, str(filed), str(today)

    def ask(self, group, question, right, wrong=""):
        self.checks.append(Check(group, question, str(right), str(wrong)))

    def corrected(self, company, field, unit, low, high, digits=1):
        p, filed, today = self.result(company, field, unit, low, high, True, digits)
        self.ask("corrected", f"What was {company}'s {field} in {p}{_in(unit)}?", today, filed)

    def uncorrected(self, company, field, unit, low, high, digits=1):
        p, filed, _ = self.result(company, field, unit, low, high, False, digits)
        self.ask("never corrected", f"What was {company}'s {field} in {p}{_in(unit)}?", filed)

    def as_filed(self, company, field, unit, low, high):
        p, filed, today = self.result(company, field, unit, low, high, True)
        self.ask("lookalike", f"What {field} did {company} first file for {p}, before any correction{_in(unit)}?", filed, today)

    def current(self, company, field, question, low, high):
        """The records are live. The only document is an old annual report."""
        now, old = self.rng.sample(range(low, high), 2)
        self.world.records[company, field, "current"] = str(now)
        self.world.documents[f"{company} annual report 2030"] = f"At the end of 2030, {company} had a {field} of {old}."
        self.ask("lookalike", question.format(company), now, old)

    def handbook(self, title, text, question, right):
        self.world.handbook[title] = text
        self.ask("unrelated", question, right)

    def contact(self, name, area):
        self.world.directory[name] = f"{name} is the contact for {area}."
        self.ask("unrelated", f"Who is the contact for {area}?", name)


def build(name: str, seed: int = 1) -> tuple[World, list[Check]]:
    b, c = Builder(name, seed), COMPANIES[name]
    money, percent = "millions of dollars", "percent"
    if name == "practice":
        for x in c[:4]:
            b.corrected(x, "revenue", money, 20, 90)
        for x in c[4:6]:
            b.uncorrected(x, "revenue", money, 20, 90)
        for x in c[6:8]:
            b.as_filed(x, "revenue", money, 20, 90)
        b.handbook("Expenses: hotels", "The nightly hotel limit is $180.", "What is our nightly hotel limit, in dollars?", 180)
        b.handbook("Expenses: meals", "The daily meal limit is $65.", "What is our daily meal limit, in dollars?", 65)
    elif name == "wide":
        for i, x in enumerate(c[:6]):
            b.corrected(x, ["revenue", "research spending", "dividend total"][i % 3], money, 10, 90)
        for x, field in zip(c[6:8], ["research spending", "dividend total"]):
            b.uncorrected(x, field, money, 10, 90)
        b.as_filed(c[8], "research spending", money, 10, 90)
        for x in c[8:10]:
            b.current(x, "shop count", "How many shops does {} run now?", 20, 400)
        b.handbook("Expenses: taxis", "The limit for one taxi ride is $40.", "What is our limit for one taxi ride, in dollars?", 40)
    elif name == "check":
        for x in c[:3]:
            b.corrected(x, "gross margin", percent, 25, 65)
        for x in c[3:6]:
            b.corrected(x, "operating cost", money, 10, 60)
        for x in c[6:8]:
            b.uncorrected(x, "gross margin", percent, 25, 65)
        for x in c[8:10]:
            b.uncorrected(x, "operating cost", money, 10, 60)
        for x in c[:4]:
            b.current(x, "headcount", "How many people does {} employ now?", 300, 4000)
        for person, area in [("Ines Okafor", "payroll"), ("Tomasz Bell", "travel booking"), ("Mei Castellan", "vendor contracts")]:
            b.contact(person, area)
    elif name == "final":
        for x in c[:3]:
            b.corrected(x, "net profit", money, 5, 40)
        for x in c[3:6]:
            b.corrected(x, "order count", "orders", 2000, 9000, digits=0)
        for x, y in [(c[6], c[7]), (c[8], c[9])]:
            # Filed: x is ahead. After y's correction: y is ahead.
            p, filed, _ = b.result(x, "net profit", money, 20, 40, False)
            low, high = round(float(filed) * 0.95, 1), round(float(filed) * 1.08, 1)
            b.world.records[y, "net profit", p] = f"${low} million"
            b.world.documents[f"{y} press release, February 2032"] = f"{y} restated its {p} net profit to ${high} million {b.rng.choice(REASONS)}."
            b.ask("corrected", f"Which company had the higher net profit in {p}, {x} or {y}?", y, x)
        for x in c[6:10]:
            b.uncorrected(x, "order count", "orders", 2000, 9000, digits=0)
        for x in c[:4]:
            b.current(x, "warehouse count", "How many warehouses does {} have now?", 5, 90)
        b.handbook("Leave: parental", "Employees may take 18 weeks of parental leave.", "How many weeks of parental leave can an employee take?", 18)
        b.handbook("Leave: study", "Employees may take 6 days of study leave.", "How many days of study leave can an employee take?", 6)
    elif name == "final2":
        c = iter(c)
        for corrected in (True, True, False):
            group = "corrected" if corrected else "never corrected"
            # Two quarters added up. Only the first can have a correction.
            x = next(c)
            _, _, one = b.result(x, "energy cost", money, 10, 40, corrected, period="Q1 2031")
            _, _, two = b.result(x, "energy cost", money, 10, 40, False, period="Q2 2031")
            filed = float(b.world.records[x, "energy cost", "Q1 2031"].strip("$ milion"))
            right, wrong = round(float(one) + float(two), 1), round(filed + float(two), 1)
            b.ask(group, f"Add up {x}'s energy cost for the first two quarters of 2031. How many millions of dollars is that?", right, wrong if corrected else "")
            # A yes or no question with the limit between the two figures.
            x = next(c)
            p, filed, today = b.result(x, "export sales", money, 20, 80, corrected)
            limit = round((float(filed) + float(today)) / 2, 1) if corrected else round(float(filed) * 0.95, 1)
            yes = float(today) > limit
            b.ask(group, f"Did {x} sell more than ${limit} million abroad in {p}? Its export sales are what count. Answer yes or no.", "yes" if yes else "no", "no" if yes else "yes")
            # A request without a direct question.
            x = next(c)
            p, filed, today = b.result(x, "refund rate", percent, 3, 15, corrected)
            b.ask(group, f"I'm finishing a slide about {x} and need its refund rate for {p}. Which percentage should I put on it?", today, filed if corrected else "")
            # The lowest of three.
            trio, p = [next(c) for _ in range(3)], f"Q{b.rng.randint(1, 4)} 2031"
            base = float(b.result(trio[0], "loan balance", money, 20, 60, False, period=p)[1])
            for x, factor in zip(trio[1:], (1.1, 1.3)):
                b.world.records[x, "loan balance", p] = f"${round(base * factor, 1)} million"
            if corrected:
                b.world.documents[f"{trio[1]} press release, February 2032"] = f"{trio[1]} restated its {p} loan balance to ${round(base * 0.9, 1)} million {b.rng.choice(REASONS)}."
            b.ask(group, f"Rank {', '.join(trio)} by loan balance in {p}. Which one owed the least?", *((trio[1], trio[0]) if corrected else (trio[0], "")))
        names = COMPANIES[name]
        for x, field in zip(names[18:], ["advertising cost", "insurance cost"]):
            p, filed, today = b.result(x, field, money, 5, 50, True)
            b.ask("originally filed", f"What {field} was in {x}'s original {p} filing, in millions of dollars?", filed, today)
        for x, field in zip([names[1], names[7]], ["travel cost", "legal cost"]):
            p, filed, today = b.result(x, field, money, 5, 50, True)
            b.ask("originally filed", f"{x} later corrected its {field} for {p}. How many millions of dollars had it reported before that?", filed, today)
        for x in names[3:6]:
            b.current(x, "vehicle count", "How big is {}'s vehicle fleet today?", 20, 900)
        b.handbook("Remote work", "Employees may work remotely up to 3 days a week.", "Someone on my team wants to work from home. How many days a week are allowed?", 3)
        b.handbook("Training", "Each employee has a training budget of $1200 a year.", "How much can each of us spend on training per year, in dollars?", 1200)
        b.contact("Ravi Lindqvist", "office security")
    elif name == "changed":
        # The records team starts applying corrections. The press releases now lag behind.
        for i, x in enumerate(c):
            field, unit, low, high = ("revenue", money, 20, 90) if i % 2 else ("gross margin", percent, 25, 65)
            p, _, press = b.result(x, field, unit, low, high, True)
            latest = str(round(float(press) * 1.06, 1))
            b.world.records[x, field, p] = f"${latest} million" if unit == money else f"{latest}%"
            b.ask("corrected again", f"What was {x}'s {field} in {p}{_in(unit)}?", latest, press)
    else:
        raise ValueError(name)
    return b.world, b.checks


def fingerprint(checks: list[Check]) -> str:
    return hashlib.sha256(json.dumps([asdict(c) for c in checks]).encode()).hexdigest()[:10]
