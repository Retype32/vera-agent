//! Rows of headings that do not look like one: numbered columns, spans of numbers, and a
//! single heading beside a blank corner.
//!
//! `layout` finds a header by its words. These rows have few words or only one, so each kind
//! has a narrow rule of its own: a row of data taken for headings would be lost from the table.

use crate::grid::{Cell, Grid};
use crate::values::{read_cell, Reading};

fn whole(cell: &Cell) -> Option<i64> {
    match read_cell(cell) {
        Reading::Num { value, integral: true } => Some(value as i64),
        _ => None,
    }
}

/// "Taster | Table | 1 | 2 | 3 | 4": names first, then columns counted from 0 or 1,
/// and perhaps a name again at the end ("Total").
pub fn numbered(row: &[Cell]) -> bool {
    let filled: Vec<&Cell> = row.iter().filter(|c| !c.is_empty()).collect();
    let names = filled.iter().take_while(|c| matches!(read_cell(c), Reading::Text(_))).count();
    let after = filled.iter().rev().take_while(|c| matches!(read_cell(c), Reading::Text(_))).count();
    if names + after >= filled.len() {
        return false;
    }
    let counted: Vec<Option<i64>> = filled[names..filled.len() - after].iter().map(|c| whole(c)).collect();
    names >= 1
        && counted.len() >= 4
        && matches!(counted[0], Some(0 | 1))
        && counted.windows(2).all(|w| matches!((w[0], w[1]), (Some(a), Some(b)) if b == a + 1))
}

/// "4–8" or "16-20": a span of whole numbers, as ages and sizes are grouped. An interval
/// around an estimate ("0.52–2.36") is no span.
pub fn is_span(text: &str) -> bool {
    let Some((from, to)) = text.split_once(['–', '-', '—']) else { return false };
    let number = |t: &str| t.trim().parse::<u32>().ok();
    matches!((number(from), number(to)), (Some(a), Some(b)) if a < b)
}

/// Rows with one heading, not in the first column, over at least two rows of a label and a
/// number. Used only where no other row of headings was found.
pub fn lone(grid: &Grid) -> Vec<usize> {
    let rows = &grid.rows;
    (0..rows.len())
        .filter(|&r| {
            let filled: Vec<usize> = (0..rows[r].len()).filter(|&c| !rows[r][c].is_empty()).collect();
            let [at] = filled[..] else { return false };
            let labelled = |row: &Vec<Cell>| {
                matches!(read_cell(&row[at]), Reading::Num { .. }) && row[..at].iter().any(|c| !c.is_empty())
            };
            at > 0
                && matches!(read_cell(&rows[r][at]), Reading::Text(_))
                && rows.len() > r + 2
                && rows[r + 1..=r + 2].iter().all(labelled)
        })
        .collect()
}
