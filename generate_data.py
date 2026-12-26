"""Creates synthetic freight invoices, contract rates and an answer key.

Setup:  pip install reportlab pymupdf pillow
Run:    python generate_data.py
Change SEED to get a different set. All companies and numbers are invented.
"""
import csv, json, random, shutil
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

SEED = 42
N_INVOICES = 50
N_SCANS = 10
ERRORS_EACH = 4      # 5 error types x 4 = 20 bad invoices
OUT = Path(__file__).parent / "data"
random.seed(SEED)

# name: (short code, fuel %, {approved fee: contract price}, main colour)
CARRIERS = {
    "Prairie Star Freight": ("PSF", Decimal("18.5"), {"liftgate": 75, "residential": 60}, "#1f4e79"),
    "Bluestem Logistics": ("BSL", Decimal("21.0"), {"liftgate": 85, "detention": 90}, "#7a1f3d"),
    "Ironwood Carriers": ("IWC", Decimal("19.25"), {"residential": 55, "inside_delivery": 110}, "#333333"),
    "Red Mesa Transport": ("RMT", Decimal("22.75"), {"detention": 80, "inside_delivery": 95}, "#a0410d"),
}
ALL_FEES = {"liftgate": 80, "residential": 65, "detention": 95, "inside_delivery": 105}
# origin, destination, miles (approximate)
LANES = [
    ("Dallas, TX", "Kansas City, MO", 550), ("Kansas City, MO", "St. Louis, MO", 250),
    ("Kansas City, MO", "Omaha, NE", 185), ("Dallas, TX", "Houston, TX", 240),
    ("Chicago, IL", "Kansas City, MO", 510), ("Kansas City, MO", "Denver, CO", 605),
    ("Memphis, TN", "Dallas, TX", 455), ("Chicago, IL", "Indianapolis, IN", 185),
    ("Tulsa, OK", "Kansas City, MO", 270), ("Kansas City, MO", "Des Moines, IA", 195),
]
BANDS = [(1, 500), (501, 2000), (2001, 10000)]
# Each carrier words its charges differently, as real ones do.
LABELS = {
    "PSF": {"base": "Linehaul", "fuel": "Fuel Surcharge", "liftgate": "Liftgate Service",
            "residential": "Residential Delivery", "detention": "Detention", "inside_delivery": "Inside Delivery"},
    "BSL": {"base": "Freight Charge", "fuel": "FSC", "liftgate": "Lift Gate at Delivery",
            "residential": "Resi Delivery Fee", "detention": "Driver Wait Time", "inside_delivery": "Inside Dlvy"},
    "IWC": {"base": "BASE RATE", "fuel": "FUEL ADJ", "liftgate": "LFTGT", "residential": "RESID",
            "detention": "DETN", "inside_delivery": "INSD DEL"},
    "RMT": {"base": "Transportation Charges", "fuel": "Fuel Recovery", "liftgate": "Tailgate Lift",
            "residential": "Home Delivery", "detention": "Waiting Time", "inside_delivery": "Delivery Inside Premises"},
}


def money(x):
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def make_rates():
    rows = []
    for carrier, (_, fuel, _, _) in CARRIERS.items():
        factor = Decimal(random.randint(92, 108)) / 100
        for o, d, miles in LANES:
            for i, (lo, hi) in enumerate(BANDS):
                base = money((Decimal(95) + Decimal(miles) * Decimal("0.42")) * [1, Decimal("1.7"), Decimal("2.9")][i] * factor)
                rows.append(dict(carrier=carrier, origin=o, destination=d, min_weight_lb=lo,
                                 max_weight_lb=hi, base_rate=base, fuel_pct=fuel))
    return rows


def make_invoice(n, rates):
    carrier = random.choice(list(CARRIERS))
    code, fuel_pct, fees, _ = CARRIERS[carrier]
    o, d, _ = random.choice(LANES)
    lo, hi = random.choice(BANDS)
    # Now and then, sit exactly on a band edge: a good test of your lookup.
    weight = random.choice([lo, hi]) if random.random() < 0.15 else random.randint(max(lo, 80), hi)
    weight = max(weight, 80)
    rate = next(r for r in rates if r["carrier"] == carrier and r["origin"] == o and r["destination"] == d
                and r["min_weight_lb"] <= weight <= r["max_weight_lb"])
    base = rate["base_rate"]
    charges = {"base": base, "fuel": money(base * fuel_pct / 100)}
    for f in random.sample(list(fees), random.choice([0, 0, 1, 1, 2])):
        charges[f] = money(fees[f])
    return dict(invoice_number=f"{code}-{20260 + n * 7 + random.randint(0, 6)}", carrier=carrier,
                invoice_date=date(2026, 7, 1) + timedelta(days=random.randint(0, 120)),
                origin=o, destination=d, weight_lb=weight, charges=charges,
                total=sum(charges.values()), error="none", overcharge=money(0))


def plant(inv, kind):
    c = inv["charges"]
    before = inv["total"]
    if kind == "wrong_base_rate":
        c["base"] = money(c["base"] * Decimal(random.randint(108, 125)) / 100)
    elif kind == "wrong_fuel":
        c["fuel"] = money(c["fuel"] * Decimal(random.randint(120, 160)) / 100)
    elif kind == "unapproved_fee":
        fee = random.choice([f for f in ALL_FEES if f not in CARRIERS[inv["carrier"]][2]])
        c[fee] = money(ALL_FEES[fee])
    inv["total"] = sum(c.values())
    if kind == "bad_total":
        inv["total"] += money(random.choice([10, 18, 45, 90, 100]))
    inv["error"], inv["overcharge"] = kind, inv["total"] - before


def make_invoices(rates):
    kinds = ["wrong_base_rate", "wrong_fuel", "unapproved_fee", "bad_total"] * ERRORS_EACH
    unique = [make_invoice(i, rates) for i in range(N_INVOICES - ERRORS_EACH)]
    bad = random.sample(range(len(unique)), len(kinds))
    for i, k in zip(bad, kinds):
        plant(unique[i], k)
    # Duplicates: a clean invoice that is billed again, later in the pile.
    clean = [x for x in unique[:30] if x["error"] == "none"]
    for src in random.sample(clean, ERRORS_EACH):
        copy = dict(src, charges=dict(src["charges"]), error="duplicate", overcharge=src["total"])
        unique.insert(random.randint(unique.index(src) + 5, len(unique)), copy)
    return unique


# ---------- PDF layouts, one per carrier ----------
def lines(inv):
    lab = LABELS[CARRIERS[inv["carrier"]][0]]
    return [(lab[k], v) for k, v in inv["charges"].items()]


def usd(v):
    return f"${v:,.2f}"


def footer(c):
    c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
    c.drawCentredString(306, 28, "Synthetic test document. Not a real invoice.")


def layout_psf(c, v, col):           # classic: colour bar and table
    c.setFillColor(col); c.rect(0, 712, 612, 80, fill=1, stroke=0)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 22); c.drawString(45, 745, v["carrier"])
    c.setFont("Helvetica", 10); c.drawString(45, 727, "billing@prairiestar.example  |  (555) 555-0142")
    c.setFont("Helvetica-Bold", 18); c.drawRightString(567, 745, "INVOICE")
    c.setFillColor(colors.black); y = 680
    for a, b in [("Invoice No.", v["invoice_number"]), ("Date", v["invoice_date"].strftime("%B %d, %Y")),
                 ("Origin", v["origin"]), ("Destination", v["destination"]), ("Billed Weight", f'{v["weight_lb"]:,} lb')]:
        c.setFont("Helvetica-Bold", 10); c.drawString(45, y, a); c.setFont("Helvetica", 10); c.drawString(150, y, b); y -= 17
    y -= 20; c.setFillColor(colors.HexColor("#e8eef4")); c.rect(45, y - 6, 522, 20, fill=1, stroke=0)
    c.setFillColor(colors.black); c.setFont("Helvetica-Bold", 10); c.drawString(52, y, "Description"); c.drawRightString(560, y, "Amount")
    c.setFont("Helvetica", 10)
    for a, b in lines(v):
        y -= 22; c.drawString(52, y, a); c.drawRightString(560, y, usd(b)); c.setStrokeColor(colors.lightgrey); c.line(45, y - 7, 567, y - 7)
    c.setFont("Helvetica-Bold", 13); c.drawString(380, y - 34, "Total Due"); c.drawRightString(560, y - 34, usd(v["total"]))


def layout_bsl(c, v, col):           # modern: two columns, total at the top
    c.setFillColor(col); c.setFont("Times-Bold", 26); c.drawString(50, 730, "Bluestem"); c.setFont("Times-Italic", 14); c.drawString(50, 712, "Logistics")
    c.setFillColor(colors.black); c.setFont("Helvetica", 9); c.drawRightString(562, 738, "AMOUNT DUE")
    c.setFont("Helvetica-Bold", 24); c.drawRightString(562, 712, usd(v["total"]))
    c.setStrokeColor(col); c.setLineWidth(2); c.line(50, 698, 562, 698)
    for x, items in [(50, [("SHIP FROM", v["origin"]), ("SHIP TO", v["destination"])]),
                     (320, [("REFERENCE", v["invoice_number"]), ("ISSUED", v["invoice_date"].strftime("%d %b %Y")), ("WEIGHT", f'{v["weight_lb"]} lbs')])]:
        y = 670
        for a, b in items:
            c.setFont("Helvetica", 8); c.setFillColor(colors.grey); c.drawString(x, y, a)
            c.setFont("Helvetica", 12); c.setFillColor(colors.black); c.drawString(x, y - 15, b); y -= 40
    y = 530
    for a, b in lines(v):
        c.setFont("Helvetica", 12); c.drawString(50, y, a); c.drawRightString(562, y, usd(b)); y -= 24
    c.setFont("Helvetica", 9); c.drawString(50, y - 20, "Payment terms: net 30. Questions? accounts@bluestem.example")


def layout_iwc(c, v, col):           # old dot-matrix style, abbreviations, US short dates
    c.setFillColor(col); c.setFont("Courier-Bold", 14); c.drawString(50, 740, "IRONWOOD CARRIERS")
    c.setFont("Courier", 10); y = 715
    o, d = v["origin"].upper(), v["destination"].upper()
    rows = ["FREIGHT BILL", "=" * 82, f'PRO/INV#: {v["invoice_number"]:<24}DATE: {v["invoice_date"]:%m/%d/%y}',
            f"FROM: {o:<28}TO: {d}", f'WT(LB): {v["weight_lb"]}', "-" * 82]
    rows += [f"{a:<30}{b:>20,.2f}" for a, b in lines(v)]
    rows += ["-" * 82, f'{"TOTAL USD":<30}{v["total"]:>20,.2f}', "", "REMIT WITHIN 30 DAYS"]
    for r in rows:
        c.drawString(50, y, r); y -= 16


def layout_rmt(c, v, col):           # letter style: shipment details inside a sentence
    c.setFillColor(col); c.setFont("Helvetica-Bold", 20); c.drawCentredString(306, 735, "RED MESA TRANSPORT")
    c.setFillColor(colors.black); c.setFont("Helvetica", 10)
    c.drawCentredString(306, 718, "Freight statement"); y = 680
    for t in [f'Statement {v["invoice_number"]}, prepared {v["invoice_date"]:%A, %B %d, %Y}.',
              f'For one shipment of {v["weight_lb"]:,} pounds collected in {v["origin"]}',
              f'and delivered to {v["destination"]}.']:
        c.drawString(70, y, t); y -= 16
    y -= 14; c.setStrokeColor(col); top = y + 14
    for a, b in lines(v):
        c.drawString(80, y, a); c.drawRightString(530, y, usd(b)); y -= 20
    c.setFont("Helvetica-Bold", 11); c.drawString(80, y, "Please pay"); c.drawRightString(530, y, usd(v["total"]))
    c.rect(70, y - 10, 472, top - y + 12, fill=0)


def write_pdf(v, path, scan):
    buf = BytesIO(); c = canvas.Canvas(buf, pagesize=letter, invariant=1)
    code, _, _, col = CARRIERS[v["carrier"]]
    {"PSF": layout_psf, "BSL": layout_bsl, "IWC": layout_iwc, "RMT": layout_rmt}[code](c, v, colors.HexColor(col))
    footer(c); c.save()
    if not scan:
        path.write_bytes(buf.getvalue()); return
    # Fake a poor scan: picture only (no text layer), tilted, grey, blurred, speckled.
    pix = pymupdf.open(stream=buf.getvalue(), filetype="pdf")[0].get_pixmap(dpi=120)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
    im = im.rotate(random.uniform(-2.2, 2.2), fillcolor=245, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.7))
    im = im.point(lambda p: int(30 + p * 0.82))
    px = im.load()
    for _ in range(2500):
        px[random.randrange(im.width), random.randrange(im.height)] = random.randint(40, 170)
    im.save(path, "PDF", resolution=120)


def write_csv(name, rows):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "invoices").mkdir(parents=True)
    rates = make_rates()
    invoices = make_invoices(rates)
    scans = set(random.sample(range(len(invoices)), N_SCANS))
    key = []
    for i, v in enumerate(invoices):
        name = f"invoice_{i + 1:03d}.pdf"
        write_pdf(v, OUT / "invoices" / name, i in scans)
        ch = v["charges"]
        key.append(dict(file=name, invoice_number=v["invoice_number"], carrier=v["carrier"],
                        invoice_date=v["invoice_date"].isoformat(), origin=v["origin"], destination=v["destination"],
                        weight_lb=v["weight_lb"], base=ch["base"], fuel=ch["fuel"],
                        fees=json.dumps({k: str(x) for k, x in ch.items() if k not in ("base", "fuel")}),
                        total=v["total"], is_scan=i in scans, planted_error=v["error"], overcharge=v["overcharge"]))
    write_csv("contract_rates.csv", rates)
    write_csv("contract_fees.csv", [dict(carrier=c, fee_type=f, amount=money(a))
                                    for c, (_, _, fees, _) in CARRIERS.items() for f, a in fees.items()])
    write_csv("answer_key.csv", key)
    print(f"Wrote {len(key)} invoices, {len(rates)} rates. Bad invoices: {sum(k['planted_error'] != 'none' for k in key)}")


if __name__ == "__main__":
    main()
