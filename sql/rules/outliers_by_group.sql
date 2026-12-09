-- Amounts far from what is usual for their own group (a store's usual deposit, a
-- cashier's usual count), by the same robust z-score as outliers.sql. Groups with fewer
-- than $min_group rows have no "usual" and are left out.
WITH centre AS (
    SELECT {{group}} AS g, median({{col}}) AS med, count(*) AS n
    FROM {{table}}
    WHERE {{col}} IS NOT NULL AND {{group}} IS NOT NULL
    GROUP BY {{group}}
    HAVING count(*) >= $min_group
),
spread AS (
    SELECT c.g, median(abs(t.{{col}} - c.med)) AS mad
    FROM {{table}} t JOIN centre c ON t.{{group}} = c.g
    WHERE t.{{col}} IS NOT NULL
    GROUP BY c.g
)
SELECT
    t._row,
    t.{{group}} AS grp,
    t.{{col}} AS value,
    c.med AS usual,
    round(0.6745 * (t.{{col}} - c.med) / s.mad, 1) AS score
FROM {{table}} t
JOIN centre c ON t.{{group}} = c.g
JOIN spread s ON s.g = c.g
WHERE s.mad > 0 AND abs(0.6745 * (t.{{col}} - c.med) / s.mad) > $threshold
ORDER BY abs(0.6745 * (t.{{col}} - c.med) / s.mad) DESC, t._row
LIMIT $limit
