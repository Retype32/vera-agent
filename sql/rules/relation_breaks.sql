-- Rows where a column that is computed from others on nearly every row is not.
-- {{total}} should equal the sum of {{parts}}; these rows are the exceptions.
SELECT
    _row,
    {{total}} AS printed,
    coalesce(list_sum([{{parts}}]), 0) AS computed,
    coalesce({{total}}, 0) - coalesce(list_sum([{{parts}}]), 0) AS off_by
FROM {{table}}
WHERE coalesce({{total}}, 0) <> coalesce(list_sum([{{parts}}]), 0)
ORDER BY abs(coalesce({{total}}, 0) - coalesce(list_sum([{{parts}}]), 0)) DESC, _row
LIMIT $limit
