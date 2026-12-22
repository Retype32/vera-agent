//! A table printed in blocks, one under the other: the same rows for men and for women,
//! for each region, for each year.
//!
//! A block often prints its own total, and a total is also what ends most tables: under it
//! stand notes, or a recap that would count everything twice. This module tells the two
//! apart. The table goes on only when the rows after a total are more of the same rows and
//! something says which block they are in; without that, two rows with one name could not
//! be told apart, and leaving the second out is safer than adding it to the first.

use std::collections::{HashMap, HashSet};

use crate::grid::Cell;
use crate::layout::{filled, header_text, is_placeholder, kind_of, total_label, Kind, RowKind};

/// A row that is not blank, with its place in the grid.
pub(crate) type Line<'a> = (usize, &'a Vec<Cell>);

fn figures(row: &[Cell]) -> usize {
    row.iter().filter(|c| kind_of(c) == Some(Kind::Num)).count()
}

fn figures_text(row: &[Cell]) -> String {
    let cells: Vec<String> = row.iter().filter(|c| kind_of(c) == Some(Kind::Num)).map(header_text).collect();
    cells.join("|")
}

/// The words of a row, which name it.
fn label(row: &[Cell]) -> String {
    let words: Vec<String> = row
        .iter()
        .filter(|c| kind_of(c) == Some(Kind::Text) && !is_placeholder(c))
        .map(|c| header_text(c).to_lowercase())
        .collect();
    words.join(" ")
}

/// A line of words alone, such as the name of a block.
fn is_title(row: &[Cell]) -> bool {
    matches!(filled(row)[..], [only] if kind_of(&row[only]) == Some(Kind::Text))
}

/// A row with a name and at least half as many figures as the total has.
fn is_full(row: &[Cell], total: &[Cell]) -> bool {
    figures(row) * 2 >= figures(total).max(1) && figures(row) > 0 && !label(row).is_empty()
}

/// Is the total at `at` printed above the rows it is the total of?
fn opens(body: &[Line], at: usize) -> bool {
    let (row, total) = body[at];
    let apart = at == 0 || body[at - 1].0 + 1 < row || is_title(body[at - 1].1);
    apart && body.get(at + 1).is_some_and(|(next, cells)| *next == row + 1 && is_full(cells, total))
}

/// Do the rows after the total at `at` belong to the same table, as another block of it?
/// `named` says whether the first block has a line with its name above it.
pub(crate) fn go_on(body: &[Line], at: usize, named: bool) -> bool {
    let total = body[at].1;
    let first_after = if opens(body, at) { at } else { at + 1 };
    let full = |lines: &[Line]| -> Vec<(String, String)> {
        lines.iter().filter(|(_, r)| is_full(r, total)).map(|(_, r)| (label(r), figures_text(r))).collect()
    };
    let (before, after) = (full(&body[..at]), full(&body[at + 1..]));
    let known: HashMap<&str, &str> = before.iter().map(|(l, c)| (l.as_str(), c.as_str())).collect();
    let again: Vec<&(String, String)> = after.iter().filter(|(l, _)| known.contains_key(l.as_str())).collect();
    // The same rows with the same figures are a recap.
    if after.len() < 2 || (!again.is_empty() && again.iter().all(|(l, c)| known[l.as_str()] == c)) {
        return false;
    }
    let shared = again.len() >= 2 && again.len() * 2 >= after.len();
    let same_total = after.iter().any(|(l, _)| *l == label(total));
    // The line that opens the block: its name, or its first row.
    let above = if first_after == at { at.checked_sub(1) } else { Some(at + 1) };
    if above.is_some_and(|i| is_title(body[i].1)) {
        return named && (shared || same_total);
    }
    // Blocks named down the side: the first cell is filled where a block begins and nowhere else.
    let begins = |i: usize| {
        let side = filled(body[i].1).first().copied();
        side.is_some_and(|c| {
            kind_of(&body[i].1[c]) == Some(Kind::Text) && total[c].is_empty() && body.get(i + 1).is_some_and(|(_, r)| r[c].is_empty())
        })
    };
    if begins(0) && begins(first_after) && same_total {
        return true;
    }
    // Labels above the block include the total itself when it closes the block before.
    let opening = label(body[first_after].1);
    shared && !body[..first_after].iter().any(|(_, r)| label(r) == opening)
}

/// Once the table is known to go on after a total, every block's total is one: printed above its
/// rows it is a row like them, and under them it covers that block alone.
pub(crate) fn settle(body: &[Line], kinds: &mut [RowKind], passed: &HashSet<String>) {
    for (at, kind) in kinds.iter_mut().enumerate() {
        let RowKind::Total { label: text, grand: grand @ true, .. } = kind else { continue };
        if opens(body, at) {
            *kind = RowKind::Data;
        } else if passed.contains(&text.to_lowercase()) {
            *grand = false;
        }
    }
}

/// "Total" printed once down the side, as the name of the first group: the next rows leave that
/// cell empty, and the row has a name of its own beside it.
pub(crate) fn names_a_group(body: &[Line], at: usize) -> bool {
    let row = body[at].1;
    let words: Vec<usize> = filled(row).into_iter().filter(|&c| kind_of(&row[c]) == Some(Kind::Text)).collect();
    let [side, own] = words[..] else { return false };
    let follows = |r: &Vec<Cell>| r[side].is_empty() && kind_of(&r[own]) == Some(Kind::Text) && figures(r) > 0;
    // Further down, the same shape is a total given per currency.
    at == 0 && body.get(at + 1).is_some_and(|(_, r)| follows(r))
        && body.iter().skip(at + 2).any(|(_, r)| follows(r) && total_label(&header_text(&r[own]), true).is_some())
}

/// Says which rows with figures were left out under the grand total, if any were.
pub(crate) fn left_out(body: &[Line], kinds: &[RowKind]) -> Option<String> {
    let end = kinds.iter().rposition(|k| matches!(k, RowKind::Total { grand: true, .. }))?;
    let total = body[end].1;
    let rows: Vec<usize> = (end + 1..body.len())
        .filter(|&i| kinds[i] == RowKind::Note && is_full(body[i].1, total) && total_label(&label(body[i].1), true).is_none())
        .map(|i| body[i].0 + 1)
        .collect();
    let (first, last) = (rows.first()?, rows.last()?);
    (rows.len() >= 2).then(|| {
        format!("The rows with figures under the total on row {} (rows {first} to {last}) were left out: \
                 nothing says how they belong to the table.", body[end].0 + 1)
    })
}
