#!/usr/bin/env python3
"""Clean the NHS England corridor care and RTT files into small CSVs for Neo4j LOAD CSV.

Usage (from this folder):
    uv run python preprocess.py                       # reads ./raw, writes ./data
    uv run python preprocess.py --corridor FILE.csv --rtt FILE.zip --out some/dir

First put the two NHS England downloads in ./raw (see README, "Getting the data"): the corridor care CSV
and the RTT "full CSV data file" ZIP (or the CSV inside it). ./raw and ./data are git-ignored.
Needs Python 3.9+ and pandas.
"""
import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent

import pandas as pd


def clean_int(series):
    """'2,718' -> 2718; '-' or blank -> <NA> (no submission)."""
    s = series.astype(str).str.replace(",", "", regex=False).str.strip()
    s = s.where(s.str.fullmatch(r"-?\d+(\.\d+)?"), other=pd.NA)
    return pd.to_numeric(s, errors="coerce").astype("Int64")


def process_corridor(path, out):
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]

    # Row levels: England (Org Code == Total), region (no ICB, no Region), ICB, provider.
    is_total = df["Org Code"] == "Total"
    is_region = (~is_total) & (df["Region"] == "")
    is_icb = (~is_total) & (df["Region"] != "") & (df["ICB Name"] == "")
    is_provider = (~is_total) & (df["ICB Name"] != "")

    regions = df[is_region][["Org Code", "Org Name"]].drop_duplicates()
    regions.columns = ["region_code", "region_name"]
    region_by_name = dict(zip(regions["region_name"], regions["region_code"]))

    icbs = df[is_icb][["Region", "Org Code", "Org Name"]].drop_duplicates()
    icbs.columns = ["region_name", "icb_code", "icb_name"]
    icbs["region_code"] = icbs["region_name"].map(region_by_name)

    prov = df[is_provider].copy()
    prov["value"] = clean_int(prov["Value"])
    icb_code_by_name = dict(zip(icbs["icb_name"], icbs["icb_code"]))

    providers = prov[["Org Code", "Org Name", "Provider Type", "ICB Name"]].drop_duplicates()
    providers.columns = ["provider_code", "provider_name", "provider_type", "icb_name"]
    providers["provider_type"] = providers["provider_type"].replace("", pd.NA)
    providers["icb_code"] = providers["icb_name"].map(icb_code_by_name)
    providers = providers.drop(columns="icb_name")

    wide = prov.pivot_table(
        index=["Org Code", "Metric", "Period"], columns="Subject", values="value", aggfunc="first"
    ).reset_index()
    wide = wide.rename(columns={
        "Org Code": "provider_code",
        "CorridorCare_ED": "ed",
        "CorridorCare_bed_adult": "bed_adult",
        "CorridorCare_bed_paeds": "bed_paeds",
        "CorridorCare_bed_total": "bed_total",
    })
    wide["date"] = pd.to_datetime(wide["Period"], format="%d-%b-%y").dt.strftime("%Y-%m-%d")
    cols = ["provider_code", "date", "ed", "bed_adult", "bed_paeds", "bed_total"]
    daily = wide[wide["Metric"] == "Daily"][cols].sort_values(["provider_code", "date"])
    monthly = wide[wide["Metric"] == "Monthly Average"][cols].copy()
    monthly["month"] = monthly["date"].str[:7]
    monthly = monthly.drop(columns="date")[["provider_code", "month", "ed", "bed_adult", "bed_paeds", "bed_total"]]

    # Reconcile provider-level monthly averages against the published England and region rows.
    # Averages are rounded in the source, so small differences are expected.
    ed_avg = df[(df["Subject"] == "CorridorCare_ED") & (df["Metric"] == "Monthly Average")].copy()
    ed_avg["v"] = clean_int(ed_avg["Value"])
    published = int(ed_avg[is_total.loc[ed_avg.index]]["v"].sum())
    summed = int(ed_avg[is_provider.loc[ed_avg.index]]["v"].sum())
    print(f"[corridor] ED monthly average: England published={published:,}; sum of providers={summed:,}")

    regions.to_csv(out / "regions.csv", index=False)
    icbs[["icb_code", "icb_name", "region_code"]].to_csv(out / "icbs.csv", index=False)
    providers.to_csv(out / "cc_providers.csv", index=False)
    daily.to_csv(out / "cc_daily.csv", index=False)
    monthly.to_csv(out / "cc_monthly.csv", index=False)

    print(f"[corridor] regions={len(regions)} icbs={len(icbs)} providers={len(providers)} "
          f"daily rows={len(daily)} monthly rows={len(monthly)}")
    print(f"[corridor] provider ICB codes unmapped: {providers['icb_code'].isna().sum()}")
    return providers


def process_rtt(path, out):
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]

    week_cols = [c for c in df.columns if re.match(r"^Gt \d+ (To \d+ Weeks|Weeks) SUM 1$", c)]
    start = lambda c: int(re.match(r"^Gt (\d+)", c).group(1))
    # 'Gt 18 To 19 Weeks' means waiting MORE than 18 weeks, so bands from start >= 18 are over 18 weeks.
    over18_cols = [c for c in week_cols if start(c) >= 18]
    over52_cols = [c for c in week_cols if start(c) >= 52]
    over104_cols = [c for c in week_cols if start(c) >= 104]

    num_cols = week_cols + ["Patients with unknown clock start date", "Total All"]
    num = df[num_cols].apply(
        lambda s: pd.to_numeric(s.str.replace(",", "", regex=False).replace("", "0"), errors="coerce").fillna(0)
    )
    df["month"] = df["Period"].str.extract(r"RTT-(\w+)-(\d{4})").apply(
        lambda r: pd.to_datetime(f"{r[0]} {r[1]}", format="%B %Y").strftime("%Y-%m"), axis=1
    )
    # The 'Total' column is blank for incomplete pathways in this extract, so derive the total
    # (patients with a known clock start) from the weekly bands, and validate against 'Total All'.
    df["total"] = num[week_cols].sum(axis=1)
    df["over18"] = num[over18_cols].sum(axis=1)
    df["over52"] = num[over52_cols].sum(axis=1)
    df["over104"] = num[over104_cols].sum(axis=1)
    df["unknown_clock"] = num["Patients with unknown clock start date"]
    df["total_all"] = num["Total All"]

    inc = df[(df["RTT Part Type"] == "Part_2") & (df["Treatment Function Code"] != "C_999")].copy()
    mism = (inc["total"] + inc["unknown_clock"] - inc["total_all"]).abs().gt(0).sum()
    print(f"[rtt] incomplete-pathway rows={len(inc)}; rows where bands + unknown clock != 'Total All': {mism}")

    # Reconcile: specialty rows should add up to the C_999 Total rows
    tot_rows = df[(df["RTT Part Type"] == "Part_2") & (df["Treatment Function Code"] == "C_999")]
    print(f"[rtt] incomplete pathways, specialty rows total_all={int(inc['total_all'].sum()):,} "
          f"vs C_999 total rows={int(tot_rows['total_all'].sum()):,}")
    print(f"[rtt] England waiting list (known clock start)={int(inc['total'].sum()):,}; "
          f"over 18 weeks={int(inc['over18'].sum()):,}; over 52 weeks={int(inc['over52'].sum()):,}")

    # Trust-level and specialty-level waiting lists
    wait = (inc.groupby(["month", "Provider Org Code", "Treatment Function Code", "Treatment Function Name"], as_index=False)
            [["total", "over18", "over52", "over104", "unknown_clock"]].sum())
    wait["within18"] = wait["total"] - wait["over18"]
    wait = wait.rename(columns={"Provider Org Code": "provider_code",
                                "Treatment Function Code": "specialty_code",
                                "Treatment Function Name": "specialty_name"})
    wait = wait[wait["total"] > 0]
    wait.to_csv(out / "rtt_waiting.csv", index=False)

    # Commissioner -> provider referral flows (summed over specialties)
    flows = (inc.groupby(["month", "Commissioner Org Code", "Commissioner Org Name", "Commissioner Parent Org Code",
                          "Provider Org Code"], as_index=False)[["total", "over18", "over52"]].sum())
    flows = flows.rename(columns={"Commissioner Org Code": "commissioner_code",
                                  "Commissioner Org Name": "commissioner_name",
                                  "Commissioner Parent Org Code": "commissioner_icb_code",
                                  "Provider Org Code": "provider_code"})
    flows = flows[flows["total"] > 0]
    flows.to_csv(out / "rtt_flows.csv", index=False)

    # All RTT providers with their parent ICB (so non-corridor providers exist as nodes too)
    rp = df[["Provider Org Code", "Provider Org Name", "Provider Parent Org Code"]].drop_duplicates()
    rp.columns = ["provider_code", "provider_name", "icb_code"]
    rp.to_csv(out / "rtt_providers.csv", index=False)

    print(f"[rtt] specialties={wait['specialty_code'].nunique()} waiting rows={len(wait)} flow rows={len(flows)} "
          f"providers={len(rp)}")
    return rp


def _pick(candidates, what, raw):
    if not candidates:
        sys.exit(f"No {what} found in {raw}. See README, 'Getting the data', or pass the file path explicitly.")
    best = max(candidates, key=lambda p: p.stat().st_mtime)
    if len(candidates) > 1:
        print(f"[inputs] {len(candidates)} files look like the {what}; using the newest: {best.name}")
    return best


def find_inputs(raw, corridor, rtt):
    """Return (corridor_path, rtt_path), searching `raw` for whichever was not given."""
    raw = Path(raw)
    if corridor is None or rtt is None:
        if not raw.is_dir():
            raw.mkdir(parents=True, exist_ok=True)
            sys.exit(f"Created {raw}. Put the two NHS England downloads in it, then run this again. "
                     "See README, 'Getting the data'.")
        files = [p for p in raw.iterdir() if p.is_file()]
        if corridor is None:
            corridor = _pick([p for p in files if p.suffix.lower() == ".csv" and "corridor" in p.name.lower()],
                             "corridor care CSV", raw)
        if rtt is None:
            rtt = _pick([p for p in files
                         if p.suffix.lower() in (".zip", ".csv") and "corridor" not in p.name.lower()
                         and re.search(r"rtt|full[-_ ]csv", p.name.lower())],
                        "RTT full CSV (ZIP or CSV)", raw)
    return Path(corridor), Path(rtt)


def main():
    ap = argparse.ArgumentParser(description="Clean NHS England corridor care and RTT downloads for Neo4j.")
    ap.add_argument("--raw", default=str(HERE / "raw"), help="folder holding the downloads (default: ./raw)")
    ap.add_argument("--out", default=str(HERE / "data"), help="folder for the cleaned CSVs (default: ./data)")
    ap.add_argument("--corridor", help="corridor care CSV (default: found in --raw)")
    ap.add_argument("--rtt", help="RTT full CSV ZIP or CSV (default: found in --raw)")
    args = ap.parse_args()
    corridor, rtt = find_inputs(args.raw, args.corridor, args.rtt)
    print(f"[inputs] corridor care: {corridor}\n[inputs] RTT: {rtt}")
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    cc_prov = process_corridor(corridor, outdir)
    rtt_prov = process_rtt(rtt, outdir)

    # Consistency check: where a provider is in both files, do the ICB codes agree?
    m = cc_prov.merge(rtt_prov, on="provider_code", suffixes=("_cc", "_rtt"))
    bad = m[m["icb_code_cc"] != m["icb_code_rtt"]]
    print(f"[join] corridor providers found in RTT: {len(m)} of {len(cc_prov)}; ICB code disagreements: {len(bad)}")
    missing = sorted(set(cc_prov["provider_code"]) - set(rtt_prov["provider_code"]))
    print(f"[join] corridor providers with no RTT rows: {missing}")


if __name__ == "__main__":
    main()
