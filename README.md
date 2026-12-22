# account-reconciler

[![PyPI](https://img.shields.io/pypi/v/account-reconciler)](https://pypi.org/project/account-reconciler/)

Clean, deduplicate and match a CRM account export against an external market dataset, then report what is wrong with it.

![Web UI](https://raw.githubusercontent.com/dhia-eddine-mahdaoui/account-reconciler/HEAD/docs/ui.png)

## Features

- **Ingest** CRM and market CSVs (comma or semicolon, BOM tolerant). Bad rows are rejected or flagged with their row number, never silently dropped.
- **Normalise** company names (legal suffixes, accents, `&`/`and`), domains from URLs, emails or bare hosts, and money in EU/US formats (`1.250.000,00`, `£ 800k`, `2.4m`) converted to EUR.
- **Match** each account to the market data: exact domain first, then fuzzy name scoring with a country check. Results are `auto`, `review` or `unmatched`.
- **Deduplicate** CRM rows that are the same company and merge them into the most complete record, summing their pipeline value.
- **Report** data-quality issues by severity, a review queue with ranked candidates, pipeline coverage and market accounts with no CRM record.
- Web UI, JSON API and CLI. Pure Python standard library, no dependencies.

## Installation

Requires Python 3.10+.

```bash
pip install account-reconciler
```

Or with Docker, from a clone:

```bash
git clone https://github.com/dhia-eddine-mahdaoui/account-reconciler.git
cd account-reconciler
docker compose up --build
```

## Usage

**Web UI**

```bash
account-reconciler-web            # http://127.0.0.1:8080
```

Paste the two CSVs (or click **Load sample**) and press **Reconcile**.

**CLI**

```bash
account-reconciler --out out                                         # bundled sample data
account-reconciler --crm my_crm.csv --universe my_market.csv --out out
```

Writes `out/accounts.csv` (reconciled accounts) and `out/report.json` (issues, review queue, accounts missing from the CRM).

**API**

| Method | Path | |
| --- | --- | --- |
| `GET` | `/api/sample` | bundled sample CSVs |
| `POST` | `/api/reconcile` | body `{"crm": "<csv>", "universe": "<csv>"}` |
| `GET` | `/api/health` | health check |

**Input columns**

- CRM: `id`, `name` (required), `website`, `country`, `contact_email`, `pipeline_value`, `currency`
- Market: `id`, `name` (required), `domain`, `country`, `segment`, `employees`

## Tests

```bash
python -m unittest discover -s tests
```

## Project layout

```
acctrec/
  normalise.py   names, domains, amounts, emails
  resolve.py     similarity scoring, matching, duplicate clustering
  pipeline.py    validation, merge, summary, CSV/JSON output
  cli.py         command line
  server.py      web UI + JSON API
  sample/        example CRM export and market dataset
```
