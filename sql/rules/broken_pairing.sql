-- Values of {{a}} that go with more than one {{b}}, in a report where a value of {{a}}
-- nearly always goes with exactly one. A wallet used by two cashiers; an account under
-- two names; a seal at two locations.
SELECT
    CAST({{a}} AS VARCHAR) AS value,
    count(DISTINCT {{b}}) AS partners,
    list(DISTINCT CAST({{b}} AS VARCHAR) ORDER BY CAST({{b}} AS VARCHAR)) AS seen_with,
    list(_row ORDER BY _row) AS rows
FROM {{table}}
WHERE {{a}} IS NOT NULL AND {{b}} IS NOT NULL
GROUP BY {{a}}
HAVING count(DISTINCT {{b}}) > 1
ORDER BY partners DESC, value
LIMIT $limit
