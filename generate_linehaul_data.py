"""
Generates a synthetic MIDDLE MILE OVER-THE-ROAD LINEHAUL dataset, modeling the
cost structure a transportation finance team manages: linehaul between
buildings, split across a fixed dedicated fleet and variable purchased
transportation, with fuel surcharge carried separately from base rate.

IMPORTANT: This is NOT real Amazon data. Amazon does not publish lane-level
linehaul costs, carrier rates, or fleet commitments. The dataset is synthetic,
built to be *structurally* realistic using published truckload economics:

  - Dry van contract linehaul around $2.05/mile ex-fuel, with spot pricing at a
    substantial premium to contract when capacity is tight
  - Fuel surcharge computed the way real contracts compute it, from a published
    diesel index against a contractual peg and assumed MPG, rather than being
    baked into the rate
  - Truckload empty (deadhead) mileage in the high single digits to mid teens
    as a share of total miles
  - Dedicated fleet paid as a weekly fixed commitment per tractor plus a lower
    per-mile rate, so unused committed capacity is a real cost

Why the cost model is built this way
------------------------------------
Three structural facts drive every finding in the analysis, and all three are
lost if linehaul is modeled as a single blended rate per mile:

1. FUEL IS MECHANICAL. The surcharge moves with a public diesel index that
   nobody in the business controls. Leaving it inside the rate means a diesel
   move shows up as a rate variance and gets discussed as if it were a
   negotiation outcome. Carried separately, base rate becomes the number the
   team can actually manage.

2. MILES ARE NOT ALL DEMAND. Total miles are loaded miles plus empty
   repositioning miles. Loaded miles move with volume; empty miles move with
   how well the network is balanced. Merging them means a deadhead problem
   reads as growth.

3. DEDICATED CAPACITY IS FIXED. A committed tractor costs the same whether it
   runs or sits, and volume above the commitment overflows to spot at a
   premium. Both under- and over-running the commitment cost money, in
   different cost centers, and a per-mile average hides both.

Random seed is fixed for reproducibility.
"""

import os
from datetime import date, timedelta

import numpy as np
import pandas as pd

np.random.seed(7)

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
WEEKS = 26
START_DATE = date(2025, 1, 6)
N_LANES = 60

# --- Fuel surcharge mechanics -------------------------------------------
# The standard contractual form: the shipper absorbs diesel up to a pegged
# price, and pays the excess divided by an assumed fleet MPG. Both the peg and
# the MPG are negotiated terms, which is exactly why the surcharge has to be
# recomputed and audited rather than accepted as invoiced.
FSC_PEG_USD_PER_GAL = 1.25
FSC_ASSUMED_MPG = 6.0
PLAN_DIESEL_USD_PER_GAL = 3.60          # the plan's flat diesel assumption

# --- Carrier types -------------------------------------------------------
# base_rate  : $/mile paid per mile run, excluding fuel surcharge
# fixed_week : weekly cost per committed tractor (dedicated only)
#
# Dedicated is NOT a cheap per-mile rate. The driver and the tractor are paid
# for by the week whether they roll or not, so almost all of the cost is the
# weekly commitment and the only per-mile element is maintenance and tyres.
# Pricing dedicated as a per-mile rate on top of its fixed cost double-counts
# the driver, and - worse - hides the fact that its true cost per mile is
# entirely a function of how hard the committed tractor is worked.
CARRIERS = {
    "Dedicated": dict(base_rate=0.18, fixed_week=3100.0, variable=False),
    "Contracted OTR": dict(base_rate=2.08, fixed_week=0.0, variable=True),
    "Spot": dict(base_rate=2.71, fixed_week=0.0, variable=True),
}

# A committed tractor turns roughly this many linehaul loads a week. It is the
# conversion between a capacity commitment expressed in loads and the tractors
# actually paid for.
LOADS_PER_TRACTOR_WEEK = 4.2

LANE_TYPES = ["FC to Sort Center", "Sort Center to Sort Center",
              "Sort Center to Delivery Station"]
REGIONS = ["Northeast", "Southeast", "Midwest", "West", "Southwest"]

# --- Operating assumptions ----------------------------------------------
PLAN_EMPTY_MILE_PCT = 0.090     # plan: 9.0% of total miles run empty
ACTUAL_EMPTY_DRIFT = 0.028      # actual ran ~2.8pts worse on network balance
PLAN_CUBE_UTIL = 0.87           # plan trailer cube fill
ACTUAL_CUBE_DRIFT = -0.05       # actual fill ran below plan
PACKAGES_PER_FULL_TRAILER = 2400
PLAN_VOL_GROWTH_WK = 0.011      # planned weekly load growth
ACTUAL_VOL_UPSIDE = 0.043       # demand ran above plan, on average
# ACTUAL_VOL_DISPERSION is applied per lane, not per week - see demand_factor

# Weekly diesel path. The plan assumed a flat $3.60; the actual index drifted
# down through the half, which produces a favorable fuel variance that has
# nothing to do with how the network was run.
_diesel = np.concatenate([
    np.linspace(3.72, 3.58, 10),
    np.linspace(3.57, 3.41, 9),
    np.linspace(3.40, 3.36, 7),
]) + np.random.normal(0, 0.012, WEEKS)


def fsc_per_mile(diesel_price: float) -> float:
    """Contractual fuel surcharge per mile from a diesel index."""
    return max(0.0, (diesel_price - FSC_PEG_USD_PER_GAL) / FSC_ASSUMED_MPG)


# --- Build the lane network ---------------------------------------------
rng = np.random.default_rng(7)
lanes = pd.DataFrame({
    "lane_id": [f"L{200 + i}" for i in range(N_LANES)],
    "region": rng.choice(REGIONS, N_LANES, p=[0.22, 0.21, 0.20, 0.22, 0.15]),
    "lane_type": rng.choice(LANE_TYPES, N_LANES, p=[0.40, 0.25, 0.35]),
    "distance_miles": rng.integers(180, 920, N_LANES),
    "base_loads_per_week": rng.integers(6, 42, N_LANES),
})
# Dedicated commitment is sized against the planned baseline at contract time.
# The spread matters: lanes committed near their full baseline have no headroom
# for upside, and lanes committed above their eventual actual volume end up
# paying for tractors that sit. Both happen in a real network, simultaneously.
# Commitments are sized at contract time against forecast mid-period volume,
# lane by lane. That is the structural weakness: capacity is committed to a
# specific lane, so a lane that under-delivers its forecast cannot lend its
# tractors to a lane that over-delivers.
_mid_period_plan = lanes.base_loads_per_week * (1 + PLAN_VOL_GROWTH_WK) ** 13
lanes["dedicated_committed_loads"] = np.floor(
    _mid_period_plan * rng.uniform(0.50, 0.92, N_LANES)).astype(int)
# Persistent lane-level demand skew: volume gets re-routed across the network,
# so some lanes run structurally below their forecast for the whole half while
# others run above it. Drawing fresh noise each week would wash this out and
# hide the misallocation entirely.
lanes["demand_factor"] = rng.normal(1.0, 0.115, N_LANES).clip(0.68, 1.35)
lanes["committed_tractors"] = np.ceil(
    lanes.dedicated_committed_loads / LOADS_PER_TRACTOR_WEEK).astype(int)

records = []
for _, lane in lanes.iterrows():
    plan_loads = float(lane.base_loads_per_week)
    dist = float(lane.distance_miles)
    committed = int(lane.dedicated_committed_loads)
    tractors = int(lane.committed_tractors)
    lane_factor = float(lane.demand_factor)

    for wk in range(WEEKS):
        week_start = START_DATE + timedelta(weeks=wk)
        plan_loads *= (1 + PLAN_VOL_GROWTH_WK)

        # ---------------- PLAN ----------------
        plan_total_loads = plan_loads
        # Plan assumes demand sits at the dedicated commitment first, then
        # contracted, and only a thin slice of spot.
        p_ded = min(plan_total_loads, committed)
        p_rest = max(plan_total_loads - p_ded, 0.0)
        p_con = p_rest * 0.78
        p_spot = p_rest * 0.22

        plan_fsc = fsc_per_mile(PLAN_DIESEL_USD_PER_GAL)

        # ---------------- ACTUAL --------------
        demand_noise = rng.normal(ACTUAL_VOL_UPSIDE, 0.070)
        act_total_loads = max(
            plan_total_loads * lane_factor * (1 + demand_noise), 0.0)
        # Dedicated capacity is a hard ceiling: anything above it overflows to
        # purchased transportation, and the overflow skews to spot because
        # contracted capacity is also committed in advance.
        a_ded = min(act_total_loads, committed)
        a_rest = max(act_total_loads - a_ded, 0.0)
        a_con = a_rest * 0.62
        a_spot = a_rest * 0.38

        act_diesel = float(_diesel[wk])
        act_fsc = fsc_per_mile(act_diesel)

        # Base rates drift with market capacity; spot moves most.
        rate_drift = {"Dedicated": 1.0 + 0.0004 * wk,
                      "Contracted OTR": 1.0 + 0.0011 * wk + rng.normal(0, 0.004),
                      "Spot": 1.0 + 0.0034 * wk + rng.normal(0, 0.018)}

        plan_empty_pct = PLAN_EMPTY_MILE_PCT
        act_empty_pct = PLAN_EMPTY_MILE_PCT + ACTUAL_EMPTY_DRIFT * (
            0.55 + 0.45 * wk / WEEKS) + rng.normal(0, 0.006)
        act_empty_pct = float(np.clip(act_empty_pct, 0.02, 0.30))

        plan_cube = PLAN_CUBE_UTIL
        act_cube = float(np.clip(
            PLAN_CUBE_UTIL + ACTUAL_CUBE_DRIFT * (0.5 + 0.5 * wk / WEEKS)
            + rng.normal(0, 0.012), 0.5, 1.0))

        for carrier, p_loads, a_loads in (
                ("Dedicated", p_ded, a_ded),
                ("Contracted OTR", p_con, a_con),
                ("Spot", p_spot, a_spot)):
            cfg = CARRIERS[carrier]

            # Miles. Loaded miles follow loads; empty miles are the network
            # balance penalty on top, and are billed at the same rate.
            p_loaded = p_loads * dist
            p_empty = p_loaded * plan_empty_pct / (1 - plan_empty_pct)
            a_loaded = a_loads * dist
            a_empty = a_loaded * act_empty_pct / (1 - act_empty_pct)

            p_base = cfg["base_rate"]
            a_base = cfg["base_rate"] * rate_drift[carrier]

            # Accessorials: detention and layover, per load, higher on spot
            # where the carrier relationship is transactional.
            acc_per_load = {"Dedicated": 11.0, "Contracted OTR": 24.0,
                            "Spot": 58.0}[carrier]
            p_acc = p_loads * acc_per_load
            a_acc = a_loads * acc_per_load * (1 + rng.normal(0.12, 0.05))

            # Fixed fleet cost is incurred on the commitment, not on usage:
            # tractors x weekly rate, whether or not the tractors roll. It is
            # identical in plan and actual on purpose - a contractual
            # commitment that does not flex with volume is what "fixed" means,
            # and the bridge showing exactly zero here is the evidence.
            p_fixed = cfg["fixed_week"] * tractors if carrier == "Dedicated" else 0.0
            a_fixed = p_fixed

            # Invoiced fuel surcharge. Most carriers bill it correctly; a
            # minority bill off a stale index or the wrong peg, which is what
            # the recompute control is for.
            billing_error = 0.0
            if carrier != "Dedicated" and rng.random() < 0.080:
                billing_error = abs(rng.normal(0.030, 0.013))
            invoiced_fsc = act_fsc + billing_error

            records.append({
                "lane_id": lane.lane_id,
                "region": lane.region,
                "lane_type": lane.lane_type,
                "distance_miles": dist,
                "week_num": wk + 1,
                "week_start": week_start,
                "carrier_type": carrier,
                "cost_behavior": "Fixed" if carrier == "Dedicated" else "Variable",
                "dedicated_committed_loads": committed if carrier == "Dedicated" else 0,
                "committed_tractors": tractors if carrier == "Dedicated" else 0,

                "plan_loads": round(p_loads, 2),
                "actual_loads": round(a_loads, 2),
                "plan_loaded_miles": round(p_loaded, 1),
                "actual_loaded_miles": round(a_loaded, 1),
                "plan_empty_miles": round(p_empty, 1),
                "actual_empty_miles": round(a_empty, 1),

                "plan_base_rate_per_mile": round(p_base, 4),
                "actual_base_rate_per_mile": round(a_base, 4),
                "plan_fsc_per_mile": round(plan_fsc, 4),
                "actual_fsc_per_mile": round(act_fsc, 4),
                "invoiced_fsc_per_mile": round(invoiced_fsc, 4),
                "diesel_price_usd_gal": round(act_diesel, 4),

                "plan_accessorials": round(p_acc, 2),
                "actual_accessorials": round(a_acc, 2),
                "plan_fixed_fleet_cost": round(p_fixed, 2),
                "actual_fixed_fleet_cost": round(a_fixed, 2),

                "plan_cube_util": round(plan_cube, 4),
                "actual_cube_util": round(act_cube, 4),
                "plan_packages": round(p_loads * PACKAGES_PER_FULL_TRAILER * plan_cube),
                "actual_packages": round(a_loads * PACKAGES_PER_FULL_TRAILER * act_cube),
            })

df = pd.DataFrame(records)

# --- Derived cost columns ------------------------------------------------
for side in ("plan", "actual"):
    df[f"{side}_total_miles"] = df[f"{side}_loaded_miles"] + df[f"{side}_empty_miles"]
    fsc_col = "plan_fsc_per_mile" if side == "plan" else "invoiced_fsc_per_mile"
    df[f"{side}_linehaul_cost"] = (df[f"{side}_total_miles"]
                                   * df[f"{side}_base_rate_per_mile"])
    df[f"{side}_fuel_cost"] = df[f"{side}_total_miles"] * df[fsc_col]
    df[f"{side}_total_cost"] = (df[f"{side}_linehaul_cost"] + df[f"{side}_fuel_cost"]
                                + df[f"{side}_accessorials"]
                                + df[f"{side}_fixed_fleet_cost"])

os.makedirs(OUT_DIR, exist_ok=True)
df.to_csv(os.path.join(OUT_DIR, "linehaul_weekly.csv"), index=False)
lanes.to_csv(os.path.join(OUT_DIR, "lane_roster.csv"), index=False)


# =========================================================================
# Cost bridge
# =========================================================================
def money(x):
    return f"${x:,.0f}" if abs(x) < 1e6 else f"${x / 1e6:,.2f}M"


def linehaul_bridge(frame: pd.DataFrame) -> dict:
    """Decompose the linehaul cost variance into drivers a carrier manager owns.

    Structure: cost = miles x rate, summed over segments, so the four-way
    quantity / mix / rate / interaction identity applies. The two terms that
    matter most are then split further, because their halves have different
    owners:

        quantity -> loaded miles (demand) vs empty miles (network balance)
        rate     -> base rate (negotiation) vs fuel (a public diesel index)

    Fixed fleet cost and accessorials sit outside the miles x rate structure
    and are carried as their own terms. Everything sums to the total variance,
    which is asserted before anything is reported.
    """
    seg = frame.groupby(["lane_id", "carrier_type"], as_index=False).agg(
        plan_miles=("plan_total_miles", "sum"),
        act_miles=("actual_total_miles", "sum"),
        plan_loaded=("plan_loaded_miles", "sum"),
        act_loaded=("actual_loaded_miles", "sum"),
        plan_empty=("plan_empty_miles", "sum"),
        act_empty=("actual_empty_miles", "sum"),
        plan_lh=("plan_linehaul_cost", "sum"),
        act_lh=("actual_linehaul_cost", "sum"),
        plan_fuel=("plan_fuel_cost", "sum"),
        act_fuel=("actual_fuel_cost", "sum"),
        plan_acc=("plan_accessorials", "sum"),
        act_acc=("actual_accessorials", "sum"),
        plan_fix=("plan_fixed_fleet_cost", "sum"),
        act_fix=("actual_fixed_fleet_cost", "sum"),
    )
    # all-in variable rate per mile, by segment
    seg["plan_rate"] = (seg.plan_lh + seg.plan_fuel) / seg.plan_miles
    seg["act_rate"] = (seg.act_lh + seg.act_fuel) / seg.act_miles
    seg["d_miles"] = seg.act_miles - seg.plan_miles
    seg["d_rate"] = seg.act_rate - seg.plan_rate

    plan_blend = (seg.plan_lh + seg.plan_fuel).sum() / seg.plan_miles.sum()

    quantity = seg.d_miles.sum() * plan_blend
    mix = (seg.d_miles * (seg.plan_rate - plan_blend)).sum()
    rate = (seg.plan_miles * seg.d_rate).sum()
    interaction = (seg.d_miles * seg.d_rate).sum()
    accessorial = (seg.act_acc - seg.plan_acc).sum()
    fixed = (seg.act_fix - seg.plan_fix).sum()

    total = ((seg.act_lh + seg.act_fuel + seg.act_acc + seg.act_fix).sum()
             - (seg.plan_lh + seg.plan_fuel + seg.plan_acc + seg.plan_fix).sum())

    # Split quantity into demand-driven and network-balance-driven miles.
    d_loaded = (seg.act_loaded - seg.plan_loaded).sum()
    d_empty = (seg.act_empty - seg.plan_empty).sum()
    d_total = d_loaded + d_empty
    # Apportion the quantity effect between the two kinds of extra mile. Guard
    # the denominator: if loaded and empty moved in opposite directions the
    # split is not meaningful and the whole effect stays unallocated.
    if abs(d_total) < 1e-6 or d_loaded * d_empty < 0:
        loaded_effect, empty_effect = quantity, 0.0
    else:
        loaded_effect = quantity * d_loaded / d_total
        empty_effect = quantity * d_empty / d_total

    # Split rate into base rate and fuel, holding plan miles.
    seg["plan_base_r"] = seg.plan_lh / seg.plan_miles
    seg["act_base_r"] = seg.act_lh / seg.act_miles
    seg["plan_fuel_r"] = seg.plan_fuel / seg.plan_miles
    seg["act_fuel_r"] = seg.act_fuel / seg.act_miles
    base_effect = (seg.plan_miles * (seg.act_base_r - seg.plan_base_r)).sum()
    fuel_effect = (seg.plan_miles * (seg.act_fuel_r - seg.plan_fuel_r)).sum()

    out = dict(loaded_miles=loaded_effect, empty_miles=empty_effect,
               base_rate=base_effect, fuel=fuel_effect, mix=mix,
               accessorials=accessorial, fixed_fleet=fixed,
               interaction=interaction, total=total,
               quantity_total=quantity, rate_total=rate,
               plan_blended_rate=plan_blend)

    recon = (loaded_effect + empty_effect + base_effect + fuel_effect + mix
             + accessorial + fixed + interaction)
    assert abs(recon - total) < max(1.0, abs(total) * 1e-9), (
        f"linehaul bridge does not reconcile: {recon:,.2f} vs {total:,.2f}")
    return out


br = linehaul_bridge(df)

# =========================================================================
# Controls
# =========================================================================
# Fuel surcharge recompute. The contract defines the surcharge as a formula on
# a published index, so it can be recalculated line by line and compared to
# what was invoiced. This is the control that recovers money.
df["fsc_overbilled_per_mile"] = (df.invoiced_fsc_per_mile
                                 - df.actual_fsc_per_mile).round(4)
df["fsc_overbilled_dollars"] = (df.fsc_overbilled_per_mile
                                * df.actual_total_miles).round(2)
exceptions = df[df.fsc_overbilled_per_mile > 0.0001].copy()
fsc_recovery = exceptions.fsc_overbilled_dollars.sum()

# Dedicated fleet utilization: committed capacity actually used.
ded = df[df.carrier_type == "Dedicated"]
ded_util_plan = ded.plan_loads.sum() / ded.dedicated_committed_loads.sum()
ded_util_act = ded.actual_loads.sum() / ded.dedicated_committed_loads.sum()

# The misallocation. A dedicated commitment is made lane by lane, so idle
# capacity on one lane cannot cover overflow on another. Measuring this within
# a lane finds nothing by construction - a lane under its commitment never buys
# spot. It has to be measured across the network in the same week, which is
# where the money actually leaks.
lane_week = df.pivot_table(index=["lane_id", "week_num"], columns="carrier_type",
                           values="actual_loads", aggfunc="sum").fillna(0.0)
commit = df[df.carrier_type == "Dedicated"].set_index(
    ["lane_id", "week_num"])["dedicated_committed_loads"]
lane_week["committed"] = commit
lane_week["unused_dedicated"] = (lane_week["committed"]
                                 - lane_week["Dedicated"]).clip(lower=0)

weekly = lane_week.groupby("week_num").agg(
    unused_committed_loads=("unused_dedicated", "sum"),
    spot_loads=("Spot", "sum"),
    committed_loads=("committed", "sum"),
    dedicated_loads=("Dedicated", "sum"))
weekly["strandable_loads"] = weekly[["unused_committed_loads",
                                     "spot_loads"]].min(axis=1)

# What the overlap costs: every load bought on spot that a stranded dedicated
# tractor could have carried pays the spot premium over dedicated's marginal
# per-mile cost, while the dedicated tractor is paid for regardless.
_avg_dist = df.distance_miles.mean()
_avg_miles_per_load = _avg_dist / (1 - a_empty_pct) if False else _avg_dist / 0.888
_spot_rate = CARRIERS["Spot"]["base_rate"]
_ded_marginal = CARRIERS["Dedicated"]["base_rate"]
strand_premium = (weekly.strandable_loads.sum() * _avg_miles_per_load
                  * (_spot_rate - _ded_marginal))
simultaneous = lane_week[(lane_week["unused_dedicated"] > 0.5)]

# =========================================================================
# Reporting
# =========================================================================
p_cost, a_cost = df.plan_total_cost.sum(), df.actual_total_cost.sum()
p_miles, a_miles = df.plan_total_miles.sum(), df.actual_total_miles.sum()
p_pkgs, a_pkgs = df.plan_packages.sum(), df.actual_packages.sum()
p_loads, a_loads = df.plan_loads.sum(), df.actual_loads.sum()

p_cpm, a_cpm = p_cost / p_miles, a_cost / a_miles
# Fuel-neutral CPM: rerun actuals at the plan's diesel assumption, which
# removes the index movement nobody in the business controls.
a_cost_fuelneutral = (df.actual_linehaul_cost.sum()
                      + (df.actual_total_miles * df.plan_fsc_per_mile).sum()
                      + df.actual_accessorials.sum()
                      + df.actual_fixed_fleet_cost.sum())
a_cpm_fuelneutral = a_cost_fuelneutral / a_miles

p_cpp, a_cpp = p_cost / p_pkgs, a_cost / a_pkgs
p_empty_pct = df.plan_empty_miles.sum() / p_miles
a_empty_pct = df.actual_empty_miles.sum() / a_miles

print("=" * 74)
print("MIDDLE MILE OTR LINEHAUL — H1 2025 PLAN vs ACTUAL")
print("=" * 74)
print(f"  Lanes {N_LANES}   weeks {WEEKS}   loads plan {p_loads:,.0f} "
      f"actual {a_loads:,.0f} ({100 * (a_loads / p_loads - 1):+.1f}%)")
print(f"  Total cost         plan {money(p_cost)}   actual {money(a_cost)}   "
      f"variance {money(a_cost - p_cost)} ({100 * (a_cost / p_cost - 1):+.2f}%)")
print(f"  Total miles        plan {p_miles:,.0f}   actual {a_miles:,.0f} "
      f"({100 * (a_miles / p_miles - 1):+.1f}%)")
print()
print("  THE TWO METRICS DISAGREE")
print(f"    Cost per mile           plan ${p_cpm:.3f}   actual ${a_cpm:.3f}   "
      f"{100 * (a_cpm / p_cpm - 1):+.2f}%")
print(f"    Cost per mile, fuel-neutral       actual ${a_cpm_fuelneutral:.3f}   "
      f"{100 * (a_cpm_fuelneutral / p_cpm - 1):+.2f}%")
print(f"    Cost per package        plan ${p_cpp:.3f}   actual ${a_cpp:.3f}   "
      f"{100 * (a_cpp / p_cpp - 1):+.2f}%")
print()
print("COST BRIDGE — H1")
for k in ("loaded_miles", "empty_miles", "base_rate", "fuel", "mix",
          "accessorials", "fixed_fleet", "interaction"):
    print(f"    {k:16s} {money(br[k]):>12}")
print(f"    {'TOTAL':16s} {money(br['total']):>12}")
print()
print("OPERATING DRIVERS")
print(f"  Empty mile %       plan {100 * p_empty_pct:.1f}%   "
      f"actual {100 * a_empty_pct:.1f}%   ({100 * (a_empty_pct - p_empty_pct):+.1f} pts)")
print(f"  Trailer cube fill  plan {100 * df.plan_cube_util.mean():.1f}%   "
      f"actual {100 * df.actual_cube_util.mean():.1f}%")
print(f"  Packages per load  plan {p_pkgs / p_loads:,.0f}   "
      f"actual {a_pkgs / a_loads:,.0f}")
print(f"  Diesel $/gal       plan ${PLAN_DIESEL_USD_PER_GAL:.2f}   "
      f"actual ${_diesel.mean():.2f}   "
      f"(FSC ${fsc_per_mile(PLAN_DIESEL_USD_PER_GAL):.3f} vs "
      f"${df.actual_fsc_per_mile.mean():.3f}/mi)")
print()
print("CARRIER MIX — share of loads")
mix_tbl = df.groupby("carrier_type").agg(
    plan_loads=("plan_loads", "sum"), act_loads=("actual_loads", "sum"),
    plan_cost=("plan_total_cost", "sum"), act_cost=("actual_total_cost", "sum"))
mix_tbl["plan_share"] = 100 * mix_tbl.plan_loads / mix_tbl.plan_loads.sum()
mix_tbl["act_share"] = 100 * mix_tbl.act_loads / mix_tbl.act_loads.sum()
mix_tbl["cost_var"] = mix_tbl.act_cost - mix_tbl.plan_cost
for c, r in mix_tbl.iterrows():
    print(f"  {c:16s} plan {r.plan_share:5.1f}%  actual {r.act_share:5.1f}%  "
          f"cost variance {money(r.cost_var):>10}")
print()
print("FIXED vs VARIABLE")
fv = df.groupby("cost_behavior").agg(plan=("plan_total_cost", "sum"),
                                     act=("actual_total_cost", "sum"))
for c, r in fv.iterrows():
    print(f"  {c:10s} plan {money(r.plan):>10}   actual {money(r.act):>10}   "
          f"variance {money(r.act - r.plan):>10}")
print(f"  Dedicated fleet utilization  plan {100 * ded_util_plan:.1f}%   "
      f"actual {100 * ded_util_act:.1f}%")
print(f"  Lane-weeks holding unused committed capacity: {len(simultaneous):,} "
      f"of {len(lane_week):,} ({100 * len(simultaneous) / len(lane_week):.0f}%)")
print(f"  Network misallocation, per average week:")
print(f"    unused committed loads {weekly.unused_committed_loads.mean():,.0f}   "
      f"spot loads bought {weekly.spot_loads.mean():,.0f}   "
      f"overlap {weekly.strandable_loads.mean():,.0f}")
print(f"    H1 overlap: {weekly.strandable_loads.sum():,.0f} spot loads that a "
      f"stranded committed tractor could have carried")
print(f"    Premium paid on that overlap: {money(strand_premium)}")
print()
print("CONTROL — FUEL SURCHARGE RECOMPUTE")
print(f"  Formula: (diesel - ${FSC_PEG_USD_PER_GAL:.2f}) / {FSC_ASSUMED_MPG:.1f} mpg")
print(f"  Lane-weeks invoiced above the recomputed surcharge: "
      f"{len(exceptions):,} of {len(df):,} ({100 * len(exceptions) / len(df):.1f}%)")
print(f"  Recoverable overbilling: {money(fsc_recovery)} "
      f"({10000 * fsc_recovery / a_cost:.0f} bps of total spend)")
print(f"  Carriers involved: "
      f"{', '.join(sorted(exceptions.carrier_type.unique()))}")
print()
print("TOP 5 LANES BY UNFAVORABLE COST VARIANCE")
lane_var = df.groupby(["lane_id", "region"]).agg(
    plan=("plan_total_cost", "sum"), act=("actual_total_cost", "sum"),
    miles=("actual_total_miles", "sum")).reset_index()
lane_var["variance"] = lane_var.act - lane_var.plan
for _, r in lane_var.nlargest(5, "variance").iterrows():
    print(f"  {r.lane_id}  {r.region:10s}  variance {money(r.variance):>10}  "
          f"({100 * (r.act / r.plan - 1):+.1f}%)")
print()
print(f"Wrote {len(df):,} lane-week-carrier rows to {OUT_DIR}/linehaul_weekly.csv")
