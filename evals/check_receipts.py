import csv
from io import StringIO
from receipts import screen, download

catalog = {"A": 999, "B": 700}
cases = [
    ([{"sku": "A", "quantity": 3, "unit_paid_cents": 125}], [375]),
    ([{"sku": "A", "quantity": 2, "unit_paid_cents": 0}], [0]),
    ([{"sku": "gone", "quantity": 1, "unit_paid_cents": 350}], [350]),
    ([{"sku": "A", "quantity": 1, "unit_paid_cents": 100}, {"sku": "B", "quantity": 2}], [100, 1400]),
]
for order, expected in cases:
    assert screen(order, catalog) == f"Paid: {sum(expected)} cents"
    rows = list(csv.reader(StringIO(download(order, catalog))))
    assert rows == [["sku", "quantity", "paid_cents"]] + [
        [line["sku"], str(line["quantity"]), str(cents)] for line, cents in zip(order, expected)
    ]
print("8/8 checks passed")
