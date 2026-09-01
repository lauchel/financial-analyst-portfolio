-- ================================================================
-- Middle Mile OTR Linehaul — transportation finance query set
-- ================================================================
-- Table: linehaul_weekly (lane x week x carrier_type, plan vs actual)
--        lane_roster    (lane attributes and dedicated commitments)

-- 1. Weekly cost, and the two unit metrics that disagree.
--    Cost per mile is the number the network watches. Cost per package is the
--    number the business pays. When they move apart, the gap IS the finding.
SELECT
    week_num,
    week_start,
    SUM(plan_total_cost)                                     AS plan_cost,
    SUM(actual_total_cost)                                   AS actual_cost,
    ROUND(SUM(plan_total_cost)   / SUM(plan_total_miles), 4) AS plan_cost_per_mile,
    ROUND(SUM(actual_total_cost) / SUM(actual_total_miles), 4) AS actual_cost_per_mile,
    ROUND(SUM(plan_total_cost)   / SUM(plan_packages), 4)    AS plan_cost_per_package,
    ROUND(SUM(actual_total_cost) / SUM(actual_packages), 4)  AS actual_cost_per_package,
    ROUND(100.0 * ((SUM(actual_total_cost) / SUM(actual_total_miles))
                 / (SUM(plan_total_cost)   / SUM(plan_total_miles)) - 1), 2)
                                                             AS cpm_vs_plan_pct,
    ROUND(100.0 * ((SUM(actual_total_cost) / SUM(actual_packages))
                 / (SUM(plan_total_cost)   / SUM(plan_packages)) - 1), 2)
                                                             AS cpp_vs_plan_pct
FROM linehaul_weekly
GROUP BY week_num, week_start
ORDER BY week_num;

-- 2. Fuel-neutral cost per mile.
--    The fuel surcharge is a formula on a public diesel index. Leaving it in
--    the rate means a diesel move reads as a rate result and gets discussed as
--    if someone negotiated it. Restating actual miles at the PLAN surcharge
--    strips the index out and leaves the part the team actually controls.
SELECT
    ROUND(SUM(plan_total_cost) / SUM(plan_total_miles), 4)      AS plan_cpm,
    ROUND(SUM(actual_total_cost) / SUM(actual_total_miles), 4)  AS actual_cpm,
    ROUND((SUM(actual_linehaul_cost)
           + SUM(actual_total_miles * plan_fsc_per_mile)
           + SUM(actual_accessorials)
           + SUM(actual_fixed_fleet_cost)) / SUM(actual_total_miles), 4)
                                                                AS actual_cpm_fuel_neutral,
    ROUND(AVG(plan_fsc_per_mile), 4)                            AS plan_fsc_per_mile,
    ROUND(AVG(actual_fsc_per_mile), 4)                          AS actual_fsc_per_mile,
    ROUND(AVG(diesel_price_usd_gal), 3)                         AS avg_diesel_price
FROM linehaul_weekly;

-- 3. Miles are not all demand. Loaded miles move with volume; empty miles move
--    with how well the network is balanced. Merging them lets a deadhead
--    problem read as growth.
SELECT
    region,
    lane_type,
    SUM(plan_loaded_miles)   AS plan_loaded_miles,
    SUM(actual_loaded_miles) AS actual_loaded_miles,
    SUM(plan_empty_miles)    AS plan_empty_miles,
    SUM(actual_empty_miles)  AS actual_empty_miles,
    ROUND(100.0 * SUM(plan_empty_miles)   / SUM(plan_total_miles), 2)   AS plan_empty_pct,
    ROUND(100.0 * SUM(actual_empty_miles) / SUM(actual_total_miles), 2) AS actual_empty_pct,
    -- empty miles are billed at the same all-in rate as loaded miles
    ROUND((SUM(actual_empty_miles) - SUM(plan_empty_miles))
          * (SUM(plan_linehaul_cost) + SUM(plan_fuel_cost)) / SUM(plan_total_miles), 0)
                                                                        AS excess_empty_mile_cost
FROM linehaul_weekly
GROUP BY region, lane_type
ORDER BY actual_empty_pct DESC;

-- 4. Carrier mix and true cost per mile by carrier type.
--    Dedicated looks expensive on paper and is the cheapest per mile once the
--    fixed commitment is spread over the miles it actually carries. Spot is
--    the reverse. The mix, not the rates, is where the money moves.
SELECT
    carrier_type,
    cost_behavior,
    ROUND(SUM(plan_loads), 0)                                   AS plan_loads,
    ROUND(SUM(actual_loads), 0)                                 AS actual_loads,
    ROUND(100.0 * SUM(plan_loads)
          / (SELECT SUM(plan_loads) FROM linehaul_weekly), 1)   AS plan_share_pct,
    ROUND(100.0 * SUM(actual_loads)
          / (SELECT SUM(actual_loads) FROM linehaul_weekly), 1) AS actual_share_pct,
    ROUND(SUM(plan_total_cost)   / SUM(plan_total_miles), 3)    AS plan_all_in_cpm,
    ROUND(SUM(actual_total_cost) / SUM(actual_total_miles), 3)  AS actual_all_in_cpm,
    ROUND(SUM(actual_total_cost) - SUM(plan_total_cost), 0)     AS cost_variance
FROM linehaul_weekly
GROUP BY carrier_type, cost_behavior
ORDER BY actual_all_in_cpm;

-- 5. Fixed versus variable. A dedicated commitment does not flex with volume -
--    that is what makes it fixed - so every incremental load above the
--    commitment is priced at the variable rate, not the blended average.
SELECT
    cost_behavior,
    ROUND(SUM(plan_total_cost), 0)                          AS plan_cost,
    ROUND(SUM(actual_total_cost), 0)                        AS actual_cost,
    ROUND(SUM(actual_total_cost) - SUM(plan_total_cost), 0) AS variance,
    ROUND(100.0 * (SUM(actual_total_cost) / SUM(plan_total_cost) - 1), 2)
                                                            AS variance_pct
FROM linehaul_weekly
GROUP BY cost_behavior;

-- 6. The misallocation. Dedicated capacity is committed lane by lane, so idle
--    tractors on one lane cannot cover overflow on another. Measured WITHIN a
--    lane this finds nothing by construction - a lane under its commitment
--    never buys spot. It only appears across the network in the same week.
WITH lane_week AS (
    SELECT
        week_num,
        lane_id,
        MAX(dedicated_committed_loads)                                    AS committed,
        SUM(CASE WHEN carrier_type = 'Dedicated' THEN actual_loads END)   AS dedicated_used,
        SUM(CASE WHEN carrier_type = 'Spot'      THEN actual_loads END)   AS spot_bought
    FROM linehaul_weekly
    GROUP BY week_num, lane_id
)
SELECT
    week_num,
    ROUND(SUM(MAX(committed - dedicated_used, 0)), 1) AS unused_committed_loads,
    ROUND(SUM(spot_bought), 1)                        AS spot_loads_bought,
    ROUND(MIN(SUM(MAX(committed - dedicated_used, 0)), SUM(spot_bought)), 1)
                                                      AS strandable_overlap
FROM lane_week
GROUP BY week_num
ORDER BY week_num;

-- 7. CONTROL — fuel surcharge recompute.
--    The contract defines the surcharge as a formula on a published index, so
--    every invoice line can be recalculated and compared to what was billed.
--    This is the control that recovers cash rather than merely explaining it.
SELECT
    carrier_type,
    COUNT(*)                                                       AS lane_weeks_billed,
    SUM(CASE WHEN invoiced_fsc_per_mile > actual_fsc_per_mile + 0.0001
             THEN 1 ELSE 0 END)                                    AS exception_count,
    ROUND(100.0 * SUM(CASE WHEN invoiced_fsc_per_mile > actual_fsc_per_mile + 0.0001
                           THEN 1 ELSE 0 END) / COUNT(*), 1)       AS exception_rate_pct,
    ROUND(SUM(CASE WHEN invoiced_fsc_per_mile > actual_fsc_per_mile + 0.0001
                   THEN (invoiced_fsc_per_mile - actual_fsc_per_mile)
                        * actual_total_miles ELSE 0 END), 2)       AS recoverable_usd
FROM linehaul_weekly
GROUP BY carrier_type
ORDER BY recoverable_usd DESC;

-- 8. Lane-level action list: worst cost variances, with the spot exposure that
--    usually explains them. This is the list that goes to the carrier managers.
WITH lane AS (
    SELECT
        lane_id,
        region,
        lane_type,
        SUM(plan_total_cost)                                            AS plan_cost,
        SUM(actual_total_cost)                                          AS actual_cost,
        SUM(actual_loads)                                               AS actual_loads,
        SUM(CASE WHEN carrier_type = 'Spot' THEN actual_loads ELSE 0 END) AS spot_loads
    FROM linehaul_weekly
    GROUP BY lane_id, region, lane_type
)
SELECT
    lane_id,
    region,
    lane_type,
    ROUND(actual_cost - plan_cost, 0)                    AS cost_variance,
    ROUND(100.0 * (actual_cost / plan_cost - 1), 1)      AS variance_pct,
    ROUND(100.0 * spot_loads / actual_loads, 1)          AS spot_share_pct
FROM lane
ORDER BY cost_variance DESC
LIMIT 10;

-- 9. Trailer utilisation - the other half of why cost per package moved.
--    Cube fill is what converts a load into packages. Running more loads at a
--    lower fill moves more air and fewer boxes for the same money.
SELECT
    week_num,
    ROUND(AVG(plan_cube_util), 4)                        AS plan_cube_util,
    ROUND(AVG(actual_cube_util), 4)                      AS actual_cube_util,
    ROUND(SUM(plan_packages)   / SUM(plan_loads), 0)     AS plan_packages_per_load,
    ROUND(SUM(actual_packages) / SUM(actual_loads), 0)   AS actual_packages_per_load,
    ROUND(SUM(actual_total_miles) / SUM(actual_packages), 4) AS actual_miles_per_package,
    ROUND(SUM(plan_total_miles)   / SUM(plan_packages), 4)   AS plan_miles_per_package
FROM linehaul_weekly
GROUP BY week_num
ORDER BY week_num;
