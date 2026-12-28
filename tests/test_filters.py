"""Contender C's filters: the given fields on the card, checked names, and every match returned."""

import json

import pgparse
import pytest
from psycopg import sql

from topdeck import filters, golden
from topdeck.filters import Bound, FilterRefused, Filters

# The form.


@pytest.mark.parametrize("op", ["<>", "<", "LIKE", "= 1 OR 1 =", ""])
def test_a_comparison_takes_only_the_three_operators(op):
    with pytest.raises(FilterRefused) as refused:
        Bound(op, 3)
    assert str(refused.value) == f"a comparison is one of =, <=, >=, not {op!r}"


@pytest.mark.parametrize("value", [True, "3", None])
def test_a_comparison_takes_only_a_number(value):
    with pytest.raises(FilterRefused) as refused:
        Bound("=", value)
    assert str(refused.value) == f"a comparison needs a number, not {value!r}"


@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), 10**400, 1_000_000_001, -1_000_000_001]
)
def test_a_comparison_takes_only_a_number_the_database_can_hold(value):
    with pytest.raises(FilterRefused) as refused:
        Bound("=", value)
    assert str(refused.value) == (
        "a comparison needs a number between -1,000,000,000 and 1,000,000,000"
    )


def test_a_comparison_takes_whole_and_decimal_numbers():
    assert Bound("<=", 3).value == 3
    assert Bound(">=", 2.5).value == 2.5
    assert Bound("<=", 1_000_000_000).value == 1_000_000_000


def test_empty_filters_are_known_as_empty():
    assert Filters().is_empty()
    assert not Filters(one_face=True).is_empty()
    assert not Filters(mana_value=Bound("=", 0)).is_empty()


# The repo's written filters.


def test_the_written_filters_cover_each_tuning_template_once_and_no_held_back_one(root):
    questions = json.loads((root / "results/golden.json").read_text(encoding="utf-8"))["questions"]
    tuning = {q["template"] for q in questions if q["split"] == "tuning"}
    held_back = {q["template"] for q in questions if q["split"] != "tuning"}
    written = filters.read_written(root / filters.FILTERS)
    assert len(tuning) == 36
    assert set(written) == tuning
    assert not set(written) & held_back
    for entry in written.values():
        assert (entry.reason is None) == bool(entry.fields)


def test_what_the_form_leaves_out_is_read_off_the_query_behind_the_answer():
    def template(name, query="", twin=None):
        return golden.Template(name, "none" if twin else "filter", "", "", (), {}, query, twin=twin)

    asks = {
        "a card": "SELECT name FROM cards JOIN card_colour USING (card_id)",
        "a card, and its other face": "SELECT name FROM cards JOIN faces USING (card_id)",
        "a set, only in a comment": "SELECT name FROM cards -- FROM sets",
        "a card's own blank": "SELECT name FROM cards WHERE name = %(sets)s",
        "a set, only in a string": "SELECT name FROM cards WHERE name = 'FROM sets first_printed'",
        "a printing": "SELECT name FROM cards JOIN printings USING (card_id)",
        "a set": "SELECT name FROM sets",
        "an artist": "SELECT name FROM artists",
        "a printing's artist": "SELECT artist_id FROM printing_artist",
        "a ruling": "SELECT count(*) FROM rulings",
        "a picture": "SELECT count(*) FROM illustrations",
        "a printing's picture": "SELECT printing_id FROM printing_illustration",
        "the first printing's date": "SELECT Cards.First_Printed FROM cards",
        "a printing, however it is spelled": 'SELECT 1 FROM cards, /* not */ "printings"',
        "the first printing's date, of a whole row": "SELECT (cards).first_printed FROM cards",
        "a printing, inside another query": "SELECT 1 WHERE EXISTS (SELECT 1 FROM Printings)",
        "a printing of one card": "SELECT 1 FROM printings WHERE card_id = %(card)s",
    }
    library = golden.Library([template(name, query) for name, query in asks.items()])
    library.templates += [template("none of a card", twin="a card")]
    library.templates += [template("none in a set", twin="a set")]
    assert filters.left_out(library) == {*list(asks)[5:], "none in a set"}


def test_the_form_leaves_out_what_no_filter_could_be_written_for(root):
    """The filters written by hand agree with the rule: a tuning template the rule names has none,
    and any other has some, but for four lookups. Those start from a card's name, which the form
    leaves to the search."""
    found = filters.left_out(golden.load(root / golden.TEMPLATES))
    written = filters.read_written(root / filters.FILTERS)
    without = {template for template, entry in written.items() if entry.reason is not None}
    assert without - found == {"lookup-01", "lookup-02", "lookup-09", "lookup-10"}
    assert found & set(written) <= without


def test_no_held_back_question_asks_about_a_ruling(root):
    """The form leaves out rulings too, and the README says that none of the 144 asks about one."""
    library = golden.load(root / golden.TEMPLATES)
    sides, by_id = golden.split(library), library.by_id()
    asks_of_one = set()
    for template in library.templates:
        asks = by_id[template.twin] if template.twin else template
        query = pgparse.parse(filters.BLANK.sub("$1", asks.query))
        if any("ruling" in name for name in filters._named(query)):
            asks_of_one.add(sides[template.id])
    assert asks_of_one == {golden.TUNING}


def test_every_written_filter_fills_for_every_one_of_its_questions(root):
    questions = json.loads((root / "results/golden.json").read_text(encoding="utf-8"))["questions"]
    written = filters.read_written(root / filters.FILTERS)
    filled = 0
    for question in questions:
        entry = written.get(question["template"])
        if question["split"] != "tuning" or entry.reason is not None:
            continue
        made = filters.filled(entry, question["filling"])
        assert not made.is_empty()
        filled += 1
    assert filled == 56  # 14 templates, 4 tuning questions each


def write(tmp_path, text):
    path = tmp_path / "filters.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_reading_written_filters_refuses_a_template_named_twice(tmp_path):
    path = write(
        tmp_path,
        '[[filter]]\ntemplate = "a"\ntypes = ["Creature"]\n\n'
        '[[cannot]]\ntemplate = "a"\nreason = "no"\n',
    )
    with pytest.raises(ValueError) as refused:
        filters.read_written(path)
    assert str(refused.value) == f"{path} names a twice"


@pytest.mark.parametrize(
    "text",
    [
        '[[cannot]]\ntemplate = "a"\n',
        '[[cannot]]\ntemplate = "a"\nreason = "no"\ntypes = ["Creature"]\n',
    ],
)
def test_a_template_without_filters_needs_a_reason_and_nothing_else(tmp_path, text):
    path = write(tmp_path, text)
    with pytest.raises(ValueError) as refused:
        filters.read_written(path)
    assert str(refused.value) == f"{path}: a needs a reason and nothing else"


def test_a_template_with_filters_takes_no_reason(tmp_path):
    path = write(tmp_path, '[[filter]]\ntemplate = "a"\nreason = "x"\ntypes = ["Creature"]\n')
    with pytest.raises(ValueError) as refused:
        filters.read_written(path)
    assert str(refused.value) == f"{path}: a has filters, so it takes no reason"


def test_filling_puts_the_questions_values_in_the_slots():
    entry = filters.Written(
        "t",
        {
            "colours": ["{colour}"],
            "types": ["Creature"],
            "power": [">=", "{power}"],
            "toughness": ["=", 1],
            "mana_value": ["<=", 3],
            "formats": [["{format}", "banned"]],
            "one_face": True,
        },
    )
    made = filters.filled(entry, {"colour": "R", "power": 4, "format": "modern"})
    assert made == Filters(
        colours=("R",),
        types=("Creature",),
        power=Bound(">=", 4),
        toughness=Bound("=", 1),
        mana_value=Bound("<=", 3),
        formats=(("modern", "banned"),),
        one_face=True,
    )
    assert filters.filled(filters.Written("t", {"one_face": False}), {}) == Filters()


@pytest.mark.parametrize(
    ("written", "said"),
    [
        (filters.Written("t", {"colours": ["{colour}"]}), "no filling for the slot 'colour'"),
        (
            filters.Written("t", {"artist": ["{artist}"]}),
            "t names fields the form lacks: ['artist']",
        ),
        (filters.Written("t", {}, "sorting"), "t has no filters: sorting"),
    ],
)
def test_filling_refuses_a_missing_slot_an_unknown_field_and_a_reason(written, said):
    with pytest.raises(ValueError) as refused:
        filters.filled(written, {})
    assert str(refused.value) == said


# The query.


@pytest.mark.db
def test_every_value_travels_as_a_parameter(invented_graph):
    connection, schema, _ = invented_graph
    sneaky = "Haste'); DROP TABLE cards; --"
    statement, values = filters.query(
        Filters(keywords=(sneaky,), power=Bound(">=", 2), formats=(("vintage", "legal"),)),
        schema,
    )
    text = statement.as_string(connection)
    assert sneaky not in text and "vintage" not in text and "legal'" not in text
    assert values == [sneaky, 2, "vintage", "legal"]
    assert text.count(">=") == 1


NAMES = {
    Filters(colours=("R",)): ["Cinderpot Raider", "Kindle // Quench"],
    Filters(colours=("red",)): ["Cinderpot Raider", "Kindle // Quench"],
    Filters(colours=("G", "Blue")): ["Lady of the Frozen Vault"],
    Filters(types=("instant",)): ["Kindle // Quench"],
    Filters(supertypes=("Snow",)): ["Lady of the Frozen Vault"],
    Filters(subtypes=("elf",)): ["Lady of the Frozen Vault", "Mossback Elder"],
    Filters(keywords=("HASTE",)): ["Cinderpot Raider"],
    Filters(mana_value=Bound("<=", 1)): ["Cinderpot Raider"],
    Filters(mana_value=Bound("=", 3)): [
        "Kindle // Quench",
        "Lady of the Frozen Vault",
        "The Wandering Archivist",
    ],
    Filters(mana_value=Bound(">=", 3.5)): [],
    # A power of * is no whole number, so it never matches.
    Filters(power=Bound(">=", 2)): [
        "Cinderpot Raider",
        "Old Road Sentinel",
        "The Wandering Archivist",
    ],
    # The front face's toughness: Lamplit Horror's 3, on the back, doesn't count.
    Filters(toughness=Bound(">=", 3)): [
        "Hedge Tinker // Tinker's Errand",
        "Lady of the Frozen Vault",
        "The Wandering Archivist",
    ],
    Filters(toughness=Bound("=", 1)): ["Cinderpot Raider", "Mossback Elder"],
    Filters(colour_identity=("blue", "R")): ["Kindle // Quench"],
    Filters(formats=(("Vintage", "legal"),)): [
        "Cinderpot Raider",
        "Hedge Tinker // Tinker's Errand",
        "Kindle // Quench",
        "Lady of the Frozen Vault",
        "Mossback Elder",
        "Old Road Sentinel",
        "The Wandering Archivist",
        "Village Lamplighter // Lamplit Horror",
    ],
    Filters(formats=(("vintage", "banned"),)): [],
    # A split card is both halves, so it stays; an adventure and a transform card don't.
    Filters(one_face=True): [
        "Cinderpot Raider",
        "Kindle // Quench",
        "Lady of the Frozen Vault",
        "Mossback Elder",
        "Old Road Sentinel",
        "The Wandering Archivist",
    ],
    Filters(types=("Creature",), colours=("W",), one_face=True): [
        "Old Road Sentinel",
        "The Wandering Archivist",
    ],
}


@pytest.mark.db
@pytest.mark.parametrize("wanted", list(NAMES), ids=lambda f: repr(f)[8:60])
def test_each_field_narrows_the_match(invented_graph, wanted):
    connection, schema, _ = invented_graph
    found = filters.match(connection, wanted, schema)
    assert [name for _, name in found] == NAMES[wanted]
    assert all(len(card) == 36 for card, _ in found)  # card ids, as text


@pytest.mark.db
def test_colour_identity_is_not_the_cards_own_colours(invented_graph):
    # The front of the Village Lamplighter is white, and the Horror on its back is black.
    connection, schema, _ = invented_graph
    found = filters.match(connection, Filters(colour_identity=("black",)), schema)
    assert [name for _, name in found] == ["Village Lamplighter // Lamplit Horror"]
    assert filters.match(connection, Filters(colours=("black",)), schema) == []


@pytest.mark.db
@pytest.mark.parametrize("printed", ["*", "1+*", "2.5", None])
def test_a_toughness_that_is_no_whole_number_never_matches(invented_graph, printed):
    connection, schema, _ = invented_graph
    connection.execute(
        sql.SQL("UPDATE {}.cards SET toughness = %s WHERE name = 'Mossback Elder'").format(
            sql.Identifier(schema)
        ),
        (printed,),
    )
    for bound in (Bound(">=", -99), Bound("<=", 99)):
        found = [name for _, name in filters.match(connection, Filters(toughness=bound), schema)]
        assert "Mossback Elder" not in found and len(found) == 6
    connection.rollback()


@pytest.mark.db
def test_a_number_below_nought_is_a_number(invented_graph):
    connection, schema, _ = invented_graph
    connection.execute(
        sql.SQL(
            "UPDATE {}.cards SET power = '-1', power_number = -1, toughness = '-1' "
            "WHERE name = 'Mossback Elder'"
        ).format(sql.Identifier(schema))
    )
    for wanted in (Filters(power=Bound("<=", -1)), Filters(toughness=Bound("<=", -1))):
        found = filters.match(connection, wanted, schema)
        assert [name for _, name in found] == ["Mossback Elder"]
    connection.rollback()


@pytest.mark.db
@pytest.mark.parametrize("layout", ["flip", "transform", "modal_dfc", "adventure", "meld"])
def test_of_the_cards_with_two_faces_only_a_split_card_counts_as_one(invented_graph, layout):
    connection, schema, _ = invented_graph
    connection.execute(
        sql.SQL("UPDATE {}.cards SET layout = %s WHERE name = 'Kindle // Quench'").format(
            sql.Identifier(schema)
        ),
        (layout,),
    )
    found = [name for _, name in filters.match(connection, Filters(one_face=True), schema)]
    assert "Kindle // Quench" not in found and len(found) == 5
    connection.rollback()


@pytest.mark.db
def test_a_card_must_fit_every_format_asked_for(invented_graph):
    connection, schema, _ = invented_graph
    connection.execute(
        sql.SQL("INSERT INTO {}.formats VALUES ('modern')").format(sql.Identifier(schema))
    )
    connection.execute(
        sql.SQL(
            "INSERT INTO {0}.card_legality SELECT card_id, 'modern', 'legal', source, method "
            "FROM {0}.card_legality JOIN {0}.cards USING (card_id) WHERE name = 'Mossback Elder'"
        ).format(sql.Identifier(schema))
    )
    both = Filters(formats=(("vintage", "legal"), ("modern", "legal")))
    assert [name for _, name in filters.match(connection, both, schema)] == ["Mossback Elder"]
    connection.rollback()


@pytest.mark.db
@pytest.mark.parametrize("status", ["Banned", "restricted"])
def test_a_status_in_a_format_is_matched_as_written(invented_graph, status):
    connection, schema, _ = invented_graph
    connection.execute(
        sql.SQL(
            "UPDATE {0}.card_legality SET status = %s WHERE card_id = "
            "(SELECT card_id FROM {0}.cards WHERE name = 'Mossback Elder')"
        ).format(sql.Identifier(schema)),
        (status.lower(),),
    )
    wanted = Filters(formats=(("vintage", status),))
    assert [name for _, name in filters.match(connection, wanted, schema)] == ["Mossback Elder"]
    legal = filters.match(connection, Filters(formats=(("vintage", "legal"),)), schema)
    assert "Mossback Elder" not in [name for _, name in legal] and len(legal) == 7
    connection.rollback()


@pytest.mark.db
@pytest.mark.parametrize(
    ("wanted", "said"),
    [
        (Filters(), "set at least one filter; with none, every card would match"),
        (Filters(colours=("purple",)), "the graph has no colour named 'purple'"),
        (Filters(keywords=("Flying",)), "the graph has no keyword named 'Flying'"),
        (
            Filters(types=("Instant'; DROP TABLE cards; --",)),
            'the graph has no type named "Instant\'; DROP TABLE cards; --"',
        ),
        (Filters(subtypes=(3,)), "the graph has no subtype named 3"),
        (Filters(formats=(("modern", "legal"),)), "the graph has no format named 'modern'"),
        (
            Filters(formats=(("vintage", "suspended"),)),
            "a status is one of legal, restricted, banned, not 'suspended'",
        ),
        # Scryfall's own word, for which the graph holds nothing.
        (
            Filters(formats=(("vintage", "not_legal"),)),
            "a status is one of legal, restricted, banned, not 'not_legal'",
        ),
        (
            Filters(formats=(("vintage",),)),
            "a format filter is a format and a status, not ('vintage',)",
        ),
        (Filters(colours="R"), "colours is a list, not 'R'"),
        (Filters(formats="vintage"), "formats is a list, not 'vintage'"),
        (Filters(one_face="false"), "one_face is true or false, not 'false'"),
        (Filters(mana_value=3), "mana_value is a comparison, not 3"),
        (Filters(toughness=3), "toughness is a comparison, not 3"),
        (Filters(colour_identity=("purple",)), "the graph has no colour named 'purple'"),
    ],
)
def test_what_the_graph_doesnt_hold_is_refused_not_matched_as_nothing(invented_graph, wanted, said):
    connection, schema, _ = invented_graph
    with pytest.raises(FilterRefused) as refused:
        filters.match(connection, wanted, schema)
    assert str(refused.value) == said
    connection.rollback()
    cards = connection.execute(
        sql.SQL("SELECT count(*) FROM {}.cards").format(sql.Identifier(schema))
    ).fetchone()[0]
    assert cards == 8


@pytest.mark.db
@pytest.mark.parametrize(
    ("written", "said"),
    [
        ({"one_face": "no"}, "one_face is true or false, not 'no'"),
        ({"one_face": 1}, "one_face is true or false, not 1"),
        ({"colours": "W"}, "colours is a list, not 'W'"),
        ({"keywords": "{keyword}"}, "keywords is a list, not 'Haste'"),
        ({"power": 3}, "power is a comparison, not 3"),
        ({"power": [">="]}, "power is a comparison, not ('>=',)"),
        (
            {"formats": ["vintage", "banned"]},
            "a format filter is a format and a status, not 'vintage'",
        ),
    ],
)
def test_a_written_filter_of_the_wrong_shape_is_refused_and_never_reshaped(
    invented_graph, written, said
):
    # Read as true, "no" would ask for the opposite of what was written.
    connection, schema, _ = invented_graph
    wanted = filters.filled(filters.Written("t", written), {"keyword": "Haste"})
    with pytest.raises(FilterRefused) as refused:
        filters.match(connection, wanted, schema)
    assert str(refused.value) == said


@pytest.mark.db
def test_a_filter_refuses_a_schema_that_is_not_a_plain_name(invented_graph):
    connection, _, _ = invented_graph
    with pytest.raises(ValueError, match="not a plain schema name"):
        filters.match(connection, Filters(types=("Creature",)), "x; DROP TABLE cards")
