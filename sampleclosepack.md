# Sample close pack (offline demo output)

*Committed as documentation so the output is visible without running anything.
Reproduce with `make demo`. The values come from the synthetic fixture — see
the banner below.*

---

# Monthly close pack — 2024Q4

> **SYNTHETIC DEMO OUTPUT.** Generated from `tests/fixtures/companyfacts_fixture.json`, whose values are invented. Only the document *shape* mirrors a real SEC filing. Nothing in this pack is Amazon data. Run `make pull && make close` for the real thing.

Generated 2026-09-01 · entity: FIXTURE CO (synthetic - not Amazon)

## Controls

| Control | Check | Status | Detail |
| --- | --- | --- | --- |
| C1 | Quarters tie to filed full year | **PASS** | 3 year(s): 1 genuinely tested, 2 tied by construction only (derived Q4, no independent source). Supply independent Q4 values to close the coverage gap. |
| C2 | Quarterly series is continuous | **PASS** | 2022Q1 to 2024Q4, 12 quarters. |
| C3 | Plan figures cite a source | **PASS** | 4 plan rows, 0 without a source URL. |
| C5 | No unexplained restatements | **PASS** | No prior close on file - baseline established. |
| C6 | Expense components within revenue | **PASS** | 3 component(s) checked across 12 quarters, 0 exception(s). |
| C4 | Bridge terms reconcile to total | **PASS** | Residual 0.00 against tolerance 1.00. |

All 6 controls passed.

## Results

- 2024Q4 net sales: **$175.8B**
- Sequential movement vs 2024Q3: +17.3%

## Forecast accuracy

| Metric | Lead | n | Bias % | MAPE % | Worst % |
| --- | --- | --- | --- | --- | --- |
| net_sales | 1Q | 4 | +0.36 | 0.45 | 0.84 |
| net_sales | 2Q | 3 | +0.47 | 0.50 | 0.99 |
| net_sales | 3Q | 2 | +0.45 | 0.45 | 0.63 |
| net_sales | 4Q | 1 | +0.42 | 0.42 | 0.42 |

Net sales, 1 quarter(s) out: bias +0.4% (over-forecasting on average across 4 quarters), MAPE 0.5%, worst miss 0.8%.
Net sales, 2 quarter(s) out: bias +0.5% (over-forecasting on average across 3 quarters), MAPE 0.5%, worst miss 1.0%.
Net sales, 3 quarter(s) out: bias +0.4% (over-forecasting on average across 2 quarters), MAPE 0.4%, worst miss 0.6%.
Net sales, 4 quarter(s) out: bias +0.4% (over-forecasting on average across 1 quarters), MAPE 0.4%, worst miss 0.4%.

## Current forecast

| Period | Lead | Base | Growth | Mechanical | Override | Forecast |
| --- | --- | --- | --- | --- | --- | --- |
| 2025Q1 | 1Q | 2024Q1 | 1.083 | $148.2B | $0 | **$148.2B** |
| 2025Q2 | 2Q | 2024Q2 | 1.083 | $154.6B | $0 | **$154.6B** |
| 2025Q3 | 3Q | 2024Q3 | 1.083 | $162.3B | $0 | **$162.3B** |
| 2025Q4 | 4Q | 2024Q4 | 1.083 | $190.4B | $0 | **$190.4B** |

