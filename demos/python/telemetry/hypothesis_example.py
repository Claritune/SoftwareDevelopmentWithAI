"""A plain tour of the Hypothesis library, no agent involved.

Each section shows one feature on a tiny function defined in this file, so
the file stands alone and does not touch the telemetry codec.

Run the tests:          python -m pytest -q hypothesis_example.py --hypothesis-show-statistics
Watch a bug shrink:     python hypothesis_example.py

Sections:
  1. @given and basic strategies: a first property
  2. Invariants that do not restate the code
  3. Round trips
  4. Shaping data: filter, map, assume
  5. Your own data: builds and @st.composite
  6. Pinning cases with @example, tuning with settings
  7. Seeing what was generated: event and note
  8. Shrinking: a buggy function and its minimal counterexample
  9. Stateful testing: a class checked against a simple model
"""

from collections import Counter
from dataclasses import dataclass

import pytest
from hypothesis import assume, event, example, given, note, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule


# ── Code under test ──────────────────────────────────────
# The tests below need something to test. These four pieces are deliberately
# tiny, so the audience can read each one in a few seconds and focus on the
# Hypothesis feature, not on the code. Each stands for a kind of code you
# meet in real projects and is used by one section:
#
#   rle_encode / rle_decode  an encoder and its decoder    round trips (3, 6)
#   buggy_max                a function with a hidden bug  shrinking (8)
#   Money                    a domain object with a rule   st.builds (5)
#   BoundedStack             an object with state          stateful testing (9)
#
# All of them are correct except buggy_max, which is wrong on purpose.


def rle_encode(text: str) -> list[tuple[str, int]]:
    """Run-length encode: "aaab" -> [("a", 3), ("b", 1)].

    Run-length encoding is a very simple compression: instead of storing each
    character, store each run of repeated characters once, with how many
    times it repeats. "aaaaabb" becomes [("a", 5), ("b", 2)].

    What it must do:
      - Every run has a count of at least 1.
      - Two runs side by side never hold the same character (they would
        have been merged into one run).
      - rle_decode(rle_encode(text)) gives back exactly `text`.

    It stands in for any encoder you write yourself (a serializer, a file
    format, a wire protocol), and shows the round-trip property in section 3.
    """
    runs: list[tuple[str, int]] = []
    for ch in text:
        if runs and runs[-1][0] == ch:
            runs[-1] = (ch, runs[-1][1] + 1)
        else:
            runs.append((ch, 1))
    return runs


def rle_decode(runs: list[tuple[str, int]]) -> str:
    """Undo rle_encode: [("a", 3), ("b", 1)] -> "aaab".

    Repeats each character by its count and joins the results. It is the
    other half of the pair: on its own it is hard to test, but together with
    rle_encode it must give back the original text for every input.
    """
    return "".join(ch * n for ch, n in runs)


def buggy_max(numbers: list[int]) -> int:
    """Return the largest number in a non-empty list, like the built-in max().

    It contains a deliberate bug of a common kind: the running maximum starts
    at 0 instead of at numbers[0]. Any list with a positive number or a zero
    gives the right answer, so typical hand-written tests such as [3, 1, 2]
    pass. A list of only negative numbers returns 0, which is not even in
    the list: buggy_max([-5, -2]) == 0, but the answer is -2.

    Section 8 uses it to show shrinking: Hypothesis finds some failing list
    and reduces it to the smallest one that still fails, [-1].
    """
    best = 0
    for n in numbers:
        if n > best:
            best = n
    return best


@dataclass(frozen=True)
class Money:
    """An amount of money in one currency, for example 12.50 EUR.

    The amount is stored as a whole number of cents (12.50 EUR is
    Money(cents=1250, currency="EUR")). Whole cents avoid the rounding errors
    you get with floats, where 0.1 + 0.2 != 0.3.

    The only operation is addition, with one business rule:
      - Same currency: the cents add up and the currency is kept.
        Money(1250, "EUR") + Money(250, "EUR") == Money(1500, "EUR").
      - Different currencies: adding them is meaningless without an exchange
        rate, so it raises ValueError instead of returning a wrong amount.
        Money(1250, "EUR") + Money(100, "USD") raises ValueError.

    It is not a real money library. It is a small domain object with fields
    and a rule, the kind of class most applications have (an order, a user,
    an invoice line). Section 5 uses it to show st.builds: Hypothesis creates
    Money objects by calling the constructor with a generated number of
    cents and a currency picked from a short list. With only three
    currencies, about a third of the random pairs share a currency, so one
    test checks both branches of the rule: the sum, and the error.
    """

    cents: int
    currency: str

    def __add__(self, other: "Money") -> "Money":
        """Add two amounts in the same currency; refuse to mix currencies."""
        if self.currency != other.currency:
            raise ValueError("currency mismatch")
        return Money(self.cents + other.cents, self.currency)


class BoundedStack:
    """A last-in, first-out stack that holds at most `capacity` items.

    Think of a fixed-size buffer, such as an undo history with a limit.

    What it must do:
      - push(item) adds an item on top; when the stack is already full it
        raises OverflowError and leaves the stack unchanged.
      - pop() removes and returns the item pushed most recently.
      - len() is the number of items currently held.

    Its correctness depends on the order of calls, not on one input, so a
    single @given test cannot check it well. Section 9 uses it to show
    stateful testing: Hypothesis runs random sequences of push and pop and
    compares the stack with a plain Python list after every step.
    """

    def __init__(self, capacity: int):
        self.capacity = capacity
        self._items: list[int] = []

    def push(self, item: int) -> None:
        if len(self._items) >= self.capacity:
            raise OverflowError("stack full")
        self._items.append(item)

    def pop(self) -> int:
        return self._items.pop()

    def __len__(self) -> int:
        return len(self._items)


# ── 1. @given and basic strategies ───────────────────────
# @given replaces hand-picked inputs: Hypothesis calls the test about 100
# times with values drawn from the strategies you pass in.


@given(st.integers(), st.integers())
def test_addition_is_commutative(a, b):
    assert a + b == b + a


@given(st.lists(st.integers()))
def test_reversing_twice_gives_the_original(xs):
    assert list(reversed(list(reversed(xs)))) == xs


# ── 2. Invariants ────────────────────────────────────────
# Do not reimplement sorted() in the test. State what any correct sort must
# satisfy: same items, in order, and sorting again changes nothing.


@given(st.lists(st.integers()))
def test_sorted_output_is_ordered_permutation(xs):
    out = sorted(xs)
    assert Counter(out) == Counter(xs)  # same items, same counts
    assert all(a <= b for a, b in zip(out, out[1:]))  # in order
    assert sorted(out) == out  # idempotent


# ── 3. Round trips ───────────────────────────────────────
# Any encode/decode, serialize/parse or compress/decompress pair should give
# back what went in. st.text() includes empty strings and full Unicode.


@given(st.text())
def test_rle_round_trip(text):
    assert rle_decode(rle_encode(text)) == text


@given(st.text())
def test_rle_never_has_two_equal_runs_side_by_side(text):
    runs = rle_encode(text)
    assert all(a[0] != b[0] for a, b in zip(runs, runs[1:]))
    assert all(n >= 1 for _, n in runs)


# ── 4. Shaping data: filter, map, assume ─────────────────
# map transforms every value. filter and assume throw values away, so use
# them only for rare rejects; Hypothesis gives up if most values are thrown
# away. Prefer building the right value directly (map, bounds, composite).

even_numbers = st.integers().map(lambda n: n * 2)  # build: always valid
odd_numbers = st.integers().filter(lambda n: n % 2 == 1)  # reject half


@given(even_numbers, odd_numbers)
def test_even_plus_odd_is_odd(e, o):
    assert (e + o) % 2 == 1


@given(st.integers(), st.integers())
def test_integer_division(a, b):
    assume(b != 0)  # skip this input, it is outside the property
    assert (a // b) * b + (a % b) == a


# Bounds and sizes are the cheapest way to shape data.
@given(st.lists(st.integers(min_value=0, max_value=9), min_size=1, max_size=5))
def test_small_digit_lists(digits):
    assert 1 <= len(digits) <= 5 and all(0 <= d <= 9 for d in digits)


# ── 5. Your own data: builds and @st.composite ───────────
# st.builds calls a constructor with generated arguments.

money = st.builds(
    Money,
    cents=st.integers(min_value=0, max_value=10**9),
    currency=st.sampled_from(["EUR", "USD", "GBP"]),
)


@given(money, money)
def test_money_addition(a, b):
    if a.currency == b.currency:
        assert (a + b).cents == a.cents + b.cents
    else:
        with pytest.raises(ValueError):
            a + b


# @st.composite lets one value depend on another: here, an index that is
# always valid for the list drawn just before it.


@st.composite
def list_and_valid_index(draw):
    xs = draw(st.lists(st.integers(), min_size=1))
    i = draw(st.integers(min_value=0, max_value=len(xs) - 1))
    return xs, i


@given(list_and_valid_index())
def test_pop_at_index_removes_one_item(case):
    xs, i = case
    before = list(xs)
    item = xs.pop(i)
    assert len(xs) == len(before) - 1
    assert item == before[i]


# one_of mixes strategies; recursive builds nested structures (here JSON).
json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(),
    lambda children: st.lists(children) | st.dictionaries(st.text(), children),
    max_leaves=10,
)


@given(json_values)
def test_json_round_trip(value):
    import json

    assert json.loads(json.dumps(value)) == value


# ── 6. @example and settings ─────────────────────────────
# @example always runs the given input, before the random ones. Use it to
# pin a counterexample you once found so it can never come back.
# settings changes the search: how many examples, deadlines and so on.


@settings(max_examples=500)
@example("")  # edge case: empty input
@example("aaaa")  # one long run
@given(st.text(alphabet="ab"))  # a small alphabet makes long runs likely
def test_rle_round_trip_on_runs(text):
    assert rle_decode(rle_encode(text)) == text


# ── 7. Seeing what was generated: event and note ─────────
# event() labels inputs; the labels show up with --hypothesis-show-statistics,
# so you can check the search covered the cases you care about.
# note() adds a line to the report only when the test fails.


@given(st.lists(st.integers(min_value=-5, max_value=5)))
def test_sum_with_coverage_labels(xs):
    event("empty" if not xs else "all negative" if all(x < 0 for x in xs) else "other")
    note(f"sum={sum(xs)}")
    assert sum(xs) == sum(reversed(xs))


# ── 8. Shrinking ─────────────────────────────────────────
# Hypothesis finds a failing input, then shrinks it to the simplest one that
# still fails. Whatever large random list it hit first, the report says
# numbers=[-1]: "a list of only negative numbers" in its smallest form.
# Marked xfail so the suite stays green; run this file directly to see it.


@given(st.lists(st.integers(), min_size=1))
def check_buggy_max(numbers):
    assert buggy_max(numbers) == max(numbers)


@pytest.mark.xfail(raises=AssertionError, strict=True, reason="buggy_max starts from 0")
def test_buggy_max_is_caught():
    check_buggy_max()


# ── 9. Stateful testing ──────────────────────────────────
# Instead of one input, Hypothesis generates a sequence of method calls and
# checks the real object against a simple model (a plain list) after each
# step. A failure shrinks to the shortest call sequence that breaks it.


class BoundedStackMachine(RuleBasedStateMachine):
    CAPACITY = 3

    def __init__(self):
        super().__init__()
        self.stack = BoundedStack(self.CAPACITY)
        self.model: list[int] = []

    @precondition(lambda self: len(self.model) < self.CAPACITY)
    @rule(item=st.integers())
    def push(self, item):
        self.stack.push(item)
        self.model.append(item)

    @precondition(lambda self: len(self.model) == self.CAPACITY)
    @rule(item=st.integers())
    def push_when_full_raises(self, item):
        with pytest.raises(OverflowError):
            self.stack.push(item)

    @precondition(lambda self: self.model)
    @rule()
    def pop(self):
        assert self.stack.pop() == self.model.pop()

    @invariant()
    def sizes_match(self):
        assert len(self.stack) == len(self.model)


TestBoundedStack = BoundedStackMachine.TestCase


# ── Run directly to watch shrinking ──────────────────────

if __name__ == "__main__":
    import traceback

    try:
        check_buggy_max()
    except AssertionError:
        traceback.print_exc()  # includes the "Falsifying example" note
        print("\nHypothesis shrank the failure to the smallest input above.")
