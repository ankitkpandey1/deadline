from formatting import format_money


def test_positive():
    assert format_money(5) == "$5.00"


def test_refund():
    assert format_money(-5) == "-$5.00"
