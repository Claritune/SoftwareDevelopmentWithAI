"""Reference properties for fwversion, written from SPEC.md only.

Original code:   python -m pytest -q instructor/solution/test_properties.py
Reference fix:   IMPL=fixed python -m pytest -q instructor/solution/test_properties.py --hypothesis-show-statistics
"""
import os
import sys
from pathlib import Path

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

settings.register_profile(
    "demo", derandomize=True, database=None, report_multiple_bugs=False,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("demo")

if os.environ.get("IMPL") == "fixed":
    sys.path.insert(0, str(Path(__file__).parent))
    import fwversion_fixed as fw
else:
    import fwversion as fw

# ---------- strategies, from the Format section of SPEC.md ----------

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-"

numbers = st.integers(0, 10**6).map(str)
numeric_ids = st.integers(0, 10**6).map(str)
other_ids = st.text(ALPHABET, min_size=1, max_size=8).filter(lambda s: not s.isdigit())
pre_ids = st.one_of(numeric_ids, other_ids)
build_ids = st.text(ALPHABET, min_size=1, max_size=8)


@st.composite
def version_strings(draw):
    text = ".".join(draw(st.tuples(numbers, numbers, numbers)))
    pre = draw(st.lists(pre_ids, max_size=3))
    build = draw(st.lists(build_ids, max_size=2))
    if pre:
        text += "-" + ".".join(pre)
    if build:
        text += "+" + ".".join(build)
    return text


versions = version_strings().map(fw.parse)


@st.composite
def near_valid_strings(draw):
    """A valid string with one small change: the inputs where a parser is most likely wrong."""
    text = draw(version_strings())
    i = draw(st.integers(0, len(text)))
    edit = draw(st.sampled_from(["insert", "delete", "replace"]))
    char = draw(st.sampled_from(["0", ".", "-", "+", "٣", "²", " ", ""]))
    if edit == "insert":
        return text[:i] + char + text[i:]
    if edit == "delete":
        return text[:i] + text[i + 1:]
    return text[:i] + char + text[i + 1:]


def sign(x):
    return (x > 0) - (x < 0)


def oracle_key(v):
    """Ordering key written directly from rules 1 to 3 of SPEC.md."""
    pre = tuple((0, int(i), "") if i.isascii() and i.isdigit() else (1, 0, i) for i in v.prerelease)
    return ((v.major, v.minor, v.patch), not v.prerelease, pre)


# ---------- properties ----------

@given(version_strings())
def test_round_trip(text):
    assert str(fw.parse(text)) == text


@given(st.text(max_size=20))
def test_parse_never_crashes(text):
    try:
        fw.parse(text)
        event("accepted")
    except fw.VersionError:
        event("rejected")


@given(near_valid_strings())
def test_accepted_strings_are_canonical(text):
    """Anything parse accepts must be valid, so it prints back unchanged."""
    try:
        v = fw.parse(text)
    except fw.VersionError:
        event("rejected")
        return
    event("accepted")
    assert str(v) == text


@given(versions, versions)
def test_ordering_matches_the_spec(a, b):
    expected = sign((oracle_key(a) > oracle_key(b)) - (oracle_key(a) < oracle_key(b)))
    event("same precedence" if expected == 0 else "different")
    assert fw.compare(a, b) == expected


@given(versions, versions)
def test_operators_agree_with_compare(a, b):
    c = fw.compare(a, b)
    assert (a < b) == (c < 0) and (a > b) == (c > 0) and (a <= b) == (c <= 0)


@given(versions, versions)
def test_same_precedence_means_equal_except_build(a, b):
    """The spec gap, after the human's decision (see instructor/NOTES.md).

    The first version of this property was `(compare(a, b) == 0) == (a == b)`.
    It fails on a=0.0.0, b=0.0.0+0: the spec says build doesn't affect ordering,
    but never says whether two builds of one version are equal. Decision: they are
    different images, so == compares build too. The property now says exactly that.
    """
    same_precedence = fw.compare(a, b) == 0
    same_except_build = (a.major, a.minor, a.patch, a.prerelease) == (b.major, b.minor, b.patch, b.prerelease)
    assert same_precedence == same_except_build
    assert (a == b) == (same_except_build and a.build == b.build)


@given(versions, st.sampled_from(["major", "minor", "patch"]))
def test_bump(v, part):
    bumped = fw.bump(v, part)
    expected = {
        "major": (v.major + 1, 0, 0),
        "minor": (v.major, v.minor + 1, 0),
        "patch": (v.major, v.minor, v.patch + 1),
    }[part]
    assert (bumped.major, bumped.minor, bumped.patch) == expected
    assert bumped.prerelease == () and bumped.build == ()
    assert bumped > v


@given(st.lists(versions, max_size=8), st.booleans())
def test_latest(vs, include_pre):
    candidates = [v for v in vs if include_pre or not v.prerelease]
    result = fw.latest(vs, include_prerelease=include_pre)
    if not candidates:
        assert result is None
    else:
        best = max(candidates, key=oracle_key)  # max returns the first of equal keys
        assert result is best, "ties go to the first in the list"


# ---------- examples from SPEC.md, pinned ----------

def test_spec_examples():
    p = fw.parse
    assert p("2.4.0-rc.9") < p("2.4.0-rc.10")
    assert p("1.0.0-rc.1") < p("1.0.0")
    assert p("1.0.0-alpha") < p("1.0.0-beta")
    assert p("1.0.0-1") < p("1.0.0-alpha")
    assert p("1.0.0-rc") < p("1.0.0-rc.1")
    assert fw.compare(p("1.0.0+a"), p("1.0.0+b")) == 0
