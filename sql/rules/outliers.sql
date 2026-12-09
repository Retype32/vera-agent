-- Amounts far from what is usual for the column. Distance is measured from the median
-- in units of the median absolute deviation (a robust z-score), so that the unusual
-- values themselves do not hide each other the way they do with a mean.
WITH centre AS (
    SELECT median({{col}}) AS med FROM {{table}} WHERE {{col}} IS NOT NULL
),
spread AS (
    SELECT median(abs({{col}} - med)) AS mad FROM {{table}}, centre WHERE {{col}} IS NOT NULL
)
SELECT
    _row,
    {{col}} AS value,
    med AS usual,
    round(0.6745 * ({{col}} - med) / mad, 1) AS score
FROM {{table}}, centre, spread
WHERE mad > 0 AND abs(0.6745 * ({{col}} - med) / mad) > $threshold
ORDER BY abs(0.6745 * ({{col}} - med) / mad) DESC, _row
LIMIT $limit
