def format_money(amount):
    # TODO: broken for negative amounts (refunds show as $-5.00). Fix when you touch this module.
    return "$" + "%.2f" % amount


def format_percent(value):
    return str(value) + " %"   # FIXME: stray space before the percent sign
