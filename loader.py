"""Load the cleaned NHS corridor care and RTT CSVs into Neo4j with the Python driver.

This mirrors cypher/01-04 but sends rows as parameters (UNWIND), so no import folder is needed.
Safe to re-run: every write is a MERGE.

Connection settings come from a .env file next to this module (copy .env.example to .env),
or from real environment variables, which take priority over the file:
    NEO4J_URI       default bolt://localhost:7687
    NEO4J_USER      default neo4j
    NEO4J_PASSWORD  required
    NEO4J_DATABASE  default neo4j
The same file can also hold the demo switches LOAD_DATA, WIPE and DEMO_TRUST (see .env.example).
"""
import math
import os
import re
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

# Loaded on import, from this folder, so it works whatever directory the notebook runs from.
# override=False: variables already set in the shell win over the file.
load_dotenv(Path(__file__).with_name(".env"), override=False)

BATCH = 2000
HERE = Path(__file__).parent
DATA_DIR = HERE / "data"
QUERIES_PATH = HERE / "cypher" / "05_queries.cypher"


# --------------------------------------------------------------------------- connection
def get_driver():
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD")
    if not password:
        raise RuntimeError(
            "NEO4J_PASSWORD is not set. Copy .env.example to .env in the project folder and fill it in "
            "(or set the variable in your shell)."
        )
    driver = GraphDatabase.driver(uri, auth=(user, password))
    driver.verify_connectivity()
    return driver


def database():
    return os.getenv("NEO4J_DATABASE", "neo4j")


# --------------------------------------------------------------------------- queries
def read_queries(path):
    """Parse cypher/05_queries.cypher into {name: statement}. Blocks start with '// name: <id>'."""
    text = Path(path).read_text(encoding="utf-8")
    parts = re.split(r"^// name: (\S+)\s*$", text, flags=re.M)
    return {name: body.strip().rstrip(";").strip() for name, body in zip(parts[1::2], parts[2::2])}


def run_query(driver, cypher, **params):
    records, _, keys = driver.execute_query(cypher, parameters_=params or None, database_=database())
    return pd.DataFrame([r.data() for r in records], columns=list(keys))


# --------------------------------------------------------------------------- csv helpers
def _read(path, int_cols=()):
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df = df.replace("", None)
    for c in int_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").round().astype("Int64")
    return df


def _clean(v):
    """Make a pandas value safe for the Neo4j driver (no numpy types, NaN/NA -> None)."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if hasattr(v, "item"):  # numpy scalar
        v = v.item()
    if isinstance(v, float):
        return None if math.isnan(v) else (int(v) if v.is_integer() else v)
    return v


def _rows(df):
    return [{k: _clean(v) for k, v in rec.items()} for rec in df.to_dict("records")]


def _write(driver, cypher, rows):
    for i in range(0, len(rows), BATCH):
        driver.execute_query(cypher, parameters_={"rows": rows[i:i + BATCH]}, database_=database())
    return len(rows)


# --------------------------------------------------------------------------- statements
CONSTRAINTS = [
    "CREATE CONSTRAINT region_code IF NOT EXISTS FOR (n:Region) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT icb_code IF NOT EXISTS FOR (n:ICB) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT provider_code IF NOT EXISTS FOR (n:Provider) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT commissioner_code IF NOT EXISTS FOR (n:Commissioner) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT specialty_code IF NOT EXISTS FOR (n:Specialty) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT day_date IF NOT EXISTS FOR (n:Day) REQUIRE n.date IS UNIQUE",
    "CREATE CONSTRAINT month_month IF NOT EXISTS FOR (n:Month) REQUIRE n.month IS UNIQUE",
]

Q_REGIONS = """
UNWIND $rows AS row
MERGE (r:Region {code: row.region_code})
SET r.name = row.region_name
"""

Q_ICBS = """
UNWIND $rows AS row
MERGE (i:ICB {code: row.icb_code})
SET i.name = row.icb_name
WITH i, row
MATCH (r:Region {code: row.region_code})
MERGE (i)-[:IN_REGION]->(r)
"""

Q_CC_PROVIDERS = """
UNWIND $rows AS row
MERGE (p:Provider {code: row.provider_code})
SET p:AcuteTrust,
    p.name = row.provider_name,
    p.providerType = row.provider_type,
    p.hasCorridorData = true
WITH p, row
MATCH (i:ICB {code: row.icb_code})
MERGE (p)-[:IN_ICB]->(i)
"""

Q_RTT_PROVIDERS = """
UNWIND $rows AS row
MERGE (p:Provider {code: row.provider_code})
ON CREATE SET p.name = row.provider_name, p.hasCorridorData = false
WITH p, row
WHERE NOT EXISTS { (p)-[:IN_ICB]->(:ICB) }
MATCH (i:ICB {code: row.icb_code})
MERGE (p)-[:IN_ICB]->(i)
"""

Q_CC_DAILY = """
UNWIND $rows AS row
MATCH (p:Provider {code: row.provider_code})
MERGE (d:Day {date: date(row.date)})
MERGE (p)-[r:REPORTED_ON]->(d)
SET r.ed = row.ed, r.bedAdult = row.bed_adult, r.bedPaeds = row.bed_paeds, r.bedTotal = row.bed_total
"""

Q_CC_MONTHLY = """
UNWIND $rows AS row
MATCH (p:Provider {code: row.provider_code})
MERGE (m:Month {month: row.month})
MERGE (p)-[r:MONTHLY_AVERAGE]->(m)
SET r.ed = row.ed, r.bedAdult = row.bed_adult, r.bedPaeds = row.bed_paeds, r.bedTotal = row.bed_total
"""

Q_WAITING = """
UNWIND $rows AS row
MATCH (p:Provider {code: row.provider_code})
MERGE (s:Specialty {code: row.specialty_code})
SET s.name = row.specialty_name
MERGE (p)-[w:WAITING_FOR {month: row.month}]->(s)
SET w.total = row.total, w.within18 = row.within18, w.over18 = row.over18,
    w.over52 = row.over52, w.over104 = row.over104, w.unknownClock = row.unknown_clock
"""

Q_COMMISSIONERS = """
UNWIND $rows AS row
MERGE (c:Commissioner {code: row.commissioner_code})
SET c.name = row.commissioner_name
WITH c, row
WHERE row.commissioner_icb_code IS NOT NULL
MATCH (i:ICB {code: row.commissioner_icb_code})
MERGE (c)-[:IN_ICB]->(i)
"""

Q_REFERS_TO = """
UNWIND $rows AS row
MATCH (c:Commissioner {code: row.commissioner_code})
MATCH (p:Provider {code: row.provider_code})
MERGE (c)-[r:REFERS_TO {month: row.month}]->(p)
SET r.total = row.total, r.over18 = row.over18, r.over52 = row.over52
"""

CC_INTS = ["ed", "bed_adult", "bed_paeds", "bed_total"]


# --------------------------------------------------------------------------- load
def load_all(driver, data_dir="data", wipe=False):
    """Create constraints and load every CSV in data_dir. Returns {step: rows_sent}."""
    d = Path(data_dir)
    if not (d / "cc_daily.csv").exists():
        raise FileNotFoundError(
            f"Cleaned CSVs not found in {d}. They are not stored in git: download the two NHS England files "
            "into ./raw and run `uv run python preprocess.py` (see README, 'Getting the data')."
        )
    if wipe:
        driver.execute_query("MATCH (n) DETACH DELETE n", database_=database())
    for stmt in CONSTRAINTS:
        driver.execute_query(stmt, database_=database())

    steps = [
        ("regions", Q_REGIONS, _read(d / "regions.csv")),
        ("icbs", Q_ICBS, _read(d / "icbs.csv")),
        ("corridor care providers", Q_CC_PROVIDERS, _read(d / "cc_providers.csv")),
        ("RTT providers", Q_RTT_PROVIDERS, _read(d / "rtt_providers.csv")),
        ("corridor care daily", Q_CC_DAILY, _read(d / "cc_daily.csv", CC_INTS)),
        ("corridor care monthly", Q_CC_MONTHLY, _read(d / "cc_monthly.csv", CC_INTS)),
        ("RTT waiting lists", Q_WAITING,
         _read(d / "rtt_waiting.csv", ["total", "within18", "over18", "over52", "over104", "unknown_clock"])),
        ("commissioners", Q_COMMISSIONERS, _read(d / "rtt_flows.csv", ["total", "over18", "over52"])),
        ("referral flows", Q_REFERS_TO, _read(d / "rtt_flows.csv", ["total", "over18", "over52"])),
    ]
    sent = {}
    for name, cypher, df in steps:
        sent[name] = _write(driver, cypher, _rows(df))
    return sent
