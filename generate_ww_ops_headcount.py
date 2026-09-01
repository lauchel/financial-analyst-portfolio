"""
Generates a synthetic CONSOLIDATED HEADCOUNT & EMPLOYEE EXPENSE dataset for a
Worldwide Operations organization, modeled on the work of a central headcount
and operating-expense FP&A team: consolidate six business lines into one
forecast, explain the variance, and tie the headcount back to source systems.

IMPORTANT: This is NOT real Amazon data. Amazon does not publish headcount,
attrition or compensation by business line. Everything here is synthetic,
constructed to be *structurally* realistic:

  - Six operating lines (Fulfillment, Delivery, Distribution, Freight, Air,
    Services), each split into hourly and salaried populations, because the
    two behave nothing alike and consolidating them without the split hides
    the entire story
  - A post-peak drawdown in January and a rebuild through H1, which is the
    real shape of an operations headcount year
  - Warehouse-scale hourly attrition (~6-8%/month) against low salaried
    attrition (<1%/month)
  - A planned hourly wage step in March and a salaried merit cycle in April
  - Overtime premium that rises mechanically when a line runs understaffed,
    so a favorable headcount variance partially cancels itself in rate

Model structure
---------------
Monthly, Jan-Jun 2025, by business line x employee class:

    Beginning HC + Starts - Attrition = Ending HC
    Employee expense = Average HC x fully-loaded cost per head

The consolidated expense variance is decomposed four ways. A two-way
headcount/rate bridge is wrong at a consolidated level, because the blended
cost per head moves when the *mix* between lines shifts even if every single
line lands exactly on its planned rate. So:

    Headcount effect = (Actual HC - Plan HC) x Plan blended rate
    Mix effect       = SUM_i (dHC_i) x (Plan rate_i - Plan blended rate)
    Rate effect      = SUM_i (Plan HC_i) x (Actual rate_i - Plan rate_i)
    Interaction      = SUM_i (dHC_i) x (dRate_i)

These four terms sum exactly to the total variance (asserted at the bottom of
this script).

Random seed is fixed for reproducibility.
"""

import os

import numpy as np
import pandas as pd

np.random.seed(2025)

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
MONTHS = ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]

# --- Business line assumptions -------------------------------------------
# hc            : (hourly, salaried) headcount at 1 Jan 2025, post-peak
# rate          : (hourly, salaried) planned fully-loaded monthly cost/head, USD
# plan_path     : planned ending HC as an index of 1 Jan, by month (hourly);
#                 salaried follows a flatter version of the same path
# attr_mult     : actual attrition ran this multiple of the planned hazard
# fill          : share of authorized starts the line actually landed
# ot_sens       : overtime/premium sensitivity - how much cost per head rises
#                 per point of understaffing against plan
# units_per_hc  : planned monthly units handled per head (productivity basis)
LINES = {
    "Fulfillment": dict(
        hc=(268000, 21400), rate=(4150, 11900),
        plan_path=[0.94, 0.92, 0.93, 0.95, 0.97, 0.99],
        attr_mult=1.14, fill=0.93, ot_sens=0.55, units_per_hc=1850),
    "Delivery": dict(
        hc=(96500, 9200), rate=(4480, 12400),
        plan_path=[0.96, 0.95, 0.97, 1.00, 1.03, 1.06],
        attr_mult=1.22, fill=0.88, ot_sens=0.70, units_per_hc=2420),
    "Distribution": dict(
        hc=(54000, 5800), rate=(4320, 11600),
        plan_path=[0.95, 0.94, 0.95, 0.97, 0.99, 1.01],
        attr_mult=1.08, fill=0.95, ot_sens=0.50, units_per_hc=3100),
    "Freight": dict(
        hc=(21000, 4100), rate=(5100, 12900),
        plan_path=[0.97, 0.97, 0.98, 0.99, 1.01, 1.02],
        attr_mult=1.02, fill=0.97, ot_sens=0.35, units_per_hc=4600),
    "Air": dict(
        hc=(12400, 3600), rate=(5650, 13800),
        plan_path=[0.99, 1.01, 1.04, 1.07, 1.10, 1.13],
        attr_mult=0.94, fill=1.16, ot_sens=0.30, units_per_hc=2050),
    "Services": dict(
        hc=(28000, 6300), rate=(3780, 10900),
        plan_path=[0.97, 0.96, 0.96, 0.97, 0.98, 0.98],
        attr_mult=1.05, fill=0.91, ot_sens=0.40, units_per_hc=1320),
}

CLASSES = {
    # (planned monthly attrition hazard, index into the hc/rate tuples)
    "Hourly":   dict(attr=0.068, idx=0, salaried=False),
    "Salaried": dict(attr=0.009, idx=1, salaried=True),
}

# Planned compensation actions already in the plan: an hourly wage step in
# March and the salaried merit cycle in April.
WAGE_STEP = {"Hourly": [1.0, 1.0, 1.025, 1.025, 1.025, 1.025],
             "Salaried": [1.0, 1.0, 1.0, 1.032, 1.032, 1.032]}

# Market drift on top of the planned actions (wage pressure the plan missed).
MARKET_DRIFT = {"Hourly": [0.004, 0.007, 0.011, 0.014, 0.018, 0.021],
                "Salaried": [0.002, 0.003, 0.005, 0.007, 0.008, 0.010]}
RATE_NOISE = 0.004

rows = []
for line, cfg in LINES.items():
    for cls, ccfg in CLASSES.items():
        i = ccfg["idx"]
        begin_hc = cfg["hc"][i]
        base_rate = cfg["rate"][i]

        plan_hc = begin_hc
        act_hc = begin_hc

        for m, month in enumerate(MONTHS):
            # ---------------- PLAN ----------------
            # Salaried follows a flatter version of the line's HC path: the
            # support structure does not flex with peak the way hourly does.
            path = cfg["plan_path"][m]
            if ccfg["salaried"]:
                path = 1 + (path - 1) * 0.35
            plan_begin = plan_hc
            plan_end = begin_hc * path
            plan_attr_rate = ccfg["attr"]
            plan_attrition = plan_begin * plan_attr_rate
            # Starts are the plug: whatever it takes to land the planned
            # ending headcount after budgeted attrition.
            plan_starts = max(plan_end - plan_begin + plan_attrition, 0.0)
            plan_hc = plan_end
            plan_avg = (plan_begin + plan_end) / 2

            # ---------------- ACTUAL --------------
            act_begin = act_hc
            act_attr_rate = plan_attr_rate * cfg["attr_mult"]
            act_attrition = act_begin * act_attr_rate * (
                1 + np.random.normal(0, 0.03))
            # Recruiting lands only part of the authorized starts (Air is
            # over-hiring against its plan, hence fill > 1).
            act_starts = plan_starts * cfg["fill"] * (
                1 + np.random.normal(0, 0.04))
            act_end = act_begin + act_starts - act_attrition
            act_hc = act_end
            act_avg = (act_begin + act_end) / 2

            # ---------------- RATE ----------------
            plan_rate = base_rate * WAGE_STEP[cls][m]
            # Understaffing against plan is covered with overtime and premium
            # pay, so the cost per head rises as the headcount gap widens.
            understaff = max(0.0, (plan_end - act_end) / plan_end)
            ot_uplift = understaff * cfg["ot_sens"]
            act_rate = plan_rate * (
                1 + MARKET_DRIFT[cls][m] + ot_uplift
                + np.random.normal(0, RATE_NOISE))

            rows.append({
                # counterfactual rate with no overtime uplift, used to split
                # the rate effect into market wage drift vs. the overtime the
                # headcount gap itself caused
                "rate_no_ot": round(act_rate / (1 + ot_uplift), 2),
                "understaff_pct": round(100 * understaff, 2),
                "month": month,
                "month_num": m + 1,
                "business_line": line,
                "employee_class": cls,
                "plan_beginning_hc": round(plan_begin),
                "plan_starts": round(plan_starts),
                "plan_attrition": round(plan_attrition),
                "plan_ending_hc": round(plan_end),
                "plan_avg_hc": round(plan_avg, 1),
                "actual_beginning_hc": round(act_begin),
                "actual_starts": round(act_starts),
                "actual_attrition": round(act_attrition),
                "actual_ending_hc": round(act_end),
                "actual_avg_hc": round(act_avg, 1),
                "plan_cost_per_head": round(plan_rate, 2),
                "actual_cost_per_head": round(act_rate, 2),
                "plan_employee_expense": round(plan_avg * plan_rate, 2),
                "actual_employee_expense": round(act_avg * act_rate, 2),
                "plan_units": round(plan_avg * cfg["units_per_hc"]),
                "actual_units": round(act_avg * cfg["units_per_hc"]
                                      * (1 + np.random.normal(0.012, 0.02))),
            })

df = pd.DataFrame(rows)
os.makedirs(OUT_DIR, exist_ok=True)
df.to_csv(os.path.join(OUT_DIR, "ww_ops_headcount.csv"), index=False)


# =========================================================================
# Consolidated four-way expense bridge
# =========================================================================
def bridge(frame):
    """Headcount / mix / rate / interaction decomposition.

    Returns the four effects plus the total they must reconcile to. Computed
    at business line x employee class granularity, then summed - which is the
    only way the mix term means anything.
    """
    g = frame.groupby(["business_line", "employee_class"], as_index=False).agg(
        plan_hc=("plan_avg_hc", "sum"),
        act_hc=("actual_avg_hc", "sum"),
        plan_exp=("plan_employee_expense", "sum"),
        act_exp=("actual_employee_expense", "sum"))
    g["plan_rate"] = g.plan_exp / g.plan_hc
    g["act_rate"] = g.act_exp / g.act_hc
    g["d_hc"] = g.act_hc - g.plan_hc
    g["d_rate"] = g.act_rate - g.plan_rate

    plan_blend = g.plan_exp.sum() / g.plan_hc.sum()

    hc_effect = g.d_hc.sum() * plan_blend
    mix_effect = (g.d_hc * (g.plan_rate - plan_blend)).sum()
    rate_effect = (g.plan_hc * g.d_rate).sum()
    interaction = (g.d_hc * g.d_rate).sum()
    total = g.act_exp.sum() - g.plan_exp.sum()
    return dict(headcount=hc_effect, mix=mix_effect, rate=rate_effect,
                interaction=interaction, total=total, plan_blend=plan_blend,
                detail=g)


br = bridge(df)
# The four effects are an identity, not an approximation. Prove it.
assert abs((br["headcount"] + br["mix"] + br["rate"] + br["interaction"])
           - br["total"]) < 1.0, "bridge does not reconcile"


# =========================================================================
# Source-system tie-out
# =========================================================================
# A consolidated headcount number is only usable if it ties to the systems it
# came from. Three sources never agree by construction, and the reconciling
# items between them are known and repeatable:
#   HRIS active heads -> payroll paid heads -> ledger FTE
june = df[df.month == "2025-06"]
hris_active = int(june.actual_ending_hc.sum())

recon_items = [
    ("HRIS active headcount", hris_active, "Source of truth for heads; "
     "all active employment records at month end"),
    ("Less: unpaid leave of absence", -int(round(hris_active * 0.0121)),
     "Active in HRIS, no payroll record in the period"),
    ("Less: terminations after payroll cutoff",
     -int(round(hris_active * 0.0034)),
     "Timing - separated before month end, paid in the following cycle"),
    ("Add: contingent and agency workers", int(round(hris_active * 0.0186)),
     "Paid through payroll, not carried as HRIS employees"),
    ("= Payroll paid headcount", None, ""),
    ("Less: part-time FTE conversion", -int(round(hris_active * 0.0273)),
     "Ledger carries FTE; part-time heads convert at scheduled hours"),
    ("Less: capitalized project labor", -int(round(hris_active * 0.0042)),
     "Charged to capital, not to operating expense"),
    ("= Ledger FTE (employee expense basis)", None, ""),
]
payroll_paid = hris_active + sum(
    v for n, v, _ in recon_items[1:4] if v is not None)
ledger_fte = payroll_paid + sum(
    v for n, v, _ in recon_items[5:7] if v is not None)
# A small unexplained residual is normal; the control is whether it clears
# tolerance, set here at 10 basis points of headcount.
residual = int(round(hris_active * 0.00061))
tolerance = int(round(hris_active * 0.0010))

recon_rows = []
running = 0
for name, val, note in recon_items:
    if name.startswith("="):
        running = payroll_paid if "Payroll" in name else ledger_fte
        recon_rows.append(dict(line_item=name, heads=running,
                               subtotal=True, note=note))
    else:
        running = hris_active if val == hris_active else running + val
        recon_rows.append(dict(line_item=name, heads=val,
                               subtotal=False, note=note))
recon_rows.append(dict(line_item="Unexplained residual", heads=residual,
                       subtotal=False,
                       note=f"Within {tolerance:,} head tolerance (10 bps)"))
rec = pd.DataFrame(recon_rows)
rec.to_csv(os.path.join(OUT_DIR, "ww_ops_source_reconciliation.csv"),
           index=False)


# =========================================================================
# Reporting
# =========================================================================
def money(x, unit="M"):
    return f"${x / 1e6:,.1f}M" if unit == "M" else f"${x / 1e9:,.2f}B"


tot = df.groupby("month_num", as_index=False).sum(numeric_only=True)
begin = df[df.month_num == 1]
end = df[df.month_num == 6]

print("=" * 74)
print("WW OPERATIONS — CONSOLIDATED HEADCOUNT & EMPLOYEE EXPENSE, H1 2025")
print("=" * 74)
print(f"  Beginning HC (1 Jan)   plan {begin.plan_beginning_hc.sum():>9,}"
      f"   actual {begin.actual_beginning_hc.sum():>9,}")
print(f"  + Starts               plan {df.plan_starts.sum():>9,}"
      f"   actual {df.actual_starts.sum():>9,}")
print(f"  - Attrition            plan {df.plan_attrition.sum():>9,}"
      f"   actual {df.actual_attrition.sum():>9,}")
print(f"  = Ending HC (30 Jun)   plan {end.plan_ending_hc.sum():>9,}"
      f"   actual {end.actual_ending_hc.sum():>9,}")
hc_var = end.actual_ending_hc.sum() - end.plan_ending_hc.sum()
print(f"  Ending HC variance     {hc_var:+,} heads "
      f"({100 * hc_var / end.plan_ending_hc.sum():+.2f}%)")
print(f"  Annualized attrition   plan "
      f"{200 * df.plan_attrition.sum() / df.plan_avg_hc.sum() * 6:.1f}%"
      f"   actual "
      f"{200 * df.actual_attrition.sum() / df.actual_avg_hc.sum() * 6:.1f}%")
print()

print("CONSOLIDATED EMPLOYEE EXPENSE BRIDGE — H1 2025")
print(f"  Plan employee expense   {money(df.plan_employee_expense.sum(), 'B')}")
print(f"  Actual employee expense {money(df.actual_employee_expense.sum(), 'B')}")
print(f"  Total variance          {money(br['total'])} "
      f"({100 * br['total'] / df.plan_employee_expense.sum():+.2f}%)")
print(f"    Headcount effect      {money(br['headcount'])}")
print(f"    Mix effect            {money(br['mix'])}")
print(f"    Rate effect           {money(br['rate'])}")
print(f"    Interaction effect    {money(br['interaction'])}")
print(f"  Blended cost/head/mo    plan ${br['plan_blend']:,.0f}   actual "
      f"${df.actual_employee_expense.sum() / df.actual_avg_hc.sum():,.0f}")
print()

# How much of the rate effect is the organization paying overtime to cover a
# headcount gap it created, rather than market wage movement? Rebuild the rate
# effect on the no-overtime counterfactual and take the difference.
rate_effect_market = ((df.groupby(["business_line", "employee_class"])
                       .apply(lambda g: (g.plan_avg_hc.sum())
                              * ((g.rate_no_ot * g.actual_avg_hc).sum()
                                 / g.actual_avg_hc.sum()
                                 - g.plan_employee_expense.sum() / g.plan_avg_hc.sum()),
                              include_groups=False)).sum())
rate_effect_ot = br["rate"] - rate_effect_market
print("RATE EFFECT — WHAT IS ACTUALLY DRIVING IT")
print(f"  Total rate effect       {money(br['rate'])}")
print(f"    Market wage drift     {money(rate_effect_market)} "
      f"({100 * rate_effect_market / br['rate']:.0f}%)")
print(f"    Overtime / premium    {money(rate_effect_ot)} "
      f"({100 * rate_effect_ot / br['rate']:.0f}%)  <- caused by the HC gap")
print(f"  Overtime offsets {100 * rate_effect_ot / abs(br['headcount']):.0f}% "
      f"of the {money(br['headcount'])} favorable headcount variance")
print(f"  Avg understaffing vs plan, Jun: "
      f"{df[df.month_num == 6].understaff_pct.max():.1f}% worst line, "
      f"{(df[df.month_num == 6].understaff_pct * df[df.month_num == 6].actual_avg_hc).sum() / df[df.month_num == 6].actual_avg_hc.sum():.1f}% weighted avg")
print()

print("MONTHLY CONSOLIDATED SERIES")
ms = df.groupby("month").agg(
    plan_end=("plan_ending_hc", "sum"), act_end=("actual_ending_hc", "sum"),
    starts=("actual_starts", "sum"), attr=("actual_attrition", "sum"),
    plan_exp=("plan_employee_expense", "sum"),
    act_exp=("actual_employee_expense", "sum"))
ms["hc_var_pct"] = 100 * (ms.act_end / ms.plan_end - 1)
ms["exp_var_m"] = (ms.act_exp - ms.plan_exp) / 1e6
print(ms.round(1).to_string())
print()

print("BY BUSINESS LINE — ENDING HC AND EXPENSE VARIANCE")
bl = df.groupby("business_line").agg(
    plan_end=("plan_ending_hc", lambda s: s[df.loc[s.index, "month_num"] == 6].sum()),
    act_end=("actual_ending_hc", lambda s: s[df.loc[s.index, "month_num"] == 6].sum()),
    plan_exp=("plan_employee_expense", "sum"),
    act_exp=("actual_employee_expense", "sum"))
bl["hc_var_pct"] = 100 * (bl.act_end / bl.plan_end - 1)
bl["exp_var"] = bl.act_exp - bl.plan_exp
bl["exp_var_pct"] = 100 * (bl.act_exp / bl.plan_exp - 1)
bl = bl.sort_values("hc_var_pct")
for line, r in bl.iterrows():
    print(f"  {line:<14} HC {r.act_end:>9,.0f} vs plan {r.plan_end:>9,.0f} "
          f"({r.hc_var_pct:+6.2f}%)   expense {money(r.exp_var):>9} "
          f"({r.exp_var_pct:+6.2f}%)")
print(f"  {'CONSOLIDATED':<14} HC {bl.act_end.sum():>9,.0f} vs plan "
      f"{bl.plan_end.sum():>9,.0f} "
      f"({100 * (bl.act_end.sum() / bl.plan_end.sum() - 1):+6.2f}%)   "
      f"expense {money(bl.exp_var.sum()):>9} "
      f"({100 * (bl.act_exp.sum() / bl.plan_exp.sum() - 1):+6.2f}%)")
print(f"  Gross absolute line variance: "
      f"{money(bl.exp_var.abs().sum())} against a "
      f"{money(abs(bl.exp_var.sum()))} consolidated net")
print()

print("BY EMPLOYEE CLASS")
cl = df.groupby("employee_class").agg(
    act_end=("actual_ending_hc", lambda s: s[df.loc[s.index, "month_num"] == 6].sum()),
    plan_exp=("plan_employee_expense", "sum"),
    act_exp=("actual_employee_expense", "sum"),
    starts=("actual_starts", "sum"), attr=("actual_attrition", "sum"),
    avg_hc=("actual_avg_hc", "sum"))
cl["exp_var"] = cl.act_exp - cl.plan_exp
cl["annual_attr_pct"] = 200 * cl.attr / cl.avg_hc * 6
print(cl[["act_end", "starts", "attr", "annual_attr_pct", "exp_var"]].round(0).to_string())
print()

print("SOURCE-SYSTEM TIE-OUT — 30 JUN")
for _, r in rec.iterrows():
    mark = "  " if not r.subtotal else "> "
    print(f"  {mark}{r.line_item:<42} {r.heads:>10,}")
print(f"  Tolerance (10 bps of HC): {tolerance:,} heads — "
      f"residual {residual:,} is {'WITHIN' if residual <= tolerance else 'OUTSIDE'} tolerance")
print()

print("WORKFORCE PRODUCTIVITY — UNITS PER HEAD, H1")
pr = df.groupby("business_line").agg(
    plan_units=("plan_units", "sum"), act_units=("actual_units", "sum"),
    plan_hc=("plan_avg_hc", "sum"), act_hc=("actual_avg_hc", "sum"))
pr["plan_uph"] = pr.plan_units / pr.plan_hc
pr["act_uph"] = pr.act_units / pr.act_hc
pr["var_pct"] = 100 * (pr.act_uph / pr.plan_uph - 1)
print(pr[["plan_uph", "act_uph", "var_pct"]].round(1).to_string())
print(f"  CONSOLIDATED units/head  plan {pr.plan_units.sum() / pr.plan_hc.sum():,.0f}"
      f"   actual {pr.act_units.sum() / pr.act_hc.sum():,.0f}"
      f"   ({100 * ((pr.act_units.sum() / pr.act_hc.sum()) / (pr.plan_units.sum() / pr.plan_hc.sum()) - 1):+.1f}%)")
print()
print(f"Wrote {len(df)} rows to {OUT_DIR}/ww_ops_headcount.csv")
print(f"Wrote {len(rec)} tie-out rows to {OUT_DIR}/ww_ops_source_reconciliation.csv")
