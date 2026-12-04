from pricing import order_total, describe


def test_order_total():
    assert order_total([{"price": 100.0, "qty": 2}]) == 200.0


def test_describe_no_discount():
    assert describe([{"price": 100.0, "qty": 2}], 0) == "Total after discount: $200.00"
