from decimal import Decimal, ROUND_HALF_UP
from db import connect

def cents(x):
    return x.quantize(Decimal("0.01"), ROUND_HALF_UP)

def check(inv, paid, rate, fees, seen):
    """Returns a list of (issue, overcharge)."""
    if rate is None or inv["total"] is None or "base" not in paid or "fuel" not in paid:
        return [("needs_a_person", None)]
    if (inv["carrier"], inv["invoice_number"]) in seen:
        return [("duplicate", inv["total"])]
    found = []
    if paid["base"] != rate["base_rate"]:
        found.append(("wrong_base_rate", paid["base"] - rate["base_rate"]))
    fuel = cents(rate["base_rate"] * rate["fuel_pct"] / 100)
    if paid["fuel"] != fuel:
        found.append(("wrong_fuel", paid["fuel"] - fuel))
    for kind, amount in paid.items():
        if kind not in ("base", "fuel") and amount != fees.get((inv["carrier"], kind)):
            found.append(("unapproved_fee", amount - fees.get((inv["carrier"], kind), 0)))
    if sum(paid.values()) != inv["total"]:
        found.append(("bad_total", inv["total"] - sum(paid.values())))
    return found

with connect() as con:
    con.execute("delete from findings")
    fees = {(f["carrier"], f["fee_type"]): f["amount"]
            for f in con.execute("select * from contract_fees")}
    seen, flagged = set(), 0
    for inv in con.execute("select * from invoices order by file").fetchall():
        paid = {}
        for c in con.execute("select * from invoice_charges where invoice_id = %s", [inv["id"]]):
            paid[c["charge_type"]] = paid.get(c["charge_type"], Decimal(0)) + c["amount"]
        rate = con.execute(
            """select * from contract_rates where carrier = %s
               and lower(origin) = lower(%s) and lower(destination) = lower(%s)
               and %s between min_weight_lb and max_weight_lb""",
            [inv["carrier"], inv["origin"], inv["destination"], inv["weight_lb"]]).fetchone()
        found = check(inv, paid, rate, fees, seen)
        seen.add((inv["carrier"], inv["invoice_number"]))
        for issue, over in found:
            con.execute("insert into findings (invoice_id, issue, overcharge) values (%s,%s,%s)",
                        [inv["id"], issue, over])
            print(inv["file"], issue, over)
        con.execute("update invoices set status = %s where id = %s",
                    ["needs_review" if found else "approved", inv["id"]])
        flagged += bool(found)
    print(f"Flagged {flagged} invoices")