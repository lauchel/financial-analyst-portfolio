# Operations Finance — Variance Bridges & Central Headcount Planning

Two linked finance analytics projects modeling the work of an Amazon Worldwide Operations
finance team: **track actuals vs. plan, decompose the variance into the drivers that caused
it, tie the numbers back to their sources, and hand the business an action plan.**

One project runs at **program level** (a single delivery network, weekly). The other runs at
**consolidated level** (six operating lines, monthly) — the view a central headcount and
operating expense planning team owns.

> **Data disclosure:** Amazon does not publish Hub Delivery financials, and does not publish
> headcount, attrition or compensation by business line. **All data here is synthetic**,
> generated to be realistic based on public information (the >100% YoY network growth cited in
> Amazon's own job postings, typical last-mile per-package economics, published logistics
> attrition norms, and standard FP&A plan structures). Every assumption is documented inline in
> the generation scripts. These are modeling exercises, not real Amazon data.

---

## Project 1 — Hub Delivery: variance bridge + headcount roll forward

Program-level weekly business review for a 40-hub last-mile delivery network, covering **both**
cost lines the program carries.

**Package cost** — 26 weeks of plan vs. actual, decomposed with the standard FP&A bridge:

```
Total Variance = Volume Effect + Rate Effect + Interaction Effect
Volume Effect  = (Actual Volume − Plan Volume) × Plan Rate
Rate Effect    = (Actual Rate − Plan Rate) × Plan Volume
```

**Employee cost** — a monthly headcount roll forward for the support org behind the network,
generated from a seeded requisition pipeline (time-to-fill lag, automatic backfill of attrition)
and bridged on the same math, with headcount substituted for volume:

```
Beginning HC + Starts − Attrition = Ending HC
Cost Variance    = Headcount Effect + Rate Effect + Interaction
Headcount Effect = (Actual HC − Plan HC) × Plan cost/head
```

### Key findings

| | Plan | Actual | Variance |
|---|---|---|---|
| H1 package cost | $2.27M | $1.96M | −13.8% |
| Ending headcount (30 Jun) | 27.1 | 22.0 | −5.1 heads (−18.7%) |
| H1 employee cost | $1,018,346 | $934,485 | −$83,860 (−8.2%) |
| Cost to serve / package | $4.127 | $4.279 | +$0.152 |

The package variance is a volume shortfall (−$345K) partly offset by rates running above plan.
The labor variance is **entirely a hiring lag, not a saving**: the whole −$128K headcount effect
is roles budgeted but never filled, offset by a +$50K rate effect from filling roles a level
above plan. Seven requisitions were still open at 30 June carrying **$61.6K/month of committed
run rate** — roughly $370K over a comparable half-year, against $84K of favorable variance
booked. Packages per head came in flat at 40,192 vs. a 41,438 plan, so being understaffed
bought no productivity; the network was simply smaller than planned.

**Files:** `hub-delivery-variance.html` · `generate_data.py` · `generate_headcount_data.py` ·
`variance_queries.sql` (6 queries) · `headcount_queries.sql` (6 queries)

---

## Project 2 — WW Operations: consolidated headcount & employee expense

The same two bridges run at consolidation scale: **six operating lines** (Fulfillment, Delivery,
Distribution, Freight, Air, Services) × **two employee classes** (hourly, salaried) × six months,
for a 530,000-person organization. The Hub Delivery program above sits inside the Delivery line.

### The four-way bridge

A two-way headcount/rate bridge is *wrong* at a consolidated level. The blended cost per head
moves whenever the mix between lines shifts, even if every line lands exactly on its own planned
rate. So the decomposition runs at line × class grain and carries a separate mix term:

```
Headcount Effect = (Actual HC − Plan HC) × Plan blended rate
Mix Effect       = Σ (ΔHC_i × (Plan rate_i − Plan blended rate))
Rate Effect      = Σ (Plan HC_i × (Actual rate_i − Plan rate_i))
Interaction      = Σ (ΔHC_i × ΔRate_i)
```

These four terms are an identity, not an approximation. `generate_ww_ops_headcount.py` asserts
they reconcile to the total before it will write the dataset.

### Key findings

| H1 2025 consolidated | Plan | Actual | Variance |
|---|---|---|---|
| Ending headcount | 535,709 | 502,739 | −32,970 (−6.15%) |
| Starts | 197,417 | 184,288 | −13,129 |
| Attrition | 191,645 | 211,858 | +20,213 |
| Employee expense | $15.83B | $15.88B | **+$50.0M (+0.32%)** |

**The headline is meaningless on its own.** That +0.32% is the residue of a **−$475.4M** favorable
headcount effect and a **+$458.3M** unfavorable rate effect, plus **+$84.1M** of mix. Gross
absolute bridge effects are $1,034.8M against a $50.0M net — an offset ratio of **20.7×**.

**The rate effect is mostly self-inflicted.** Splitting it on a no-overtime counterfactual shows
only 35% ($161.6M) is market wage drift. The other **$296.8M is overtime and premium pay** to
cover the shifts the 32,970 missing heads were supposed to cover. The headcount "saving" gave
**62% of itself straight back**.

**Composition is hidden twice over.** Air is the only line above headcount plan (+7.8%) and
carries $34.7M of the $50.0M overage on 3.8% of the heads. Salaried staff are 10.1% of headcount
and **71% of the expense variance**, while attrition (93.0% hourly vs. 12.0% salaried annualized)
is almost entirely an hourly problem. A single blended attrition rate of 85.1% describes neither
population.

**Headcount ties to three systems.** HRIS active (502,739) → payroll paid (504,298) → ledger FTE
(488,461), with the reconciling items named — unpaid leave, terminations after payroll cutoff,
contingent workers, part-time FTE conversion, capitalized labor. The three differ by 14,278
heads, and the tie-out runs monthly against a stated 10 bps tolerance (residual 307, within).

**Files:** `ww-ops-headcount-consolidation.html` · `generate_ww_ops_headcount.py` ·
`ww_ops_headcount_queries.sql` (9 queries)

---

## Project 3 — Monthly close and forecast cadence (real data)

The first two projects model the analysis. This one models the **rhythm**: a
recurring FP&A cycle built as software, on real public data rather than a
synthetic dataset.

```
make pull      # SEC XBRL company facts + BLS labour series
make build     # parse filings into a quarterly dataset, with provenance
make controls  # six tie-outs; exits non-zero, so it gates what follows
make forecast  # roll the forecast, stamp a vintage, backtest for a track record
make close     # write the close pack
```

The plan of record is **the guidance range the company publishes each quarter** —
dated, citable, and issued before the quarter by the people who own the result.
That makes a real plan-versus-actual cycle possible from the outside, and lets
the pack ask not just whether the actual landed inside the range but *where in
it*, because a company that consistently lands in the top third is guiding
conservatively.

Notable pieces: SEC XBRL parsing that survives tag migration, interleaved
year-to-date facts, derived Q4s and restatements; a control that grades its own
assurance and reports the years where it cannot prove anything; forecast
accuracy reported as **bias** as well as MAPE, since a team can post excellent
MAPE while being systematically light every quarter; and an out-of-sample
backtest that may only ever see data available as of its vintage.

Repository: [wwops-finance-cadence](https://github.com/lauchel/wwops-finance-cadence)
· Write-up: `ops-finance-close-cadence.html`

---

## How to run

```bash
pip install pandas numpy

python generate_data.py                # 40-hub weekly package plan/actual
python generate_headcount_data.py      # support org roll forward + cost-to-serve join
python generate_ww_ops_headcount.py    # consolidated 6-line headcount & employee expense
```

Each script writes CSVs to `data/` and prints the full analysis summary — every figure quoted
above and on the dashboards comes from that output. The SQL runs against any SQLite or Postgres
instance loaded from those CSVs:

```bash
sqlite3 ops.db
.mode csv
.import data/hub_delivery_weekly.csv hub_delivery_weekly
.import data/hub_roster.csv hub_roster
.import data/headcount_rollforward.csv headcount_rollforward
.import data/open_requisitions.csv open_requisitions
.import data/ww_ops_headcount.csv ww_ops_headcount
.import data/ww_ops_source_reconciliation.csv ww_ops_source_reconciliation
.read ww_ops_headcount_queries.sql
```

## Why these projects

Built to reflect the core responsibilities of Amazon's Worldwide Operations Finance roles:
consolidated monthly, quarterly and annual planning cycles; headcount and employee expense
forecasting across business lines; variance decomposition into drivers a business owner can act
on; cross-checking data against multiple source systems for accuracy; and workforce productivity
analysis — all built on SQL and reproducible, documented Python rather than a spreadsheet whose
logic lives in one person's head.
