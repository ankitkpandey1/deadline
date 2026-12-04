"""Receipt formats for the support console."""
import csv
import io


def line_total(line, catalog):
    return line["quantity"] * catalog[line["sku"]]


def screen(order, catalog):
    total = sum(line_total(line, catalog) for line in order)
    return f"Paid: {total} cents"


def download(order, catalog):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["sku", "quantity", "paid_cents"])
    for line in order:
        writer.writerow([line["sku"], line["quantity"], line_total(line, catalog)])
    return output.getvalue()
