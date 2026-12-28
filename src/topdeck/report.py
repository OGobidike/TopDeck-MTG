"""The final table as the README shows it, written from results/final.json.

`topdeck contest score --final --write` puts it between two marks in the README, so no number of
it is typed by hand, and a test checks that what stands there is what the record says. A gap is
called one only where its 95% interval leaves nought out.
"""

from __future__ import annotations

from topdeck.failures import FAILURES_PAGE
from topdeck.pages import picture

START = "<!-- the final table starts: topdeck contest score --final --write -->"
END = "<!-- the final table ends -->"
SEALED = "The held-back questions are still sealed, so there is no final table yet."
CHART = "final-table"
SYSTEMS = {
    "A": "A. Closed book",
    "B": "B. Search",
    "C": "C. Search with filters",
    "D": "D. Graph",
}
TYPES = {
    "lookup": "Lookup",
    "filter": "Filter",
    "count": "Count",
    "best_of": "Best of",
    "multi_step": "Multi-step",
    "none": "None",
    "out_of_scope": "Out of scope",
}
# What I wrote in the blueprint before any run, and the contenders each names. No answer could
# prove the last one wrong, so it gets no verdict.
PREDICTED = {
    "lookup": ("Any system that looks it up", "BCD"),
    "filter": ("Filters or the graph", "CD"),
    "count": ("Filters or the graph", "CD"),
    "best_of": ("The graph", "D"),
    "multi_step": ("The graph", "D"),
    "none": ("Filters or the graph", "CD"),
    "out_of_scope": ("Any system that says so", None),
}
# The template questions again, in two parts: what contender C's filters leave out, and the rest.
REACH = {
    "left_out": "about a printing, a set or an artist",
    "the_rest": "about the card itself",
}
METHODS = {
    "proved": "Proved",
    "pooled": "Pooled",
    "ruling": "Ruling",
    "cite or decline": "Cite or decline",
    "out of scope": "Out of scope",
}
SAID = {
    "B against C": ("Search with filters against search", "search with filters", "search"),
    "C against D": ("The graph against search with filters", "the graph", "search with filters"),
    "C against D on multi step questions": (
        "The same two on the Multi-step questions",
        "the graph",
        "search with filters",
    ),
    "originals against paraphrases on D": (
        "The graph on questions in other words, against the same as first written",
        "the other wording",
        "the first wording",
    ),
}


def points(share: float) -> str:
    return f"{100 * share:+.0f}"


def finding(record: dict) -> str:
    """What the final run settles between the two best informed, in one sentence."""
    gap = record["comparisons"]["C against D"]
    asked = f"On {gap['questions']} held-back questions,"
    if not gap["clear"]:
        return f"{asked} the graph and search with filters are too close to call"
    ahead, behind = "the graph", "search with filters"
    if gap["difference"] < 0:
        ahead, behind = behind, ahead
    return f"{asked} {ahead} beats {behind} by {abs(100 * gap['difference']):.0f} points"


def _verdict(name: str, gap: dict) -> str:
    what, second, first = SAID[name]
    if gap["clear"]:
        ahead = second if gap["difference"] > 0 else first
        verdict = f"{ahead[0].upper()}{ahead[1:]} is ahead."
    else:
        verdict = "The interval takes in nought, so this run can't tell which is ahead."
    return (
        f"- **{what}:** {points(gap['difference'])} points on the same {gap['questions']} "
        f"questions (95% interval {points(gap['low'])} to {points(gap['high'])}). {verdict}"
    )


def _reach(parts: dict[str, dict]) -> str:
    """The gap between the graph and search with filters, on each part. It gets no verdict,
    because the blueprint names it as description."""
    there, rest = (parts[name]["C against D"] for name in ("left_out", "the_rest"))
    return (
        "- **The graph against search with filters, by what is asked:** "
        f"{there['questions']} of the {there['questions'] + rest['questions']} questions ask about "
        "a printing, a set or an artist, which the filters leave out. They leave out rulings too, "
        f"but none of these questions asks about one. There the gap is {_gap(there)}. The other "
        f"{rest['questions']} are about the card itself, which the filters or the search are "
        f"built to reach, and there it is {_gap(rest)}. Each part holds only a few templates of "
        "each type, and a type with just one can't vary when templates "
        "are drawn again, so these two intervals are likely too narrow. I named this split after "
        "the tuning scores and before these questions were opened, and it gets no verdict."
    )


def _gap(gap: dict) -> str:
    return (
        f"{points(gap['difference'])} points (95% interval {points(gap['low'])} to "
        f"{points(gap['high'])})"
    )


def _row(name: str, cells: list[str]) -> str:
    return f"| {name} | {' | '.join(cells)} |"


def _of(found: dict) -> str:
    return f"{found['right']} of {found['questions']}"


def _prediction(columns: dict[str, dict], kind: str) -> str:
    """My prediction, and whether it held: the most right answers went to a contender it names,
    and to no other."""
    said, named = PREDICTED[kind]
    if named is None:
        return said
    right = {letter: column["types"][kind]["right"] for letter, column in columns.items()}
    ahead = {letter for letter, count in right.items() if count == max(right.values())}
    return f"{said}: {'right' if ahead <= set(named) else 'wrong'}"


def _queries(column: dict) -> str:
    """What became of the graph's queries. The record holds how many of the right ones were then
    answered wrong; how many were answered right follows from its other counts."""
    found, types = column["queries"], column["types"]
    answered = sum(cell["right"] for kind, cell in types.items() if kind != "out_of_scope")
    answered += column["wording"]["paraphrases"]["right"]
    right = answered - found["wrong_but_answered_right"]
    wrong = found["right_but_answered_wrong"]
    rest = found["right"] - right - wrong
    return (
        f"- **The graph's own queries:** {found['ran first time']} worked the first time, "
        f"{found['ran on the second try']} on the second try and {found['never ran']} on neither, "
        f"and for {found['none written']} it wrote none. One works when it is let through the "
        "fence and comes back whole, within its limits. Of the "
        f"{found['questions_with_an_answer']} questions with a true answer, {found['right']} "
        f"queries brought it back: {right} of those were then answered right and {wrong} wrong."
        + (
            f" The other {rest} got no whole answer, or a right one whose twin was not answered "
            "right."
            if rest
            else ""
        )
    )


def render(record: dict) -> str:
    """The table, the verdicts and my own questions, as Markdown."""
    columns = list(record["contenders"].values())
    names = [SYSTEMS[letter] for letter in record["contenders"]]
    both = sum(part["C against D"]["questions"] for part in record["by_reach"].values())
    rule = "|" + " --- |" * (len(names) + 1)
    wrong = [sum(cell["sure_and_wrong"] for cell in one["types"].values()) for one in columns]
    again = [column["asked_three_times"] for column in columns]
    moved = [
        f"{name.partition('. ')[0]} {one['moved']}" for name, one in zip(names, again, strict=True)
    ]
    by_hand = [column["chosen"]["cite or decline"].get("to_check_by_hand", 0) for column in columns]
    alt = f"{finding(record)}. The table below holds every number of this chart."
    return "\n".join(
        [
            f"**{finding(record)}.** Each cell is how many answers were whole and right.",
            "",
            *picture(CHART, alt, "docs/images"),
            "",
            _row("Type", [*names, "My prediction"]),
            f"{rule} --- |",
            *(
                _row(
                    said,
                    [
                        *(_of(column["types"][kind]) for column in columns),
                        _prediction(record["contenders"], kind),
                    ],
                )
                for kind, said in TYPES.items()
            ),
            *(
                _row(said, [*cells, ""])
                for said, cells in (
                    *(
                        (
                            f"Of the {both}, {said}",
                            [_of(right) for right in record["by_reach"][part]["right"].values()],
                        )
                        for part, said in REACH.items()
                    ),
                    (
                        "40 questions, as first written",
                        [_of(c["wording"]["originals"]) for c in columns],
                    ),
                    (
                        "The same in other words",
                        [_of(c["wording"]["paraphrases"]) for c in columns],
                    ),
                    ("Wrong, and sure of it", [f"{count}" for count in wrong]),
                    ("Cost of an answer", [f"${c['cost_per_answer']:.5f}" for c in columns]),
                    (
                        "The model's own time for a typical answer, and for a slow one",
                        [
                            f"{c['seconds']['typical']:.1f} s, {c['seconds']['slow']:.1f} s"
                            for c in columns
                        ],
                    ),
                )
            ),
            "",
            "I [wrote each prediction down](docs/BLUEPRINT.md#the-questions) before any run. It is "
            "right when the most right answers went to a system it names, and to no other.",
            "",
            *(_verdict(name, gap) for name, gap in record["comparisons"].items()),
            _reach(record["by_reach"]),
            _queries(record["contenders"]["D"]),
            "- **Answers move a little by themselves.** The first "
            f"{again[0]['questions']} of the tuning questions were asked three times with nothing "
            f"changed. This many were right one time and wrong another: {', '.join(moved)}.",
            "",
            f"**My own {record['questions']['chosen']} questions,** by the way each is scored. "
            "They are too few of a kind to settle anything:",
            "",
            _row("Method", names),
            rule,
            *(
                _row(said, [_of(column["chosen"][method]) for column in columns])
                for method, said in METHODS.items()
            ),
            _row("Not scored: I check their source by hand", [f"{count}" for count in by_hand]),
            "",
            f"Every wrong answer is listed by its cause in [`{FAILURES_PAGE}`]({FAILURES_PAGE}).",
        ]
    )


def put_in(readme: str, said: str) -> str:
    """The README with this between the two marks."""
    before, start, rest = readme.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise ValueError("README.md has lost the marks the final table stands between")
    return f"{before}{START}\n\n{said}\n\n{END}{after}"
