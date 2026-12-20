from nightly_report.junit import parse_file

XML = """<?xml version="1.0"?>
<testsuite name="s">
  <testcase classname="power.rails" name="test_vcc" time="0.5"/>
  <testcase classname="power.rails" name="test_vbat" time="0.7"><failure message="low">x</failure></testcase>
  <testcase classname="power.rails" name="test_slow" time="0"><skipped/></testcase>
</testsuite>
"""


def test_parse_file(tmp_path):
    f = tmp_path / "r.xml"
    f.write_text(XML)
    results = parse_file(f, "bench-01")
    assert [r.status for r in results] == ["passed", "failed", "skipped"]
    assert results[1].message == "low"
    assert results[0].test_id == "power.rails::test_vcc"
