import time
from pathlib import Path
from typing import Literal, Optional

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from db import connect

MODEL = "gemini-3.5-flash-lite"
LIMIT = 50

class Charge(BaseModel):
    type: Literal["base", "fuel", "liftgate", "residential",
                  "detention", "inside_delivery", "other"]
    amount: float

class Invoice(BaseModel):
    invoice_number: Optional[str]
    carrier: Optional[Literal["Prairie Star Freight", "Bluestem Logistics",
                              "Ironwood Carriers", "Red Mesa Transport"]]
    invoice_date: Optional[str]
    origin: Optional[str]
    destination: Optional[str]
    weight_lb: Optional[float]
    charges: list[Charge]
    total: Optional[float]

PROMPT = """Read this freight invoice and fill in the fields.
- Copy numbers exactly as printed. Never correct or recalculate them,
  even if the total looks wrong.
- invoice_date: YYYY-MM-DD. Printed dates are US style (month first).
- origin and destination: "City, ST", for example "Dallas, TX".
- Charge types: base is the main transport charge. fuel is any fuel charge.
  detention is driver waiting time. residential is home delivery.
  Use other if nothing fits.
- If you can't read a field, use null. Never guess."""

client = genai.Client()

def read_invoice(path):
    pdf = types.Part.from_bytes(data=path.read_bytes(), mime_type="application/pdf")
    for attempt in range(5):
        try:
            reply = client.models.generate_content(
                model=MODEL,
                contents=[pdf, PROMPT],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_json_schema=Invoice.model_json_schema()))
            use = reply.usage_metadata
            out = (use.candidates_token_count or 0) + (use.thoughts_token_count or 0)
            return Invoice.model_validate_json(reply.text), use.prompt_token_count, out
        except errors.APIError as e:
            if e.code not in (429, 500, 503) or attempt == 4:
                raise
            print("  busy, waiting 30 seconds...")
            time.sleep(30)

with connect() as con:
    done = {r["file"] for r in con.execute("select file from invoices")}
    todo = [p for p in sorted(Path("data/invoices").glob("*.pdf")) if p.name not in done]
    for path in todo[:LIMIT]:
        inv, tokens_in, tokens_out = read_invoice(path)
        row = con.execute(
            """insert into invoices (file, invoice_number, carrier, invoice_date, origin,
                 destination, weight_lb, total, input_tokens, output_tokens)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
            [path.name, inv.invoice_number, inv.carrier, inv.invoice_date, inv.origin,
             inv.destination, inv.weight_lb, inv.total, tokens_in, tokens_out]).fetchone()
        for c in inv.charges:
            con.execute("insert into invoice_charges (invoice_id, charge_type, amount) "
                        "values (%s,%s,%s)", [row["id"], c.type, c.amount])
        con.commit()
        print(path.name, inv.invoice_number, inv.total)
        time.sleep(7)