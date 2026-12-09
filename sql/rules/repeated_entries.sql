-- Rows that differ only in their own identifier (a reference, a seal, a slip number) and
-- are otherwise the same: same place, same person, same amounts. Often legitimate, and
-- the usual shape of an entry made twice under two references.
SELECT list(_row ORDER BY _row) AS rows, count(*) AS copies
FROM {{table}}
GROUP BY {{columns}}
HAVING count(*) > 1
ORDER BY copies DESC, min(_row)
LIMIT $limit
