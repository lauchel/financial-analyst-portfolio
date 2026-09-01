# Worldwide Operations Finance — monthly close and forecast cadence

A working FP&A operating rhythm, built as software: pull the actuals, run the
controls, refresh the rolling forecast, measure how good the last forecast was,
and write the close pack. One command per step, four steps per cycle.

Built on **real public data** — Amazon's SEC filings, the guidance ranges
Amazon publishes with each quarterly release, and BLS labour market series.
Not a spreadsheet of invented numbers.

> **What this is.** An exercise built to mirror how a central headcount and
> operating expense FP&A team works, using public filings. I have not worked at
> Amazon; nothing here is internal Amazon data or an Amazon work product. The
> company is the subject because its filings and guidance are public,
> unusually detailed, and operations-heavy.

---

## Why guidance is the interesting part

Most public-company analysis compares actuals to what analysts expected. That
is not what an FP&A team does. An FP&A team compares actuals to **the plan**,
and the plan is management's own number.

Amazon publishes a guidance range for net sales and operating income with
every quarterly release. That range is a real, dated, citable plan of record —
issued before the quarter, by the people who own it. Which makes it possible to
run a genuine plan-versus-actual cycle on a company from the outside:

- Did the actual land inside the range management guided to?
- **Where** in the range — because a company that consistently lands in the
  top third is guiding conservatively, and that is a planning assumption worth
  naming rather than absorbing.
- How does our own independent forecast score against the same actual?

## What runs each cycle

```bash
export SEC_USER_AGENT="Your Name your.email@example.com"   # the SEC requires this

make pull        # WD+1  SEC XBRL company facts + BLS series
make build       # WD+1  parse filings into the analysis dataset
make controls    # WD+2  tie-outs must clear before anything downstream is trusted
make forecast    # WD+3  refresh the rolling forecast, stamp a vintage
make close       # WD+4  write output/close-pack-<period>.md
```

No network, no setup, no API key — the whole cadence on a bundled fixture:

```bash
make install && make demo
```

Full procedure, including who does what and what to do when a control fails:
**[docs/SOP-monthly-close.md](docs/SOP-monthly-close.md)**.

---

## The parts that took the work

### Getting a clean quarterly series out of SEC XBRL

The XBRL API is a faithful record of what was filed, which is not the same as a
usable time series. Four things break a naive parser, and each produces a
plausible-looking wrong number rather than an error:

- **Tag drift.** Filers migrate a line item to a new tag. Reading one tag gives
  you a series that silently truncates at the migration — it looks like a
  healthy shorter history, and quietly corrupts every growth rate computed
  across the join. Concepts here resolve to *every* tag they were filed under
  and stitch them, higher-priority tag winning on overlap.
- **Mixed durations.** A 10-Q files the three-month period *and* the
  year-to-date period into the same array. Filtering to ~90-day durations is
  what separates a quarter from a cumulative figure.
- **No standalone Q4.** Q4 is rarely filed on its own; it has to be derived as
  full year minus nine months. When a quarter is missing, the code refuses to
  derive and records the gap — a derived figure standing on an incomplete base
  is worse than a missing one.
- **Restatements.** The same period appears repeatedly as it is restated. Latest
  filing wins, and the fact that it moved is preserved, because "this number
  changed since we last reported it" is something a close pack should say.

Every row carries the accession number it came from, so any figure in the
finished pack traces back to a specific filing.

### A control that admits what it cannot prove

Control C1 checks that the four quarters add back to the filed full year. The
obvious implementation of that check is worthless, and finding out why changed
the design.

Where Q4 is **derived** as full year minus nine months, the four quarters equal
the full year *by construction*. The check cannot fail — including when the
underlying annual figure is wrong. Reporting it as a passed control is false
comfort.

So C1 grades each year by the assurance actually available:

| Grade | Meaning |
| --- | --- |
| `independent` | Q4 was filed in its own right — a real arithmetic check that can fail |
| `cross-checked` | Q4 was derived, but an independent value from the earnings release agrees |
| `construction` | Q4 was derived and nothing independent was supplied — reported, not asserted |

Construction years are a **coverage gap**, surfaced as such. Closing it means
reading the Q4 figure off the earnings release into
`config/independent_actuals.csv` — which is what cross-checking against a second
source actually looks like when you make it a control instead of a habit.

There is a test for each grade, including one that proves the identity cannot
catch a tampered annual figure and that the cross-check can.

### Forecast accuracy, not just a forecast

A forecast with no track record is an opinion. The pack scores every past
vintage against what actually happened, by lead time:

- **Bias** (mean *signed* error) — the measure that matters most and gets
  reported least. A team can have excellent MAPE and still be systematically
  10% light every quarter, which quietly under-resources the whole
  organisation. Absolute error cannot see that; bias can.
- **MAPE** — precision, ignoring direction.
- **Guidance hit rate** — did the actual land inside management's published
  range, and where in it.

Waiting a year to acquire a track record is not an option when the question is
asked today, so the method is replayed across history, one vintage per quarter,
using strictly the data available at the time. The rule that makes that a
backtest rather than a fit — a vintage at quarter T sees only history through T
— is enforced in code and asserted in a test.

### Management judgement, on the record

Real forecasts carry judgement: a known peak hiring plan, a wage action, a site
launch. That goes in `config/overrides.csv` as an attributed delta with a
reason and an owner, never as an edited cell. The pack prints mechanical,
override and final side by side. An override without a name against it is an
untraceable edit.

---

## Controls

| ID | Check | Why |
| --- | --- | --- |
| C1 | Quarters tie to the filed full year, graded by assurance | Catches derivation and stitching errors — and reports where it cannot |
| C2 | Quarterly series is continuous | A hole in the history silently corrupts any growth rate spanning it |
| C3 | Every plan figure cites its source document | An unsourced plan number cannot be defended, so it does not get used |
| C4 | Bridge terms reconcile to the total | The decomposition is an identity; if it does not tie, it is wrong |
| C5 | No unexplained restatements since the last close | Figures should not move without someone noticing |
| C6 | Expense components sit within the revenue they belong to | A component larger than its parent is a mapping error |

`make controls` exits non-zero on failure so it can gate a scheduled run.

## Layout

```
config/     sources.yml, guidance register, independent actuals, overrides
src/wwops/
  sources/  sec.py (XBRL), guidance.py (plan register), bls.py (labour market)
  forecast.py    rolling forecast + historical backtest
  accuracy.py    bias, MAPE, guidance hit rate by lead time
  bridge.py      price/volume and four-way mix decompositions
  controls.py    C1-C6
  commentary.py  generated variance narrative
  cli.py         one command per step of the cycle
tests/      34 tests, including the four XBRL traps and each control grade
docs/       SOP, data dictionary
output/     generated close packs
```

## Data sources

| Source | Provides | Auth |
| --- | --- | --- |
| [SEC XBRL company facts](https://data.sec.gov/api/xbrl/companyfacts/CIK0001018724.json) | Net sales, operating income, cost of sales, fulfillment expense | User-Agent with contact email |
| [Amazon quarterly releases](https://ir.aboutamazon.com/quarterly-results) | Guidance ranges — the plan of record | None |
| [BLS CES and JOLTS](https://api.bls.gov/publicAPI/v2/timeseries/data/) | Warehousing employment, hourly earnings, quits and hires rates | Optional free key |

BLS matters for headcount planning specifically: attrition and fill-rate
assumptions are usually inherited rather than tested, and the quits rate for
warehousing and couriers is the measured version of the number a plan assumes.
When a plan assumes attrition improves and the industry says otherwise, that is
a finding — available before the plan is locked rather than after it misses.

## Tests

```bash
make test
```

34 tests. The ones worth reading are the four XBRL traps in
`tests/test_sec_parsing.py`, and in `tests/test_analysis.py`:
`test_c1_refuses_to_claim_assurance_it_does_not_have`,
`test_backtest_never_sees_the_future`, and
`test_mix_effect_appears_only_when_the_mix_moves`.

The fixture in `tests/fixtures/` has invented values and real *structure* — it
exists so the parsing logic can be exercised offline, and `make demo` labels
everything it produces as synthetic.
