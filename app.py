from decimal import Decimal, ROUND_HALF_UP

import pymupdf
import streamlit as st
from db import connect

st.set_page_config(page_title="Freight Invoice Checker", layout="wide")
st.title("Freight Invoice Checker")

with connect() as con:
    counts = con.execute("select status, count(*) as n from invoices group by status").fetchall()
    st.caption("  |  ".join(f"{c['status']}: {c['n']}" for c in counts))

    waiting = con.execute(
        "select * from invoices where status = 'needs_review' order by file").fetchall()
    if not waiting:
        st.success("Nothing left to review.")
        st.stop()

    inv = waiting[0]
    left, right = st.columns(2)
    page = pymupdf.open(f"data/invoices/{inv['file']}")[0]
    left.image(page.get_pixmap(dpi=110).tobytes("png"))

    right.subheader(f"{inv['carrier']}, {inv['invoice_number']}")
    for f in con.execute("select * from findings where invoice_id = %s", [inv["id"]]):
        extra = f": ${f['overcharge']:,.2f} over" if f["overcharge"] is not None else ""
        right.error(f["issue"].replace("_", " ").capitalize() + extra)

    right.write(f"{inv['origin']} to {inv['destination']}, {inv['weight_lb']} lb")

    rate = con.execute(
        """select * from contract_rates where carrier = %s
           and lower(origin) = lower(%s) and lower(destination) = lower(%s)
           and %s between min_weight_lb and max_weight_lb""",
        [inv["carrier"], inv["origin"], inv["destination"], inv["weight_lb"]]).fetchone()
    fees = con.execute("select fee_type, amount from contract_fees where carrier = %s",
                       [inv["carrier"]]).fetchall()
    if rate:
        fuel = (rate["base_rate"] * rate["fuel_pct"] / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        allowed = ", ".join(f"{f['fee_type']} {f['amount']}" for f in fees)
        right.info(f"Contract says: base {rate['base_rate']}, fuel {fuel} "
                   f"({rate['fuel_pct']}%). Allowed fees: {allowed}")
    earlier = con.execute(
        "select file from invoices where carrier = %s and invoice_number = %s and file < %s",
        [inv["carrier"], inv["invoice_number"], inv["file"]]).fetchone()
    if earlier:
        right.info(f"Same invoice number already seen in {earlier['file']}")

    charges = con.execute("select charge_type, amount from invoice_charges where invoice_id = %s",
                          [inv["id"]]).fetchall()
    right.table([{"Charge": c["charge_type"], "Amount": f"${c['amount']:,.2f}"} for c in charges]
                + [{"Charge": "TOTAL", "Amount": f"${inv['total'] or 0:,.2f}"}])

    a, b = right.columns(2)
    choice = None
    if a.button("Approve", key="approve"):
        choice = "approved"
    if b.button("Dispute", key="dispute", type="primary"):
        choice = "disputed"
    if choice:
        con.execute("update invoices set status = %s where id = %s", [choice, inv["id"]])
        con.commit()
        st.rerun()