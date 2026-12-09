-- Rows that are the same in every column. The same entry may have been keyed, scanned
-- or exported twice.
SELECT list(_row ORDER BY _row) AS rows, count(*) AS copies
FROM {{table}}
GROUP BY {{columns}}
HAVING count(*) > 1
ORDER BY copies DESC, min(_row)
LIMIT $limit
