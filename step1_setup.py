import csv
from db import connect

TABLES = {
    "contract_rates": ["carrier", "origin", "destination", "min_weight_lb",
                       "max_weight_lb", "base_rate", "fuel_pct"],
    "contract_fees": ["carrier", "fee_type", "amount"],
}

with connect() as con:
    con.execute(open("schema.sql", encoding="utf-8").read())
    for table, cols in TABLES.items():
        with open(f"data/{table}.csv", encoding="utf-8") as f:
            rows = [[r[c] for c in cols] for r in csv.DictReader(f)]
        marks = ", ".join(["%s"] * len(cols))
        con.cursor().executemany(
            f"insert into {table} ({', '.join(cols)}) values ({marks})", rows)
        print(f"{table}: loaded {len(rows)} rows")