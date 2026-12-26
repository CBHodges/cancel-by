"""T_VI_QUOTE_MATCH / T_VI_UNICODE_OFFSETS / T_VI_ABSENT_QUOTE / T_VI_DUPLICATE_QUOTE: exact quote proof."""

import pytest

from cancelby_core.evidence.offsets import OffsetError, cp_to_utf16, span_to_utf16, utf16_length, utf16_to_cp
from cancelby_core.evidence.quotes import QuoteError, find_occurrences, locate, prove, prove_utf16

TEXT = "Préface 😀 Cancel on or before 2027-01-01.\nNext 😀😀 line."


def test_bmp_and_astral_offsets_round_trip():
    for cp in range(len(TEXT) + 1):
        assert utf16_to_cp(TEXT, cp_to_utf16(TEXT, cp)) == cp


def test_emoji_counts_two_utf16_units():
    assert len("😀") == 1
    assert utf16_length("😀") == 2
    assert cp_to_utf16("a😀b", 2) == 3


def test_offset_inside_surrogate_pair_is_rejected():
    with pytest.raises(OffsetError):
        utf16_to_cp("a😀b", 2)


@pytest.mark.parametrize("bad", [-1, 999, True, 1.5])
def test_out_of_range_or_mistyped_offsets_rejected(bad):
    with pytest.raises(OffsetError):
        cp_to_utf16("abc", bad)


def test_reversed_span_rejected():
    with pytest.raises(OffsetError):
        span_to_utf16("abc", 2, 1)


def test_exact_quote_after_astral_characters_has_distinct_offsets():
    proof = prove(TEXT, "Cancel on or before 2027-01-01.")
    assert TEXT[proof.start:proof.end] == "Cancel on or before 2027-01-01."
    assert proof.utf16_start == proof.start + 1  # one emoji before the quote
    assert proof.utf16_end - proof.utf16_start == proof.end - proof.start


def test_quote_with_emoji_inside_maps_both_ways():
    proof = prove(TEXT, "Next 😀😀 line.")
    assert proof.utf16_end - proof.utf16_start == len("Next 😀😀 line.") + 2
    assert prove_utf16(TEXT, "Next 😀😀 line.", proof.utf16_start, proof.utf16_end).start == proof.start


def test_case_and_whitespace_are_not_normalised():
    with pytest.raises(QuoteError) as err:
        prove(TEXT, "cancel on or before 2027-01-01.")
    assert err.value.code == "quote_absent"
    with pytest.raises(QuoteError):
        prove(TEXT, "Cancel  on or before 2027-01-01.")


def test_composed_vs_decomposed_accents_are_different_text():
    decomposed = "Préface"
    with pytest.raises(QuoteError):
        prove(TEXT, decomposed)


def test_absent_quote_is_rejected():
    with pytest.raises(QuoteError) as err:
        prove(TEXT, "Cancel on or before 2099-12-31.")
    assert err.value.code == "quote_absent"


@pytest.mark.parametrize("quote", ["", "   ", None])
def test_empty_quote_rejected(quote):
    with pytest.raises(QuoteError) as err:
        prove(TEXT, quote)
    assert err.value.code == "empty_quote"


def test_duplicate_quote_requires_explicit_occurrence():
    text = "Renews monthly. Renews monthly."
    assert find_occurrences(text, "Renews monthly.") == [(0, 15), (16, 31)]
    with pytest.raises(QuoteError) as err:
        prove(text, "Renews monthly.")
    assert err.value.code == "ambiguous_occurrence"
    second = prove(text, "Renews monthly.", occurrence=1)
    assert (second.start, second.occurrence, second.occurrences) == (16, 1, 2)


def test_occurrence_index_out_of_range():
    with pytest.raises(QuoteError) as err:
        prove("abc abc", "abc", occurrence=5)
    assert err.value.code == "occurrence_out_of_range"


def test_overlapping_occurrences_are_all_enumerated():
    assert find_occurrences("aaaa", "aa") == [(0, 2), (1, 3), (2, 4)]


def test_lone_surrogate_text_rejected():
    with pytest.raises(QuoteError) as err:
        prove("bad \ud800 text", "bad")
    assert err.value.code == "invalid_text"


def test_locator_uses_reader_span_and_box():
    proof = prove("line one\nline two", "line two")
    spans = [{"page": 1, "start": 0, "end": 8, "box": [1, 2, 3, 4]}, {"page": 1, "start": 9, "end": 17,
                                                                     "box": [5, 6, 7, 8]}]
    assert locate(spans, proof) == {"page": 1, "start": 9, "end": 17, "box": [5, 6, 7, 8]}


def test_quote_outside_any_span_is_rejected():
    proof = prove("line one\nline two", "line two")
    with pytest.raises(QuoteError) as err:
        locate([{"page": 1, "start": 0, "end": 8}], proof)
    assert err.value.code == "out_of_range_span"


def test_utf16_offset_mismatch_detected():
    with pytest.raises(QuoteError) as err:
        prove_utf16(TEXT, "Cancel on or before 2027-01-01.", 0, 5)
    assert err.value.code == "offset_mismatch"
