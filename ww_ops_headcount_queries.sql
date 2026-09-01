-- ================================================================
-- WW Operations — Consolidated Headcount & Employee Expense
-- Central headcount / operating expense FP&A query set
-- ================================================================
-- Tables: ww_ops_headcount               (month x business line x class)
--         ww_ops_source_reconciliation   (HRIS -> payroll -> ledger tie-out)

-- 1. Consolidated headcount roll forward, by month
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
    ROUND(100.0 * (SUM(actual_ending_hc) - SUM(plan_ending_hc))
          / SUM(plan_ending_hc), 2)             AS hc_variance_pct
FROM ww_ops_headcount
GROUP BY month
ORDER BY month;

-- 2. Consolidated employee expense bridge — FOUR effects, not two.
--    A two-way headcount/rate bridge is wrong at a consolidated level: the
--    blended cost per head moves when the mix between lines shifts even if
--    every line lands exactly on its own planned rate. The mix term is the
--    only one that cannot be computed from consolidated totals, which is why
--    the whole query runs at business line x employee class grain.
WITH grain AS (
    SELECT
        business_line,
        employee_class,
        SUM(plan_avg_hc)               AS plan_hc,
        SUM(actual_avg_hc)             AS act_hc,
        SUM(plan_employee_expense)     AS plan_exp,
        SUM(actual_employee_expense)   AS act_exp
    FROM ww_ops_headcount
    GROUP BY business_line, employee_class
),
blend AS (
    SELECT SUM(plan_exp) / SUM(plan_hc) AS plan_blended_rate FROM grain
)
SELECT
    ROUND(SUM((g.act_hc - g.plan_hc) * b.plan_blended_rate), 0)
        AS headcount_effect,
    ROUND(SUM((g.act_hc - g.plan_hc)
              * (g.plan_exp / g.plan_hc - b.plan_blended_rate)), 0)
        AS mix_effect,
    ROUND(SUM(g.plan_hc
              * (g.act_exp / g.act_hc - g.plan_exp / g.plan_hc)), 0)
        AS rate_effect,
    ROUND(SUM((g.act_hc - g.plan_hc)
              * (g.act_exp / g.act_hc - g.plan_exp / g.plan_hc)), 0)
        AS interaction_effect,
    ROUND(SUM(g.act_exp - g.plan_exp), 0)
        AS total_variance
FROM grain g CROSS JOIN blend b;

-- 3. Composition by business line — ending headcount and expense variance.
--    This is the view the consolidated number destroys.
WITH by_line AS (
    SELECT
        business_line,
        SUM(CASE WHEN month = '2025-06' THEN plan_ending_hc   ELSE 0 END) AS plan_end_hc,
        SUM(CASE WHEN month = '2025-06' THEN actual_ending_hc ELSE 0 END) AS act_end_hc,
        SUM(plan_employee_expense)   AS plan_exp,
        SUM(actual_employee_expense) AS act_exp
    FROM ww_ops_headcount
    GROUP BY business_line
)
SELECT
    business_line,
    plan_end_hc,
    act_end_hc,
    ROUND(100.0 * (act_end_hc - plan_end_hc) / plan_end_hc, 2) AS hc_variance_pct,
    ROUND(act_exp - plan_exp, 0)                               AS expense_variance,
    ROUND(100.0 * (act_exp - plan_exp) / plan_exp, 2)          AS expense_variance_pct
FROM by_line
ORDER BY expense_variance_pct DESC;

-- 4. Offsetting-variance test — the control that decides whether the
--    consolidated number can be reported on its own. Run at two levels,
--    because they answer different questions and only one of them fails:
--      business line : do the lines cancel each other out?
--      bridge effect : do the DRIVERS cancel each other out?
--    A ratio near 1.0 means the net is representative. The larger the ratio,
--    the more the headline is an average of things that are not alike.
WITH by_line AS (
    SELECT business_line,
           SUM(actual_employee_expense) - SUM(plan_employee_expense) AS var
    FROM ww_ops_headcount
    GROUP BY business_line
),
grain AS (
    SELECT business_line, employee_class,
           SUM(plan_avg_hc)             AS plan_hc,
           SUM(actual_avg_hc)           AS act_hc,
           SUM(plan_employee_expense)   AS plan_exp,
           SUM(actual_employee_expense) AS act_exp
    FROM ww_ops_headcount
    GROUP BY business_line, employee_class
),
blend AS (SELECT SUM(plan_exp) / SUM(plan_hc) AS r FROM grain),
effects AS (
    SELECT
        SUM((g.act_hc - g.plan_hc) * b.r) AS e1,
        SUM((g.act_hc - g.plan_hc) * (g.plan_exp / g.plan_hc - b.r)) AS e2,
        SUM(g.plan_hc * (g.act_exp / g.act_hc - g.plan_exp / g.plan_hc)) AS e3,
        SUM((g.act_hc - g.plan_hc)
            * (g.act_exp / g.act_hc - g.plan_exp / g.plan_hc)) AS e4,
        SUM(g.act_exp - g.plan_exp) AS net
    FROM grain g CROSS JOIN blend b
)
SELECT 'business line' AS tested_at,
       ROUND((SELECT SUM(ABS(var)) FROM by_line), 0)   AS gross_absolute,
       ROUND((SELECT ABS(SUM(var)) FROM by_line), 0)   AS consolidated_net,
       ROUND((SELECT SUM(ABS(var)) / ABS(SUM(var)) FROM by_line), 2) AS offset_ratio,
       CASE WHEN (SELECT SUM(ABS(var)) FROM by_line)
                 > 1.5 * (SELECT ABS(SUM(var)) FROM by_line)
            THEN 'FLAG - net masks offsetting variances'
            ELSE 'OK - net is representative' END      AS test_result
UNION ALL
SELECT 'bridge effect',
       ROUND(ABS(e1) + ABS(e2) + ABS(e3) + ABS(e4), 0),
       ROUND(ABS(net), 0),
       ROUND((ABS(e1) + ABS(e2) + ABS(e3) + ABS(e4)) / ABS(net), 2),
       CASE WHEN ABS(e1) + ABS(e2) + ABS(e3) + ABS(e4) > 1.5 * ABS(net)
            THEN 'FLAG - net masks offsetting variances'
            ELSE 'OK - net is representative' END
FROM effects;

-- 5. Composition by employee class — hourly and salaried behave nothing
--    alike, and a blended rate misprices both.
SELECT
    employee_class,
    SUM(CASE WHEN month = '2025-06' THEN actual_ending_hc ELSE 0 END) AS ending_hc,
    SUM(actual_starts)                                    AS starts,
    SUM(actual_attrition)                                 AS attrition,
    ROUND(1200.0 * SUM(actual_attrition) / SUM(actual_avg_hc), 1)
                                                          AS annualized_attrition_pct,
    ROUND(SUM(actual_employee_expense) - SUM(plan_employee_expense), 0)
                                                          AS expense_variance,
    ROUND(100.0 * (SUM(actual_employee_expense) - SUM(plan_employee_expense))
          / (SELECT SUM(actual_employee_expense) - SUM(plan_employee_expense)
             FROM ww_ops_headcount), 1)                   AS pct_of_total_variance
FROM ww_ops_headcount
GROUP BY employee_class
ORDER BY expense_variance DESC;

-- 6. Hiring attainment and attrition vs. plan, by business line.
--    Starts attainment is the assumption that actually broke; ending
--    headcount targets were fine, the path to them was not.
SELECT
    business_line,
    SUM(plan_starts)                                          AS authorized_starts,
    SUM(actual_starts)                                        AS actual_starts,
    ROUND(100.0 * SUM(actual_starts) / SUM(plan_starts), 1)   AS starts_attainment_pct,
    ROUND(1200.0 * SUM(plan_attrition)   / SUM(plan_avg_hc), 1)
                                                              AS plan_annualized_attrition_pct,
    ROUND(1200.0 * SUM(actual_attrition) / SUM(actual_avg_hc), 1)
                                                              AS actual_annualized_attrition_pct,
    SUM(actual_starts) - SUM(actual_attrition)                AS net_adds
FROM ww_ops_headcount
GROUP BY business_line
ORDER BY starts_attainment_pct;

-- 7. What is actually driving the rate effect — market wage movement, or
--    overtime the headcount gap itself created? rate_no_ot is the
--    counterfactual cost per head with the overtime uplift stripped out.
WITH grain AS (
    SELECT
        business_line,
        employee_class,
        SUM(plan_avg_hc)             AS plan_hc,
        SUM(actual_avg_hc)           AS act_hc,
        SUM(plan_employee_expense)   AS plan_exp,
        SUM(actual_employee_expense) AS act_exp,
        SUM(rate_no_ot * actual_avg_hc) / SUM(actual_avg_hc) AS act_rate_no_ot
    FROM ww_ops_headcount
    GROUP BY business_line, employee_class
)
SELECT
    ROUND(SUM(plan_hc * (act_exp / act_hc - plan_exp / plan_hc)), 0)
        AS rate_effect_total,
    ROUND(SUM(plan_hc * (act_rate_no_ot - plan_exp / plan_hc)), 0)
        AS rate_effect_market_drift,
    ROUND(SUM(plan_hc * (act_exp / act_hc - act_rate_no_ot)), 0)
        AS rate_effect_overtime,
    ROUND(100.0 * SUM(plan_hc * (act_exp / act_hc - act_rate_no_ot))
          / SUM(plan_hc * (act_exp / act_hc - plan_exp / plan_hc)), 1)
        AS overtime_share_of_rate_effect_pct
FROM grain;

-- 8. Workforce productivity — units handled per head. The control that keeps
--    a favorable headcount variance honest: understaffing is only good news
--    if the work still got done.
SELECT
    business_line,
    ROUND(SUM(plan_units)   / SUM(plan_avg_hc), 0)   AS plan_units_per_head,
    ROUND(SUM(actual_units) / SUM(actual_avg_hc), 0) AS actual_units_per_head,
    ROUND(100.0 * ((SUM(actual_units) / SUM(actual_avg_hc))
                   / (SUM(plan_units) / SUM(plan_avg_hc)) - 1), 1)
                                                     AS productivity_variance_pct
FROM ww_ops_headcount
GROUP BY business_line
ORDER BY productivity_variance_pct DESC;

-- 9. Source-system tie-out — HRIS active heads to payroll paid heads to
--    ledger FTE, with the reconciling items named. Run monthly as a control:
--    the residual either clears the stated tolerance or gets investigated.
SELECT
    line_item,
    heads,
    CASE WHEN subtotal THEN 'SUBTOTAL' ELSE '' END AS row_type,
    note
FROM ww_ops_source_reconciliation;
