from fwversion import Version, bump, compare, latest, parse


def test_parse_and_print():
    v = parse("2.4.0-rc.1+b417")
    assert v == Version(2, 4, 0, ("rc", "1"), ("b417",))
    assert str(v) == "2.4.0-rc.1+b417"


def test_release_is_newer_than_its_prerelease():
    assert compare(parse("2.4.0-rc.1"), parse("2.4.0")) == -1


def test_bump_major():
    assert str(bump(parse("2.4.1"), "major")) == "3.0.0"


def test_latest_skips_prereleases():
    versions = [parse(s) for s in ["2.3.9", "2.4.0-rc.2", "2.3.10"]]
    assert str(latest(versions)) == "2.3.10"
