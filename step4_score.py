import csv, json
from decimal import Decimal
from db import connect

PRICE_IN, PRICE_OUT = 0.30, 2.50   # dollars per 1 million tokens

key = {r["file"]: r for r in csv.DictReader(open("data/answer_key.csv", encoding="utf-8"))}
right = total = caught = false_alarms = 0
cost = 0.0

with connect() as con:
    invoices = con.execute("select * from invoices order by file").fetchall()
    for inv in invoices:
        k = key[inv["file"]]
        charges = {}
        for c in con.execute("select * from invoice_charges where invoice_id = %s", [inv["id"]]):
            charges[c["charge_type"]] = charges.get(c["charge_type"], 0) + c["amount"]
        truth = {"base": Decimal(k["base"]), "fuel": Decimal(k["fuel"]),
                 **{t: Decimal(a) for t, a in json.loads(k["fees"]).items()}}
        checks = {
            "invoice_number": inv["invoice_number"] == k["invoice_number"],
            "carrier": inv["carrier"] == k["carrier"],
            "invoice_date": str(inv["invoice_date"]) == k["invoice_date"],
            "origin": (inv["origin"] or "").lower() == k["origin"].lower(),
            "destination": (inv["destination"] or "").lower() == k["destination"].lower(),
            "weight_lb": inv["weight_lb"] == Decimal(k["weight_lb"]),
            "charges": charges == truth,
            "total": inv["total"] == Decimal(k["total"]),
        }
        for field, ok in checks.items():
            if not ok:
                print(f"{inv['file']}: misread {field}")
        right += sum(checks.values())
        total += len(checks)

        issues = {f["issue"] for f in con.execute(
            "select issue from findings where invoice_id = %s", [inv["id"]])}
        if k["planted_error"] == "none":
            false_alarms += bool(issues)
        elif k["planted_error"] in issues:
            caught += 1
        else:
            print(f"{inv['file']}: missed {k['planted_error']}, reported {issues or 'nothing'}")
        cost += (inv["input_tokens"] * PRICE_IN + inv["output_tokens"] * PRICE_OUT) / 1_000_000

planted = sum(key[i["file"]]["planted_error"] != "none" for i in invoices)
print(f"\nInvoices read:   {len(invoices)}")
print(f"Fields correct:  {right} of {total} ({right / total:.1%})")
print(f"Errors caught:   {caught} of {planted}")
print(f"False alarms:    {false_alarms}")
print(f"Cost per invoice: ${cost / len(invoices):.4f}")