-- How strictly does {{a}} determine {{b}}? Of the values of {{a}} that appear on more
-- than one row, how many always appear with the same {{b}}.
SELECT
    count(*) AS repeating,
    count(*) FILTER (WHERE partners = 1) AS single
FROM (
    SELECT count(DISTINCT {{b}}) AS partners
    FROM {{table}}
    WHERE {{a}} IS NOT NULL AND {{b}} IS NOT NULL
    GROUP BY {{a}}
    HAVING count(*) > 1
)
