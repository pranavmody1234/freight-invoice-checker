# Freight Invoice Checker

Finds overcharges on freight invoices by checking each one against the carrier's contract.

**AI reads, code decides.** Gemini turns messy PDFs into clean data. Plain Python rules check the money, so every flag can be explained.

![Review screen showing an invoice with a wrong base rate](screenshots/review-screen.png)

*The invoice is on the left. The problem, the overcharge and the decision buttons are on the right.*

## Results

Tested on 50 synthetic invoices I generated: 4 layouts, 10 of them fake scans, 20 with a planted error.

| Measure | Result |
|---|---|
| Details read correctly | 400 of 400 |
| Planted errors caught | 20 of 20 |
| False alarms | 0 |
| Overcharges found | $3,362.77 |
| Review time per invoice | About 1.8 min by hand, 0.2 min with the tool |
| Model cost per invoice | $0.0006 at paid prices |

I timed myself checking 10 invoices by hand, then clearing the 20 flagged ones. The second time is spread over all 50, because clean invoices are approved automatically.

## How it works

**PDF → AI reads it → Postgres stores it → rules check it → a person decides**

### 1. AI reads the invoice

Carriers use different words for the same charge, such as "FSC" and "Fuel Recovery". Gemini maps them to one set of names and returns structured data, which is saved to Postgres.

![Extracted invoice data in Postgres](screenshots/extracted-data.png)

### 2. Rules find the problems

No AI is used here. Each invoice is compared with the contract, and every problem is saved with its overcharge.

![Findings table with each issue and overcharge](screenshots/findings.png)

| Issue | Meaning |
|---|---|
| `wrong_base_rate` | The base charge doesn't match the contract |
| `wrong_fuel` | The fuel charge doesn't match the contract percentage |
| `unapproved_fee` | The fee isn't in the carrier's contract, or its price is wrong |
| `bad_total` | The charges don't add up to the total |
| `duplicate` | This carrier already sent this invoice number |
| `needs_a_person` | A field is missing or no contract rate matches |

### 3. A person decides

Clean invoices are approved automatically. Flagged ones wait for someone to approve or dispute them.

![Review finished with 30 approved and 20 disputed](screenshots/review-complete.png)

## Files

| File | Purpose |
|---|---|
| `generate_data.py` | Creates the invoices, contract and answer key |
| `schema.sql` | Database tables |
| `db.py` | Database connection |
| `step1_setup.py` | Creates the tables and loads the contract |
| `step2_extract.py` | Reads each PDF with Gemini |
| `step3_check.py` | Applies the contract rules |
| `step4_score.py` | Scores the results against the answer key |
| `app.py` | Review screen |

## Run it

You need Python 3.12 or newer, a Postgres database (I used Supabase) and a Gemini API key.

Create a `.env` file:

```
DATABASE_URL=your-postgres-address
GEMINI_API_KEY=your-key
```

Then run:

```
pip install -r requirements.txt
python step1_setup.py
python step2_extract.py
python step3_check.py
python step4_score.py
streamlit run app.py
```

`step2_extract.py` reads up to `LIMIT` invoices per run and skips any that are already saved.

## Limits

- All companies and invoices are synthetic. Real ones will be messier.
- Each PDF is treated as a single shipment.
- Only one person was timed.
