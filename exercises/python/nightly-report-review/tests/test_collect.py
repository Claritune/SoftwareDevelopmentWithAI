from nightly_report.collect import collect

XML = '<testsuite name="s"><testcase classname="c" name="t" time="1"/></testsuite>'


def test_collect(tmp_path):
    run = tmp_path / "bench-01" / "run-1"
    run.mkdir(parents=True)
    (run / "r.xml").write_text(XML)
    collected = collect(tmp_path)
    assert collected["bench-01"][0] == "run-1"
    assert len(collected["bench-01"][1]) == 1
