from limits import PASS, FAIL, Limit, Measurement, check, check_board


def test_value_in_range_passes():
    assert check(Measurement("vcc", 3.3, "V"), Limit("vcc", 3.0, 3.6, "V")) == PASS


def test_value_out_of_range_fails():
    assert check(Measurement("vcc", 4.0, "V"), Limit("vcc", 3.0, 3.6, "V")) == FAIL


def test_board_passes():
    limits = [Limit("vcc", 3.0, 3.6, "V")]
    assert check_board([Measurement("vcc", 3.3, "V")], limits).verdict == PASS
