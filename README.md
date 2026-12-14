# Corridor care and waiting times: Neo4j demo

NHS England public data only (October 2026). No patient-level data. Built for a local Neo4j 5.x
database (Neo4j Desktop Enterprise), with Graph Data Science (GDS) and Bloom available.

## What is in the folder

| Path | Purpose |
|---|---|
| `raw/` | Your two NHS England downloads (git-ignored, you create it) |
| `data/` | Cleaned CSVs built by `preprocess.py` (git-ignored, about 1 MB) |
| `preprocess.py` | Reads `raw/`, writes `data/`, and prints reconciliation checks |
| `demo.ipynb` | Jupyter notebook: shows the graph model (Mermaid), loads the graph, then runs and charts the demo queries |
| `graph_model.mmd` | Mermaid diagram of the graph model on its own (GitHub renders it; also pasteable into mermaid.live) |
| `loader.py` | Python loader used by the notebook (UNWIND batches, no import folder needed) |
| `cypher/01-04_*.cypher` | The same load as plain Cypher (`LOAD CSV`) for Neo4j Browser |
| `cypher/05_queries.cypher` | Demo queries. `demo.ipynb` reads this file, so one edit updates both |
| `pyproject.toml`, `uv.lock` | Python dependencies for `uv` |
| `.env.example` | Template for your connection details. Copy to `.env` (never commit it) |
| `.gitignore` | Keeps `.env` and `.venv` out of git |

## Getting the data (not stored in git)

`raw/` and `data/` are in `.gitignore`, so the repository holds only code. The NHS England pages checked
show no reuse terms in their text, so download the files yourself rather than redistributing them.

1. **Download two files into `raw/`** (create the folder, or run step 2 once and it creates it):
   - Corridor care: open the corridor care page [1] and use the "Data – CSV files" link for the month you want. Keep the CSV as downloaded.
   - Referral to Treatment (RTT): open the RTT page [2], go to the current financial year under "Latest data", and download the full CSV data file for the month (a ZIP). Leave it zipped.

   Use the same month for both. The page text does not expose direct file addresses, so follow the links on the pages.
2. **Build the cleaned CSVs:**
   ```bash
   uv sync
   uv run python preprocess.py        # reads ./raw, writes ./data
   ```
   If several matching files are in `raw/` it uses the newest and says so. To point at specific files:
   `uv run python preprocess.py --corridor raw/<corridor>.csv --rtt raw/<rtt>.zip`.
3. **Check the printed reconciliation** before loading: the RTT line should say `bands + unknown clock != 'Total All': 0`,
   and the specialty total should equal the `C_999` total. See "Data notes" below for the known gaps.

The notebook stops with a clear message if `data/` is missing. Re-run step 2 whenever you download a new month.

If `data/` was already committed, remove it from tracking with `git rm -r --cached data` and commit. The files stay in
the git history until the history is rewritten.

## Option A: Jupyter notebook with `uv`

Connection details live in a `.env` file, which is ignored by git:

```bash
cp .env.example .env                       # PowerShell: Copy-Item .env.example .env
# then edit .env: set NEO4J_PASSWORD (and NEO4J_URI / NEO4J_USER / NEO4J_DATABASE if not the defaults)

uv sync
```

Then open `demo.ipynb` in VS Code (or run `uv run jupyter lab`), choose this folder's `.venv` as the kernel,
and run all cells. The first run loads the graph, so make sure your local database is started.

The Mermaid diagram near the top renders in JupyterLab 4.1 or later [3]. In VS Code, install the
"Markdown Preview Mermaid Support" extension (`bierner.markdown-mermaid`), which adds Mermaid to notebook
Markdown cells [4]. Without either, the cell still shows the model in plain pattern notation underneath.

Values already set in your shell override `.env`. The file also holds optional switches: `LOAD_DATA=0` skips
the load when the graph is already populated; `WIPE=1` deletes every node in the target database before
loading, so use it only on a database you are happy to empty; `DEMO_TRUST=Royal Free` changes the trust used
in the drill-down section. To move to Aura, change `NEO4J_URI`, `NEO4J_PASSWORD` and `NEO4J_DATABASE` in `.env`.

## Option B: Cypher scripts

1. Copy everything in `data/` into the DBMS import folder (Neo4j Desktop: DBMS menu, Open folder, Import).
2. Run `cypher/01` to `04` in order. In Browser, run one statement at a time and put `:auto` in front of
   statements that use `IN TRANSACTIONS`. Or use `cypher-shell -f cypher/01_constraints.cypher` and so on.
3. Run blocks from `cypher/05_queries.cypher`. For the drill-down, run `:param trust => 'Cambridge University'` first.

Both options use `MERGE`, so re-running or combining them does not duplicate data.

## Graph model

```mermaid
flowchart LR
    subgraph shared["Shared hierarchy"]
        Region["<b>Region</b><br/>code, name"]
        ICB["<b>ICB</b><br/>code, name"]
        Provider["<b>Provider</b> (also :AcuteTrust if in corridor care file)<br/>code, name, providerType, hasCorridorData"]
    end

    subgraph cc["Corridor care (NHS England)"]
        Day["<b>Day</b><br/>date"]
        Month["<b>Month</b><br/>month"]
    end

    subgraph rtt["Referral to Treatment waiting list"]
        Specialty["<b>Specialty</b><br/>code, name"]
        Commissioner["<b>Commissioner</b><br/>code, name"]
    end

    ICB -->|IN_REGION| Region
    Provider -->|IN_ICB| ICB
    Commissioner -->|IN_ICB| ICB

    Provider -->|"REPORTED_ON<br/>ed, bedAdult, bedPaeds, bedTotal"| Day
    Provider -->|"MONTHLY_AVERAGE<br/>ed, bedAdult, bedPaeds, bedTotal"| Month

    Provider -->|"WAITING_FOR<br/>month, total, within18, over18, over52, over104, unknownClock"| Specialty
    Commissioner -->|"REFERS_TO<br/>month, total, over18, over52"| Provider

    classDef hier fill:#f1f3f5,stroke:#495057,color:#212529
    classDef corridor fill:#e7f0fb,stroke:#0b5cad,color:#0b2a4a
    classDef waiting fill:#fdf0e3,stroke:#b35c00,color:#4a2600
    class Region,ICB,Provider hier
    class Day,Month corridor
    class Specialty,Commissioner waiting
```

The same model in pattern notation (the diagram is also in `graph_model.mmd`):

```
(Region)<-[:IN_REGION]-(ICB)<-[:IN_ICB]-(Provider)            Provider also has label AcuteTrust if it is in the corridor care file
(Provider)-[:REPORTED_ON {ed, bedAdult, bedPaeds, bedTotal}]->(Day)
(Provider)-[:MONTHLY_AVERAGE {ed, bedAdult, bedPaeds, bedTotal}]->(Month)
(Provider)-[:WAITING_FOR {month, total, within18, over18, over52, over104, unknownClock}]->(Specialty)
(Commissioner)-[:IN_ICB]->(ICB)
(Commissioner)-[:REFERS_TO {month, total, over18, over52}]->(Provider)
```

For Bloom, use Region, ICB, Provider, Specialty and Commissioner as categories and explore Region to ICB to Provider to Specialty paths.

## Data notes to know before presenting

- **Missing is not zero.** The corridor care file uses `-` for no submission and `0` for no corridor care. Missing values are stored as absent properties.
- **Experimental data.** NHS England labels corridor care as experimental and minimally validated [1]. Say so on screen.
- **Six acute trusts have no RTT rows** in the October file: Northampton General (RNS), Nottingham University Hospitals (RX1), Sheffield Teaching (RHQ), Airedale (RCF), Torbay and South Devon (RA9), University Hospitals Plymouth (RK9). Nottingham is the highest trust for Emergency Department (ED) corridor care, so it is missing from the corridor-versus-waits query. Cause not yet established.
- **Three trusts sit in different ICBs** in the two files (East Suffolk and North Essex, Royal Marsden, Frimley). The corridor care mapping is used.
- **Totals differ slightly from the published figures.** Summed provider ED monthly averages are 2,734 against a published England figure of 2,718. Most of the gap is North East and Yorkshire (382 summed against 369 published). Cause not yet established, so quote published region and England figures when you need exact totals.
- **RTT `Total` column is blank for incomplete pathways** in this extract. Totals are derived from the 105 weekly bands, which reconcile exactly to `Total All` minus unknown clock starts, and specialty rows reconcile exactly to the `C_999` total rows.
- **Weeks waited:** the band "Gt 18 To 19 Weeks" means more than 18 weeks, so `over18` sums bands from that one upward.
- **Commissioner names** come in capitals from the source. Provider names for corridor care trusts use the corridor care file's names.
- **Reuse terms** were not stated in the page text checked. Confirm before publishing outputs externally.

## What has and has not been tested

Tested here: `preprocess.py` on both real files; the loader's parameter types and query parser against a stub driver; `uv sync`; the notebook's structure (every code cell parses; the Mermaid diagram passes the Mermaid parser).

Not tested: the Cypher scripts, query results and GDS section against a live Neo4j database, because no Neo4j server was available where this was built. Run the load once and compare with the figures below.

## Figures to check after loading

From the cleaned CSVs (October 2026):

- Emergency Department corridor care, monthly average by region (summed from trusts): South East 588, London 583, North West 481, North East and Yorkshire 382, Midlands 368, South West 232, East of England 100.
- Highest trusts: Nottingham University Hospitals 142, London North West University Healthcare 111, Royal Free London 102.
- RTT waiting list (known clock start): 7,110,719 pathways, of which 2,432,836 over 18 weeks (65.8% within 18 weeks) and 116,849 over 52 weeks.
- Rows loaded: 133 corridor care providers, 526 RTT providers, 3,844 daily and 124 monthly corridor care rows, 3,457 provider-specialty waiting rows, 12,930 commissioner-provider rows.

## Sources

1. NHS England. Corridor care: urgent and emergency care daily situation reports. Accessed December 14, 2026. https://www.england.nhs.uk/statistics/statistical-work-areas/corridor-care-urgent-and-emergency-care-daily-situation-reports/
2. NHS England. Referral to treatment (RTT) waiting times statistics. Accessed December 14, 2026. https://www.england.nhs.uk/statistics/statistical-work-areas/rtt-waiting-times/
3. Jupyter Discourse. JupyterLab Markdown. Accessed December 14, 2026. https://discourse.jupyter.org/t/jupyterlab-markdown/28888
4. Bierner M. Markdown Preview Mermaid Support (vscode-markdown-mermaid). GitHub. Accessed December 14, 2026. https://github.com/mjbvz/vscode-markdown-mermaid
