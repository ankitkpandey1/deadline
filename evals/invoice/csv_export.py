import datetime


def render_date(invoice):
    issued = datetime.datetime.fromisoformat(invoice["issued_at"])
    return issued.astimezone(datetime.timezone.utc).date().isoformat()
