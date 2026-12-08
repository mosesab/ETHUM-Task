import string

from solution import solution


def test_peru():
    assert solution(["P>E", "E>R", "R>U"]) == "PERU"


def test_spain_rules_out_of_order():
    assert solution(["I>N", "A>I", "P>A", "S>P"]) == "SPAIN"


def test_hungary():
    assert solution(["U>N", "G>A", "R>Y", "H>U", "N>G", "A>R"]) == "HUNGARY"


def test_cycle_is_impossible():
    assert solution(["A>B", "B>A"]) == "IMPOSSIBLE"


def test_two_successors_is_impossible():
    assert solution(["A>B", "A>C"]) == "IMPOSSIBLE"


def test_two_predecessors_is_impossible():
    assert solution(["A>C", "B>C"]) == "IMPOSSIBLE"


def test_two_separate_words_is_impossible():
    assert solution(["A>B", "C>D"]) == "IMPOSSIBLE"


def test_duplicate_rules_are_allowed():
    assert solution(["A>B", "A>B"]) == "AB"


def test_empty_rules_is_impossible():
    assert solution([]) == "IMPOSSIBLE"


def test_self_loop_is_impossible():
    assert solution(["A>A"]) == "IMPOSSIBLE"


def test_chain_with_disconnected_cycle_is_impossible():
    assert solution(["A>B", "C>D", "D>C"]) == "IMPOSSIBLE"


def test_full_alphabet_with_10000_rules():
    alphabet = string.ascii_uppercase
    chain = [f"{alphabet[i]}>{alphabet[i + 1]}" for i in range(25)]
    many_rules = (chain * 400)[:10000]
    assert solution(many_rules) == alphabet
