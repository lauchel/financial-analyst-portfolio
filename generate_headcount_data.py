"""
Generates a synthetic HEADCOUNT ROLL-FORWARD dataset for the Hub Delivery
support organization — the labor side of the same weekly business review that
the package-cost variance bridge already covers.

IMPORTANT: This is NOT real Amazon data. Amazon does not publish Hub Delivery
headcount or compensation figures. The dataset is constructed to be *realistic*
based on:
  - The >100% YoY network growth cited in Amazon's own job postings (the org
    supporting the network has to scale with it)
  - Published US last-mile / logistics-support attrition norms (frontline
    support churn runs far hotter than corporate roles)
  - Standard central-headcount-planning mechanics: an approved plan, a
    requisition pipeline with a time-to-fill lag, automatic backfill of
    attrition, and a fully-loaded cost per head

Model structure
---------------
Monthly roll forward, per function, for the same 6-month window (Jan-Jun 2025)
covered by the weekly package data (weeks 1-26):

    Beginning HC + Starts - Attrition = Ending HC

Plan is hand-specified (that is what a headcount planner produces at the start
of the year and is therefore an input, not a random draw). Actuals are
generated from a seeded stochastic requisition pipeline:

    - Attrition ~ Binomial(beginning HC, monthly hazard)
    - Every attrition event opens a backfill req the following month
    - Every open req has a monthly fill probability implied by its
      time-to-fill; unfilled reqs roll forward and stay on the books

Employee cost = average HC for the month x fully-loaded cost per head, and is
bridged with the same decomposition used for package cost:

    Cost variance = Headcount effect + Rate effect + Interaction
    Headcount effect = (Actual HC   - Plan HC)   x Plan cost/head
    Rate effect      = (Actual rate - Plan rate) x Plan HC

Random seed is fixed for reproducibility.
"""

import os
import numpy as np
import pandas as pd

np.random.seed(11)

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
MONTHS = ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]

# --- Function-level assumptions -------------------------------------------
# beginning_hc  : heads on 1 Jan 2025
# plan_starts   : approved hiring plan, by month (the central plan)
# plan_attr_mo  : planned monthly attrition hazard
# attr_mult     : actual attrition ran this multiple of plan (frontline hotter)
# fill_prob     : monthly probability an open req is filled (1 / time-to-fill)
# cost_per_head : planned fully-loaded monthly cost per head (comp + benefits +
#                 payroll tax + equipment/allocation), USD
FUNCTIONS = {
    "Partner Onboarding": dict(
        beginning_hc=4, plan_starts=[1, 1, 1, 1, 1, 0], plan_attr_mo=0.018,
        attr_mult=1.6, fill_prob=0.34, cost_per_head=7400),
    "Driver & Partner Support": dict(
        beginning_hc=3, plan_starts=[1, 0, 1, 1, 1, 1], plan_attr_mo=0.03,
        attr_mult=2.2, fill_prob=0.38, cost_per_head=6100),
    "Field Operations Mgmt": dict(
        beginning_hc=2, plan_starts=[0, 1, 0, 1, 0, 1], plan_attr_mo=0.01,
        attr_mult=1.2, fill_prob=0.22, cost_per_head=11800),
    "Finance & Analytics": dict(
        beginning_hc=2, plan_starts=[0, 1, 0, 0, 1, 0], plan_attr_mo=0.01,
        attr_mult=1.2, fill_prob=0.2, cost_per_head=10900),
    "Program & Tech": dict(
        beginning_hc=1, plan_starts=[0, 0, 1, 0, 0, 1], plan_attr_mo=0.008,
        attr_mult=1.0, fill_prob=0.18, cost_per_head=13200),
}

# Fully-loaded cost per head drifts above plan over the period: roles are being
# filled a level higher than budgeted and market comp moved after the plan was
# locked. ~+1.4% in Jan building to ~+4.9% by June.
RATE_DRIFT = [0.014, 0.021, 0.028, 0.035, 0.042, 0.049]
RATE_NOISE_STD = 0.008

rows = []
reqs = []
req_seq = 0

for fn, cfg in FUNCTIONS.items():
    plan_hc = cfg["beginning_hc"]          # plan beginning headcount
    act_hc = cfg["beginning_hc"]           # actual beginning headcount
    open_reqs = 0                          # actual open reqs carried forward
    backfill_queue = 0                     # attrition awaiting a backfill req

    for m, month in enumerate(MONTHS):
        # ---------------- PLAN ----------------
        plan_begin = plan_hc
        plan_starts = cfg["plan_starts"][m]
        # Plan attrition is carried in FTE (planners budget an attrition rate,
        # not whole bodies) and rounded to 1dp for the roll forward.
        plan_attrition = round(plan_begin * cfg["plan_attr_mo"], 2)
        plan_end = plan_begin + plan_starts - plan_attrition
        plan_hc = plan_end
        plan_avg = (plan_begin + plan_end) / 2

        # ---------------- ACTUAL --------------
        act_begin = act_hc

        # Attrition: seeded binomial draw on the opening population
        hazard = min(cfg["plan_attr_mo"] * cfg["attr_mult"], 0.95)
        act_attrition = int(np.random.binomial(act_begin, hazard))

        # Requisitions on the books this month = growth reqs approved in the
        # plan for this month + backfills raised for last month's attrition +
        # anything unfilled that rolled forward.
        reqs_opened = plan_starts + backfill_queue
        backfill_queue = act_attrition          # backfilled next month
        open_pool = open_reqs + reqs_opened

        # Fills: each open req clears with probability fill_prob this month
        act_starts = int(np.random.binomial(open_pool, cfg["fill_prob"]))
        open_reqs = open_pool - act_starts

        act_end = act_begin + act_starts - act_attrition
        act_hc = act_end
        act_avg = (act_begin + act_end) / 2

        # ---------------- COST ----------------
        plan_rate = cfg["cost_per_head"]
        act_rate = plan_rate * (
            1 + RATE_DRIFT[m] + np.random.normal(0, RATE_NOISE_STD))
        plan_cost = plan_avg * plan_rate
        act_cost = act_avg * act_rate

        rows.append({
            "month": month,
            "month_num": m + 1,
            "function": fn,
            "plan_beginning_hc": round(plan_begin, 2),
            "plan_starts": plan_starts,
            "plan_attrition": plan_attrition,
            "plan_ending_hc": round(plan_end, 2),
            "plan_avg_hc": round(plan_avg, 2),
            "actual_beginning_hc": act_begin,
            "actual_starts": act_starts,
            "actual_attrition": act_attrition,
            "actual_ending_hc": act_end,
            "actual_avg_hc": round(act_avg, 2),
            "reqs_opened": reqs_opened,
            "reqs_filled": act_starts,
            "open_reqs_ending": open_reqs,
            "plan_cost_per_head": round(plan_rate, 2),
            "actual_cost_per_head": round(act_rate, 2),
            "plan_employee_cost": round(plan_cost, 2),
            "actual_employee_cost": round(act_cost, 2),
        })

    # Requisition-level detail for the reqs still open at period end: these are
    # the run-rate the org is committed to but has not yet started paying.
    for i in range(open_reqs):
        req_seq += 1
        rows_fn = [r for r in rows if r["function"] == fn]
        # age the still-open reqs across the back half of the period
        opened_m = MONTHS[max(0, len(MONTHS) - 1 - (i % 4))]
        reqs.append({
            "req_id": f"REQ-{2000 + req_seq}",
            "function": fn,
            "opened_month": opened_m,
            "status": "Open",
            "months_open": len(MONTHS) - MONTHS.index(opened_m),
            "planned_monthly_cost": cfg["cost_per_head"],
            "annualized_cost": cfg["cost_per_head"] * 12,
        })

hc = pd.DataFrame(rows)
rq = pd.DataFrame(reqs)

os.makedirs(OUT_DIR, exist_ok=True)
hc.to_csv(os.path.join(OUT_DIR, "headcount_rollforward.csv"), index=False)
rq.to_csv(os.path.join(OUT_DIR, "open_requisitions.csv"), index=False)


# --- Summary: the numbers that go into the WBR --------------------------
def money(x):
    return f"${x:,.0f}"


def unit(x):
    """Per-package figures need cents, not whole dollars."""
    return f"${x:,.3f}"


net = hc.groupby("month_num", as_index=False).sum(numeric_only=True)
begin_plan = hc[hc.month_num == 1]["plan_beginning_hc"].sum()
begin_act = hc[hc.month_num == 1]["actual_beginning_hc"].sum()
end_plan = hc[hc.month_num == 6]["plan_ending_hc"].sum()
end_act = hc[hc.month_num == 6]["actual_ending_hc"].sum()
starts_plan = hc["plan_starts"].sum()
starts_act = hc["actual_starts"].sum()
attr_plan = hc["plan_attrition"].sum()
attr_act = hc["actual_attrition"].sum()
open_end = hc[hc.month_num == 6]["open_reqs_ending"].sum()

plan_cost = hc["plan_employee_cost"].sum()
act_cost = hc["actual_employee_cost"].sum()
plan_avg_hc = hc.groupby("month_num")["plan_avg_hc"].sum().mean()
act_avg_hc = hc.groupby("month_num")["actual_avg_hc"].sum().mean()
plan_rate_blend = plan_cost / (hc.groupby("month_num")["plan_avg_hc"].sum().sum())
act_rate_blend = act_cost / (hc.groupby("month_num")["actual_avg_hc"].sum().sum())

hc_effect = (act_avg_hc - plan_avg_hc) * plan_rate_blend * len(MONTHS)
rate_effect = (act_rate_blend - plan_rate_blend) * plan_avg_hc * len(MONTHS)
interaction = (act_cost - plan_cost) - hc_effect - rate_effect

print("=" * 66)
print("HEADCOUNT ROLL FORWARD — H1 2025 (Hub Delivery support org)")
print("=" * 66)
print(f"  Beginning HC (1 Jan)      plan {begin_plan:>6.1f}   actual {begin_act:>6.1f}")
print(f"  + Starts                  plan {starts_plan:>6.1f}   actual {starts_act:>6.1f}")
print(f"  - Attrition               plan {attr_plan:>6.1f}   actual {attr_act:>6.1f}")
print(f"  = Ending HC (30 Jun)      plan {end_plan:>6.1f}   actual {end_act:>6.1f}")
print(f"  Net adds                  plan {end_plan - begin_plan:>6.1f}   actual {end_act - begin_act:>6.1f}")
print(f"  Ending HC variance        {end_act - end_plan:+.1f} heads "
      f"({100 * (end_act - end_plan) / end_plan:+.1f}%)")
print(f"  Open reqs at 30 Jun       {open_end:.0f}")
print(f"  Hire-to-net-add ratio     {starts_act / max(end_act - begin_act, 1):.1f}x "
      f"(plan {starts_plan / max(end_plan - begin_plan, 1):.1f}x)")
print(f"  Annualized attrition      {100 * attr_act / act_avg_hc * 2:.1f}% "
      f"(plan {100 * attr_plan / plan_avg_hc * 2:.1f}%)")
print()
print("EMPLOYEE COST BRIDGE — H1 2025")
print(f"  Plan employee cost        {money(plan_cost)}")
print(f"  Actual employee cost      {money(act_cost)}")
print(f"  Total variance            {money(act_cost - plan_cost)} "
      f"({100 * (act_cost - plan_cost) / plan_cost:+.1f}%)")
print(f"    Headcount effect        {money(hc_effect)}")
print(f"    Rate effect             {money(rate_effect)}")
print(f"    Interaction effect      {money(interaction)}")
print(f"  Avg HC          plan {plan_avg_hc:.1f}  actual {act_avg_hc:.1f}")
print(f"  Cost/head/mo    plan {money(plan_rate_blend)}  actual {money(act_rate_blend)} "
      f"({100 * (act_rate_blend / plan_rate_blend - 1):+.1f}%)")
print()
print("OPEN REQ RUN-RATE EXPOSURE")
if len(rq):
    print(f"  Open reqs                 {len(rq)}")
    print(f"  Annualized cost if filled {money(rq.annualized_cost.sum())}")
    print(f"  Monthly run-rate step-up  {money(rq.planned_monthly_cost.sum())}")
    print(rq.groupby('function').agg(open_reqs=('req_id', 'count'),
                                     annualized=('annualized_cost', 'sum')))
print()
print("BY FUNCTION — H1")
byfn = hc.groupby("function").agg(
    starts=("actual_starts", "sum"),
    attrition=("actual_attrition", "sum"),
    open_reqs=("open_reqs_ending", "last"),
    plan_cost=("plan_employee_cost", "sum"),
    actual_cost=("actual_employee_cost", "sum"),
)
byfn["net_adds"] = byfn.starts - byfn.attrition
byfn["cost_var"] = byfn.actual_cost - byfn.plan_cost
print(byfn.round(0))
print()
print("MONTHLY NET ROLL FORWARD (all functions)")
print(net[["month_num", "plan_beginning_hc", "plan_starts", "plan_attrition",
           "plan_ending_hc", "actual_beginning_hc", "actual_starts",
           "actual_attrition", "actual_ending_hc", "open_reqs_ending"]].to_string(index=False))

# --- Tie the labor line back to the package data -------------------------
# Employee cost only means something per unit of work delivered. If the weekly
# package dataset has been generated, join to it and express headcount as
# packages per head and as a labor component of total cost to serve.
weekly_path = os.path.join(OUT_DIR, "hub_delivery_weekly.csv")
if os.path.exists(weekly_path):
    wk = pd.read_csv(weekly_path, parse_dates=["week_start"])
    wk["month"] = wk.week_start.dt.strftime("%Y-%m")
    pkg = wk.groupby("month")[["plan_packages", "actual_packages",
                               "plan_cost", "actual_cost"]].sum()
    lab = hc.groupby("month")[["plan_employee_cost", "actual_employee_cost",
                               "plan_avg_hc", "actual_avg_hc"]].sum()
    j = pkg.join(lab)
    j["plan_pkgs_per_head"] = j.plan_packages / j.plan_avg_hc
    j["actual_pkgs_per_head"] = j.actual_packages / j.actual_avg_hc
    j["actual_labor_per_pkg"] = j.actual_employee_cost / j.actual_packages
    j["actual_cost_to_serve"] = (
        (j.actual_cost + j.actual_employee_cost) / j.actual_packages)

    tot_plan_pkg, tot_act_pkg = j.plan_packages.sum(), j.actual_packages.sum()
    pph_plan = tot_plan_pkg / j.plan_avg_hc.mean()
    pph_act = tot_act_pkg / j.actual_avg_hc.mean()

    print("PRODUCTIVITY & COST TO SERVE")
    print(f"  Packages / head (H1)      plan {pph_plan:>9,.0f}   "
          f"actual {pph_act:>9,.0f}  ({100 * (pph_act / pph_plan - 1):+.1f}%)")
    print(f"  Volume vs plan            {100 * (tot_act_pkg / tot_plan_pkg - 1):+.1f}%")
    print(f"  Avg HC vs plan            "
          f"{100 * (j.actual_avg_hc.mean() / j.plan_avg_hc.mean() - 1):+.1f}%")
    print(f"  Labor / package           plan {unit(plan_cost / tot_plan_pkg).rjust(7)}   "
          f"actual {unit(act_cost / tot_act_pkg).rjust(7)}")
    print(f"  Partner cost / package    "
          f"plan {unit(j.plan_cost.sum() / tot_plan_pkg).rjust(7)}   "
          f"actual {unit(j.actual_cost.sum() / tot_act_pkg).rjust(7)}")
    print(f"  Total cost to serve       "
          f"plan {unit((j.plan_cost.sum() + plan_cost) / tot_plan_pkg).rjust(7)}   "
          f"actual {unit((j.actual_cost.sum() + act_cost) / tot_act_pkg).rjust(7)}")
    print(f"  Labor share of total      "
          f"plan {100 * plan_cost / (j.plan_cost.sum() + plan_cost):.1f}%   "
          f"actual {100 * act_cost / (j.actual_cost.sum() + act_cost):.1f}%")
    print()
    print(j[["actual_avg_hc", "actual_pkgs_per_head", "actual_labor_per_pkg",
             "actual_cost_to_serve"]].round(2).to_string())
else:
    print("PRODUCTIVITY & COST TO SERVE — skipped "
          "(run generate_data.py first to produce hub_delivery_weekly.csv)")

print()
print(f"Wrote {len(hc)} roll-forward rows and {len(rq)} open reqs to {OUT_DIR}/")
