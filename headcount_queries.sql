-- ============================================================
-- Hub Delivery Finance — Headcount Roll Forward & Employee Cost
-- ============================================================
-- Tables: headcount_rollforward (month x function, plan vs actual)
--         open_requisitions     (reqs unfilled at period end)
--         hub_delivery_weekly   (package volume, from the cost model)

-- 1. Network headcount roll forward, by month
--    Beginning + Starts - Attrition = Ending
SELECT
    month,
    SUM(plan_beginning_hc)   AS plan_beginning_hc,
    SUM(plan_starts)         AS plan_starts,
    SUM(plan_attrition)      AS plan_attrition,
    SUM(plan_ending_hc)      AS plan_ending_hc,
    SUM(actual_beginning_hc) AS actual_beginning_hc,
    SUM(actual_starts)       AS actual_starts,
    SUM(actual_attrition)    AS actual_attrition,
    SUM(actual_ending_hc)    AS actual_ending_hc,
    SUM(actual_ending_hc) - SUM(plan_ending_hc) AS hc_variance,
    SUM(open_reqs_ending)    AS open_reqs
FROM headcount_rollforward
GROUP BY month
ORDER BY month;

-- 2. Employee cost bridge — the same decomposition used for package cost,
--    applied to labor. Cost = Headcount x Cost per head, so:
--      Headcount Effect = (Actual HC   - Plan HC)   * Plan cost/head
--      Rate Effect      = (Actual rate - Plan rate) * Plan HC
--      Interaction      = (Actual HC   - Plan HC)   * (Actual rate - Plan rate)
WITH monthly AS (
    SELECT
        month,
        SUM(plan_avg_hc)           AS plan_hc,
        SUM(actual_avg_hc)         AS actual_hc,
        SUM(plan_employee_cost)    AS plan_cost,
        SUM(actual_employee_cost)  AS actual_cost
    FROM headcount_rollforward
    GROUP BY month
)
SELECT
    month,
    ROUND(plan_hc, 1)                                              AS plan_hc,
    ROUND(actual_hc, 1)                                            AS actual_hc,
    ROUND(plan_cost / plan_hc, 0)                                  AS plan_cost_per_head,
    ROUND(actual_cost / actual_hc, 0)                              AS actual_cost_per_head,
    ROUND((actual_hc - plan_hc) * (plan_cost / plan_hc), 0)         AS headcount_effect,
    ROUND((actual_cost / actual_hc - plan_cost / plan_hc) * plan_hc, 0)
                                                                   AS rate_effect,
    ROUND((actual_hc - plan_hc)
          * (actual_cost / actual_hc - plan_cost / plan_hc), 0)     AS interaction_effect,
    ROUND(actual_cost - plan_cost, 0)                              AS total_variance
FROM monthly
ORDER BY month;

-- 3. The hiring treadmill — gross starts vs. net adds, by function.
--    A function can hire aggressively all half and still finish flat if
--    attrition is eating the starts. Net adds, not starts, close the plan gap.
SELECT
    function,
    SUM(actual_starts)                          AS gross_starts,
    SUM(actual_attrition)                       AS separations,
    SUM(actual_starts) - SUM(actual_attrition)  AS net_adds,
    ROUND(1.0 * SUM(actual_starts)
          / NULLIF(SUM(actual_starts) - SUM(actual_attrition), 0), 2)
                                                AS hires_per_net_add,
    ROUND(200.0 * SUM(actual_attrition) / AVG(actual_avg_hc), 1)
                                                AS annualized_attrition_pct
FROM headcount_rollforward
GROUP BY function
ORDER BY net_adds DESC;

-- 4. Plan attainment by function — where the headcount gap actually sits
SELECT
    function,
    MAX(CASE WHEN month = '2025-06' THEN plan_ending_hc   END) AS plan_ending_hc,
    MAX(CASE WHEN month = '2025-06' THEN actual_ending_hc END) AS actual_ending_hc,
    MAX(CASE WHEN month = '2025-06' THEN actual_ending_hc END)
      - MAX(CASE WHEN month = '2025-06' THEN plan_ending_hc END) AS hc_variance,
    SUM(actual_employee_cost) - SUM(plan_employee_cost)         AS cost_variance,
    MAX(CASE WHEN month = '2025-06' THEN open_reqs_ending END)  AS open_reqs
FROM headcount_rollforward
GROUP BY function
ORDER BY hc_variance;

-- 5. Open requisition run-rate exposure — the cost the org has already
--    committed to but is not yet paying. This is what turns a favorable
--    in-period labor variance into next year's run-rate problem.
SELECT
    function,
    COUNT(*)                        AS open_reqs,
    ROUND(AVG(months_open), 1)      AS avg_months_open,
    SUM(planned_monthly_cost)       AS monthly_run_rate_step_up,
    SUM(annualized_cost)            AS annualized_exposure
FROM open_requisitions
WHERE status = 'Open'
GROUP BY function
ORDER BY annualized_exposure DESC;

-- 6. Productivity & cost to serve — headcount only means something per unit
--    of work delivered. Joins the labor line to the package volume model.
WITH pkg AS (
    SELECT
        SUBSTR(week_start, 1, 7)  AS month,
        SUM(plan_packages)        AS plan_packages,
        SUM(actual_packages)      AS actual_packages,
        SUM(plan_cost)            AS plan_partner_cost,
        SUM(actual_cost)          AS actual_partner_cost
    FROM hub_delivery_weekly
    GROUP BY 1
),
lab AS (
    SELECT
        month,
        SUM(plan_avg_hc)          AS plan_hc,
        SUM(actual_avg_hc)        AS actual_hc,
        SUM(plan_employee_cost)   AS plan_employee_cost,
        SUM(actual_employee_cost) AS actual_employee_cost
    FROM headcount_rollforward
    GROUP BY month
)
SELECT
    p.month,
    ROUND(l.actual_hc, 1)                                        AS actual_hc,
    ROUND(p.plan_packages   / l.plan_hc, 0)                      AS plan_pkgs_per_head,
    ROUND(p.actual_packages / l.actual_hc, 0)                    AS actual_pkgs_per_head,
    ROUND(l.actual_employee_cost / p.actual_packages, 3)         AS labor_per_pkg,
    ROUND(p.actual_partner_cost  / p.actual_packages, 3)         AS partner_cost_per_pkg,
    ROUND((p.actual_partner_cost + l.actual_employee_cost)
          / p.actual_packages, 3)                                AS total_cost_to_serve,
    ROUND(100.0 * l.actual_employee_cost
          / (p.actual_partner_cost + l.actual_employee_cost), 1) AS labor_pct_of_total
FROM pkg p
JOIN lab l ON p.month = l.month
ORDER BY p.month;
