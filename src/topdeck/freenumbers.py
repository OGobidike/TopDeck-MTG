"""The free numbers: what search and filters reach on the tuning questions, before any model.

Nothing here calls a model to answer, so nothing here costs money. Two things are measured,
on the 144 tuning questions only; a held-back question is refused before anything runs.

- Contender B's search, which contender C has too. For each question whose true answer is a
  list of cards, how many of those cards are among the five the search hands on, by each
  method. And for each question that names a card, whether that card is among the five, and
  whether its passages hold the answer at all: card text and rulings are about play, and a
  printing's date, artist and set, or a ban, are kept elsewhere, so finding the card is often
  not finding the answer. The two together say for how many questions the five cards hold the
  whole answer. A count and a "none" name no card to look for, so they are not measured, which
  is not the same as not held.
- The ceiling of contender C's filters. The filters written by hand for the templates
  they fit (questions/filters.toml) are filled with each question's own values and run. For Filter,
  None and Count questions the matches are compared with the true answer exactly, and a None
  also needs its twin reached, as it does when it is scored. For Best-of questions, the answer
  is counted as reached when every true card is among the matches, since sorting them is left
  to whoever reads them. That is only fair where what ranks the cards is on the cards, such as
  power, so a template that ranks by a count of printings or rulings has a reason and no
  filters. Filters that let every card through would reach a Best-of too, so the fewest and
  the most cards that came back are kept beside the count.

These are a search's reach and the filters' ceiling, not answers: a model still has to read the
cards and say the answer in the fixed form, and that is measured later, at a price.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

import psycopg
from psycopg import sql

from topdeck import filters as filters_module
from topdeck import graph, search
from topdeck.embed import Embedder

TUNING = "tuning"


class HeldBackRefused(ValueError):
    """A held-back question was handed in. The free numbers read the tuning half only."""


def tuning_only(questions: list[dict]) -> list[dict]:
    """The questions, checked to be tuning questions, every one of them. One held-back
    question stops everything, before any search runs."""
    for question in questions:
        if question.get("split") != TUNING:
            raise HeldBackRefused(
                "The free numbers read the tuning questions only, and one here is not: "
                f"{question.get('id', 'a question with no id')}."
            )
    return questions


def key_cards(answer: dict) -> list[str]:
    """The card ids a true answer lists, or none when it lists no cards. A card's own text is
    no list: its card is the one the question names, and it is counted as that."""
    return [card["id"] for card in answer["cards"]] if answer["kind"] == "cards" else []


def holds(texts: Iterable[str], answer: dict) -> bool:
    """Whether a true answer is written in these texts: every one of its values, whole and
    without regard to case, or the card's own text when that is what was asked for."""
    kind = answer["kind"]
    if kind == "card_text":
        return True
    said = {
        "values": lambda: answer["values"],
        "artists": lambda: answer["artists"],
        "sets": lambda: [found["name"] for found in answer["sets"]],
        "cards": lambda: [found["name"] for found in answer["cards"]],
    }
    if kind not in said:
        raise ValueError(f"no way to look for a true answer of kind {kind}")
    whole = "\n".join(texts).lower()
    return all(
        re.search(rf"(?<!\w){re.escape(value.lower())}(?!\w)", whole) for value in said[kind]()
    )


def search_reach(
    connection: psycopg.Connection,
    embedder: Embedder,
    questions: list[dict],
    schema: str = search.SCHEMA,
    progress: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """For each question and method: where the named card is among the top five (1 to 5, or
    None), and how many of the true answer's cards are there. For a question that names a
    card, also whether that card's passages hold the answer."""
    rows = []
    for done, question in enumerate(tuning_only(questions), start=1):
        named = question["filling"].get("card")
        keys = key_cards(question["answer"])
        row = {"id": question["id"], "type": question["type"], "key_cards": len(keys)}
        for method in search.METHODS:
            top = [
                found.card_id
                for found in search.find(
                    connection, embedder, question["text"], method, search.TOP, schema
                )
            ]
            row[method] = {
                "named_at": top.index(named) + 1 if named in top else None,
                "key_found": sum(card in top for card in keys),
            }
        if named is None:
            for method in search.METHODS:
                del row[method]["named_at"]
        else:
            texts = connection.execute(
                sql.SQL("SELECT text FROM {}.passages WHERE card_id = %s").format(
                    sql.Identifier(schema)
                ),
                (named,),
            ).fetchall()
            row["answer_in_text"] = holds((text for (text,) in texts), question["answer"])
        rows.append(row)
        if progress:
            progress(done, len(questions))
    return rows


def whole_answer(row: dict, method: str) -> bool | None:
    """Whether the five cards hold the whole answer: every card it lists is among them, or,
    when it lists none, the card the question names is, and its passages hold the answer.
    None when there is neither, as in a count: there is nothing to look for."""
    found = row[method]
    if row["key_cards"]:
        return found["key_found"] == row["key_cards"]
    if "named_at" not in found:
        return None
    return found["named_at"] is not None and row["answer_in_text"]


def summarise_search(rows: list[dict]) -> dict:
    """The search's reach by method and question type."""
    summary: dict = {}
    for method in search.METHODS:
        by_type: dict = {}
        for row in rows:
            cell = by_type.setdefault(
                row["type"],
                {
                    "questions": 0,
                    "looked_for": 0,
                    "whole_answer": 0,
                    "named": 0,
                    "named_found": 0,
                    "answer_in_text": 0,
                    "answer_in_text_found": 0,
                    "with_key_cards": 0,
                    "key_cards": 0,
                    "key_found": 0,
                    "key_ceiling": 0,
                    "every_key_found": 0,
                },
            )
            cell["questions"] += 1
            held = whole_answer(row, method)
            cell["looked_for"] += held is not None
            cell["whole_answer"] += held is True
            result = row[method]
            if "named_at" in result:
                cell["named"] += 1
                cell["named_found"] += result["named_at"] is not None
                if row["answer_in_text"]:
                    cell["answer_in_text"] += 1
                    cell["answer_in_text_found"] += result["named_at"] is not None
            if row["key_cards"]:
                cell["with_key_cards"] += 1
                cell["key_cards"] += row["key_cards"]
                cell["key_found"] += result["key_found"]
                cell["key_ceiling"] += min(row["key_cards"], search.TOP)
                cell["every_key_found"] += result["key_found"] == row["key_cards"]
        summary[method] = dict(sorted(by_type.items()))
    return summary


def filter_reach(
    connection: psycopg.Connection,
    questions: list[dict],
    written: dict[str, filters_module.Written],
    graph_schema: str = graph.SCHEMA,
) -> list[dict]:
    """For each question whose template has written filters: how many cards match, and
    whether the matches reach the true answer."""
    rows = []
    twins = {}
    for question in tuning_only(questions):
        entry = written.get(question["template"])
        if entry is None:
            raise ValueError(f"{filters_module.FILTERS} has no entry for {question['template']}")
        if entry.reason is not None:
            continue
        matched = {
            card
            for card, _ in filters_module.match(
                connection, filters_module.filled(entry, question["filling"]), graph_schema
            )
        }
        answer = question["answer"]
        if answer["kind"] == "count":
            reached = len(matched) == answer["count"]
        elif answer["kind"] == "none":
            reached = not matched
            twins[question["id"]] = question["twin"]
        elif answer["kind"] == "cards" and question["type"] == "best_of":
            reached = set(key_cards(answer)) <= matched
        elif answer["kind"] == "cards":
            reached = set(key_cards(answer)) == matched
        else:
            raise ValueError(f"{question['id']}: filters can't be scored on {answer['kind']}")
        rows.append(
            {
                "id": question["id"],
                "type": question["type"],
                "matches": len(matched),
                "reached": reached,
            }
        )
    # A broken filter finds nothing too, so a None counts only when its twin is reached.
    twin_reached = {row["id"]: row["reached"] for row in rows}
    for row in rows:
        if row["id"] in twins:
            twin = twins[row["id"]]
            if twin not in twin_reached:
                raise ValueError(f"{row['id']}: its twin, {twin}, has no filters to check it by")
            row["reached"] = row["reached"] and twin_reached[twin]
    return rows


def summarise_filters(rows: list[dict], questions: list[dict], written: dict) -> dict:
    """The filters' ceiling by question type: the questions they can be written for, how many of
    those they reach, and the fewest and the most cards that came back."""
    summary: dict = {}
    for question in questions:
        cell = summary.setdefault(question["type"], {"questions": 0, "written": 0, "reached": 0})
        cell["questions"] += 1
    for row in rows:
        cell = summary[row["type"]]
        cell["written"] += 1
        cell["reached"] += row["reached"]
        cell["fewest_matches"] = min(cell.get("fewest_matches", row["matches"]), row["matches"])
        cell["most_matches"] = max(cell.get("most_matches", row["matches"]), row["matches"])
    templates = {
        # The filters themselves, so a changed one no longer matches the record.
        "written": {t: e.fields for t, e in sorted(written.items()) if e.reason is None},
        "not_written": {t: e.reason for t, e in sorted(written.items()) if e.reason},
    }
    return {"by_type": dict(sorted(summary.items())), "templates": templates}
