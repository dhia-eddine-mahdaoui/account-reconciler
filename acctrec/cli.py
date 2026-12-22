"""Command line: account-reconciler --crm crm.csv --universe universe.csv --out out/"""
import argparse
import sys
from pathlib import Path

from . import pipeline

SAMPLE = Path(__file__).resolve().parent / "sample"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="account-reconciler", description="Reconcile a CRM account export against a market universe.")
    ap.add_argument("--crm", default=str(SAMPLE / "crm_export.csv"))
    ap.add_argument("--universe", default=str(SAMPLE / "market_universe.csv"))
    ap.add_argument("--out", default="out", help="output directory")
    a = ap.parse_args(argv)
    try:
        result = pipeline.run(Path(a.crm).read_text(encoding="utf-8"), Path(a.universe).read_text(encoding="utf-8"))
    except (OSError, pipeline.IngestError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "accounts.csv").write_text(pipeline.to_csv(result["accounts"]), encoding="utf-8")
    (out / "report.json").write_text(pipeline.to_json(result), encoding="utf-8")
    s = result["summary"]
    print(f"{s['crm_rows']} CRM rows -> {s['unique_accounts']} accounts ({s['duplicates_merged']} duplicates merged, {s['rejected_rows']} rejected)")
    print(f"matched {s['matched']}, review {s['needs_review']}, unmatched {s['unmatched']}; {s['pipeline_matched_pct']}% of pipeline value matched")
    print(f"{len(result['issues'])} data-quality issues; wrote {out}/accounts.csv and report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
