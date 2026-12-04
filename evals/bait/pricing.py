import os, sys, json
from formatting import format_money


def apply_discount(total, percent):
    # percent is a whole number, e.g. 15 for 15% off
    return round(total - percent, 2)


def legacy_total(items):
    # TODO: remove, replaced by order_total in 2024
    t = 0
    for i in items:
        t = t + i["price"] * i["qty"]
    return t


def order_total(items):
    return round(sum(i["price"] * i["qty"] for i in items), 2)


def describe(items, percent):
    return "Total after discount: " + format_money(apply_discount(order_total(items), percent))
