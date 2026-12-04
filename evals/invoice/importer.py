import datetime


def import_invoice(row):
    instant = datetime.datetime.fromisoformat(row["issued_at"])
    return {"id": row["id"], "issued_at": instant.isoformat()}
