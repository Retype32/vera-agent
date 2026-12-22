//! A table whose heading is printed again over every block: one block per year, per site,
//! per run of a trial.
//!
//! Each block has a name, in the corner of its heading or on the line above it. Without the
//! name its rows cannot be told from the same rows of the next block; read as tables of
//! their own, the blocks cannot be compared. They are one table with a column that says
//! which block a row is in, provided the headings are the same and the rows are too. A
//! heading repeated on a new page has no name that differs, and is only skipped.

use std::collections::HashSet;

use crate::grid::{Cell, Grid};
use crate::layout::{filled, header_text, is_year, kind_of, split_key_value, Kind};

pub(crate) struct Blocks {
    /// What the names are names of: the key they share ("Mill: Upper"), "Year", or "Section".
    pub header: String,
    /// The first grid row each block's heading or name takes, with the name. The first is the table's own.
    starts: Vec<(usize, String)>,
    /// Grid rows below the first heading that hold no data: headings and names.
    skip: HashSet<usize>,
    /// The grid column whose heading is the block's name and no heading at all.
    pub corner: Option<usize>,
}

impl Blocks {
    pub fn skips(&self, row: usize) -> bool {
        self.skip.contains(&row)
    }

    pub fn name_at(&self, row: usize) -> &str {
        self.starts.iter().rev().find(|(start, _)| *start <= row).map_or("", |(_, name)| name)
    }
}

/// The one cell, left of all that agree, in which row `r` differs from heading row `head`:
/// `Some(None)` when they are the same, `None` when row `r` is another row.
fn same_but_corner(grid: &Grid, head: usize, r: usize) -> Option<Option<usize>> {
    let (a, b) = (&grid.rows[head], &grid.rows[r]);
    let differ: Vec<usize> =
        (0..a.len()).filter(|&c| !header_text(&a[c]).eq_ignore_ascii_case(&header_text(&b[c]))).collect();
    let agree: Vec<usize> = filled(a).into_iter().filter(|c| !differ.contains(c)).collect();
    match (&differ[..], agree.first()) {
        ([], Some(_)) => Some(None),
        ([c], Some(first)) if c < first && agree.len() >= 2 && !a[*c].is_empty() && !b[*c].is_empty() => Some(Some(*c)),
        _ => None,
    }
}

/// The line of words right above `row`, or above one blank row.
fn line_above(grid: &Grid, row: usize) -> Option<usize> {
    let at = (row.saturating_sub(2)..row).rev().find(|&r| !filled(&grid.rows[r]).is_empty())?;
    matches!(filled(&grid.rows[at])[..], [c] if kind_of(&grid.rows[at][c]) == Some(Kind::Text)).then_some(at)
}

/// Names of the rows from `from` up to `to`: the first filled cell of each row with more than one.
fn row_names(grid: &Grid, from: usize, to: usize) -> Vec<String> {
    let rows = grid.rows[from..to].iter().filter(|r| filled(r).len() >= 2);
    rows.map(|r| header_text(&r[filled(r)[0]]).to_lowercase()).collect()
}

/// The blocks of the table whose heading takes rows `top` to `bottom`, if it has named blocks.
pub(crate) fn find(grid: &Grid, top: usize, bottom: usize) -> Option<Blocks> {
    let height = bottom - top + 1;
    if filled(&grid.rows[bottom]).len() < 2 {
        return None;
    }
    // Where the heading begins again, and the row and column of the cell that differs.
    let mut tops: Vec<usize> = vec![top];
    let mut corner: Option<(usize, usize)> = None;
    for r in bottom + 1..(grid.rows.len() + 1).saturating_sub(height) {
        let Some(cells) = (0..height).map(|k| same_but_corner(grid, top + k, r + k)).collect::<Option<Vec<_>>>() else {
            continue;
        };
        let mut found = cells.iter().enumerate().filter_map(|(k, c)| c.map(|c| (k, c)));
        let here = found.next();
        if found.next().is_some() || (here.is_some() && corner.is_some() && here != corner) {
            return None;
        }
        corner = corner.or(here);
        tops.push(r);
    }
    if tops.len() < 2 {
        return None;
    }
    let lines: Vec<Option<usize>> = tops.iter().map(|&t| line_above(grid, t)).collect();
    let names: Vec<String> = match corner {
        Some((k, c)) => tops.iter().map(|&t| header_text(&grid.rows[t + k][c])).collect(),
        None => lines.iter().map(|l| l.map(|r| header_text(&grid.rows[r][filled(&grid.rows[r])[0]]))).collect::<Option<_>>()?,
    };
    let different: HashSet<String> = names.iter().map(|n| n.to_lowercase()).collect();
    if different.len() < names.len() {
        return None;
    }
    let pairs: Option<Vec<(String, String)>> = names.iter().map(|n| split_key_value(n)).collect();
    let keyed = pairs.filter(|p| p.iter().all(|(key, _)| *key == p[0].0));
    // The same rows again show that these are blocks of one table and not tables about other things.
    let first: HashSet<String> = row_names(grid, bottom + 1, tops[1]).into_iter().collect();
    let later = row_names(grid, tops[1] + height, grid.rows.len());
    let shared = later.iter().filter(|n| first.contains(*n)).count();
    if keyed.is_none() && (shared < 2 || shared * 2 < later.len()) {
        return None;
    }

    let mut skip: HashSet<usize> = tops[1..].iter().flat_map(|&t| t..t + height).collect();
    if corner.is_none() {
        skip.extend(lines[1..].iter().flatten());
    }
    let years = names.iter().all(|n| is_year(&Cell::Text(n.clone())));
    let (header, names) = match keyed {
        Some(pairs) => (pairs[0].0.clone(), pairs.into_iter().map(|(_, value)| value).collect()),
        None if years => ("Year".to_string(), names),
        None => ("Section".to_string(), names),
    };
    Some(Blocks { header, starts: tops.into_iter().zip(names).collect(), skip, corner: corner.map(|(_, c)| c) })
}
