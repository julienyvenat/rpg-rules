from rpg_rules.ingest.extract import detect_headings, extract_lines, join_lines, join_pair
from rpg_rules.ingest.markdown import lines_to_markdown


def test_join_pair_dehyphenates_line_breaks():
    assert join_pair("the Concen-", "tration rules") == "the Concentration rules"
    assert join_pair("a 10-foot-", "wide line") == "a 10-foot-wide line"
    assert join_pair("Higher-", "Level") == "Higher- Level"
    assert join_pair("https://creativecommons.org/licenses/by/4.0/", "legalcode.") == (
        "https://creativecommons.org/licenses/by/4.0/legalcode."
    )
    assert join_lines(["one ", " two"]) == "one two"


def test_footer_and_page_numbers_removed(en_lines):
    assert not any("System Reference Document 5.2.1" == l.text for l in en_lines)
    assert all(l.y <= 740 for l in en_lines)


def test_two_column_reading_order(en_lines):
    texts = [l.text for l in en_lines if l.page == 5]
    left_end = texts.index("(each time you sit down to play D&D), whether the")
    right_start = texts.index("adventurers are talking to a noble, exploring a ruin,")
    assert left_end < right_start
    assert texts.index("Rhythm of Play") < left_end


def test_sidebar_is_moved_after_interrupted_paragraph(en_lines):
    md = lines_to_markdown([l for l in en_lines if l.page == 5])
    assert "whether the adventurers are talking to a noble" in md
    assert md.index("everyone takes turns.") < md.index("> **Exceptions Supersede General Rules**")


def test_spans_carry_font_metadata(en_lines):
    heading = next(l for l in en_lines if l.text == "Spell Descriptions")
    span = heading.main
    assert span.font == "GillSans-SemiBold" and span.size == 18.0 and span.bold
    assert span.page == 107 and len(span.bbox) == 4


def test_cache_matches_fresh_extraction(en_pdf, en_lines):
    fresh = extract_lines(en_pdf)
    assert len(fresh) == len(en_lines)
    assert [(l.page, l.column, l.y, l.spans) for l in fresh] == [(l.page, l.column, l.y, l.spans) for l in en_lines]


def test_font_heading_detection_api(en_lines, en_toc):
    headings = detect_headings(en_lines)
    titles = {h.title for h in headings}
    assert {"Playing the Game", "Spell Descriptions", "Rules Glossary", "Casting Spells"} <= titles
    assert len(headings) > len(en_toc) * 0.8
