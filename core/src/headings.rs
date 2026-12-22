//! Questions about headings that `layout` asks while it looks for a table: what to call a
//! column whose joined heading is long, and which rows belong to the heading.
//!
//! They stand apart from `layout` because each is a rule of its own, with its own reason
//! and its own test in `tests/headings.rs`.

use std::collections::HashSet;

use crate::grid::{Cell, Grid, Merge};
use crate::layout::{filled, header_text, is_names, is_year, kind_of, split_key_value, Kind};
use crate::values::{read_cell, Reading};

/// Plans take names of up to 64 characters; this leaves room for a number at the end.
const LONGEST_NAME: usize = 56;

/// Words at the end of a name that always stay: the end is the column's own heading.
const OWN_WORDS: usize = 3;

/// Words that carry no meaning in a name, dropped first.
const FILLERS: [&str; 16] =
    ["the", "a", "an", "of", "in", "on", "at", "to", "for", "by", "and", "that", "which", "was", "were", "with"];
/// Words that turn a name into its opposite. They are never dropped.
const TURNS: [&str; 9] = ["not", "no", "non", "without", "excluding", "except", "never", "less", "under"];

/// Shorten the names that are too long, each by whole words.
///
/// Columns under one deep heading share most of their words, so cutting at a fixed place
/// leaves names that differ only in a number at the end. Here a word goes only while the
/// rest still fits no other column, and the words most columns share go first.
pub fn short_names(names: &[String]) -> Vec<String> {
    let held: Vec<HashSet<&str>> = names.iter().map(|n| n.split('_').collect()).collect();
    names.iter().map(|name| if name.chars().count() <= LONGEST_NAME { name.clone() } else { shorten(name, &held) }).collect()
}

fn shorten(name: &str, held: &[HashSet<&str>]) -> String {
    let mut words: Vec<&str> = name.split('_').collect();
    let length = |words: &[&str]| words.iter().map(|w| w.chars().count() + 1).sum::<usize>() - 1;
    let number = |word: Option<&&str>| word.is_some_and(|w| w.starts_with(|c: char| c.is_ascii_digit()));
    // The columns whose headings hold all of these words but the one at `out`.
    let fits = |words: &[&str], out: Option<usize>| {
        held.iter().filter(|h| words.iter().enumerate().all(|(i, w)| Some(i) == out || h.contains(w))).count()
    };
    let at_first = fits(&words, None);
    while words.len() > OWN_WORDS && length(&words) > LONGEST_NAME {
        // Numbers stay with what joins them ("5 to 9", the "n" before a year), and "not" with its word.
        let kept = |i: usize| {
            number(words.get(i))
                || TURNS.contains(&words[i])
                || (i > 0 && TURNS.contains(&words[i - 1]))
                || (number(words.get(i + 1)) && (i == 0 || number(words.get(i - 1))))
        };
        // Of words shared alike the first goes: the later ones are nearer the column's own name.
        let rank = |i: usize| {
            let shared = held.iter().filter(|h| h.contains(words[i])).count();
            let free = !kept(i) && fits(&words, Some(i)) <= at_first;
            (free, FILLERS.contains(&words[i]), words[i + 1..].contains(&words[i]), shared, words.len() - i)
        };
        let Some(drop) = (0..words.len() - OWN_WORDS).max_by_key(|&i| rank(i)) else { break };
        words.remove(drop);
    }
    let cut: String = words.join("_").chars().take(LONGEST_NAME).collect();
    cut.trim_end_matches('_').to_string()
}

/// A plain number that is not a year, so an amount rather than the name of a column.
fn is_amount(cell: &Cell) -> bool {
    kind_of(cell) == Some(Kind::Num) && !is_year(cell)
}

/// The last row of a heading whose first row is `at`, as its merged cells tell it.
///
/// "Store" merged over three rows says that the names beside it are three rows deep, also
/// when a row between holds a single word. `None` when nothing is merged downwards from
/// `at`, or when amounts stand beside the merged names: then they are labels of data.
pub(crate) fn merged_depth(grid: &Grid, at: usize, reach: usize) -> Option<usize> {
    let named = |m: &Merge| kind_of(&grid.rows[m.top][m.left]) == Some(Kind::Text);
    let down: Vec<&Merge> = grid.merges.iter().filter(|m| m.top <= at && m.bottom > at && named(m)).collect();
    let bottom = down.iter().map(|m| m.bottom).max()?;
    let beside = |r: usize| (0..grid.width()).filter(|&c| !down.iter().any(|m| m.covers(r, c))).collect::<Vec<_>>();
    let clean = (at..=bottom).all(|r| grid.rows.get(r).is_some_and(|row| beside(r).iter().all(|&c| !is_amount(&row[c]))));
    let last_names = beside(bottom).iter().filter(|&&c| !grid.rows[bottom][c].is_empty()).count() >= 2;
    (bottom - at <= reach && bottom + 1 < grid.rows.len() && clean && last_names).then_some(bottom)
}

/// Is row `at` part of a box of details above the table ("Employee:" over a name) and not a
/// row of group names? A key ends in a colon or carries its value; the value may stand under it.
/// One colon in a long row of names is only a name written so.
pub(crate) fn is_key_box(grid: &Grid, at: usize) -> bool {
    let ends = |c: &Cell| c.as_text().is_some_and(|t| t.trim_end().ends_with(':'));
    let key = |c: &Cell| ends(c) || c.as_text().is_some_and(|t| split_key_value(t).is_some());
    let row = &grid.rows[at];
    let under = |c: usize| at > 0 && ends(&grid.rows[at - 1][c]);
    let cols = filled(row);
    cols.iter().filter(|&&c| key(&row[c]) || under(c)).count() * 3 >= cols.len().max(1)
}

/// Does row `at` say one thing under many different names? "Holm Ltd" under every month is
/// a row of data about a tenant. Under it such a row has more words; under a heading that
/// repeats one name for every group come the amounts.
pub(crate) fn repeats_under_names(grid: &Grid, at: usize) -> bool {
    let (Some(row), Some(next)) = (grid.rows.get(at), grid.rows.get(at + 1)) else { return false };
    if at == 0 {
        return false;
    }
    let above = &grid.rows[at - 1];
    let named: Vec<usize> = filled(above).into_iter().filter(|&c| !row[c].is_empty()).collect();
    let texts = |row: &[Cell]| named.iter().map(|&c| header_text(&row[c])).collect::<HashSet<_>>().len();
    named.len() >= 3
        && texts(above) == named.len()
        && texts(row) == 1
        && (0..named[0]).any(|c| above[c].is_empty() && !row[c].is_empty())
        && named.iter().filter(|&&c| kind_of(&next[c]) == Some(Kind::Text)).count() * 2 > named.len()
}

/// The lowest and highest whole number a heading stands for: "7", "5–9", "Under 5", "65 and over".
fn band(cell: &Cell) -> Option<(i64, i64)> {
    if let Reading::Num { value, integral: true } = read_cell(cell) {
        return Some((value as i64, value as i64));
    }
    let text = cell.as_text()?.trim().to_lowercase();
    let number = |t: &str| t.trim().parse::<i64>().ok().filter(|n| (0..1000).contains(n));
    for before in ["under ", "below ", "less than ", "<"] {
        if let Some(n) = text.strip_prefix(before).and_then(number) {
            return Some((0, n - 1));
        }
    }
    for after in ["+", " and over", " and older", " or more", " or over", " and above"] {
        if let Some(n) = text.strip_suffix(after).and_then(number) {
            return Some((n, i64::MAX));
        }
    }
    let (from, to) = text.split_once(['-', '–', '—']).or_else(|| text.split_once(" to "))?;
    let (from, to) = (number(from)?, number(to)?);
    (from < to).then_some((from, to))
}

/// Does this row name its columns after numbers that follow one another: 1, 2, 3, 4 for the
/// questions of a test, or age bands of which each begins where the last one ended? Under
/// names of their own they are only the numbers of the columns, or data.
pub(crate) fn names_in_order(grid: &Grid, at: usize) -> bool {
    let row = &grid.rows[at];
    let cols = filled(row);
    let (mut bands, mut numbered): (Vec<(i64, i64)>, Vec<usize>) = (Vec::new(), Vec::new());
    for &c in &cols {
        match band(&row[c]) {
            Some(found) => {
                bands.push(found);
                numbered.push(c);
            }
            None if kind_of(&row[c]) == Some(Kind::Text) => {}
            None => return false,
        }
    }
    let ranges = bands.iter().filter(|(from, to)| from != to).count();
    let above = (0..at).rev().find(|&r| !filled(&grid.rows[r]).is_empty());
    let first_word = cols.first().is_some_and(|&c| band(&row[c]).is_none());
    first_word
        && bands.windows(2).all(|w| w[0].1 != i64::MAX && w[1].0 == w[0].1 + 1)
        && (if ranges == 0 { bands.len() >= 4 && bands[0].0 <= 1 } else { bands.len() >= 3 && ranges >= 2 })
        && !above.is_some_and(|r| numbered.iter().filter(|&&c| !grid.rows[r][c].is_empty()).count() * 2 > numbered.len())
}

/// The name of the row labels, printed under the word for the periods across the top:
///
/// ```text
/// Time period   2031   2032
/// Harbour
/// Lowmere        1.5    2.5
/// ```
///
/// Returns the column. The labels under it are words, or "Year" would be right as it stands.
pub(crate) fn label_under_periods(grid: &Grid, bottom: usize) -> Option<usize> {
    const PERIODS: [&str; 7] = ["time period", "period", "time", "year", "years", "date", "month"];
    let row = &grid.rows[bottom];
    let c = *filled(row).first()?;
    let word = header_text(&row[c]).to_lowercase();
    let next = grid.rows.get(bottom + 1)?;
    let label = next[c].as_text()?;
    let below: Vec<Kind> = grid.rows.iter().skip(bottom + 2).take(40).filter_map(|r| kind_of(&r[c])).collect();
    let words = !below.is_empty() && below.iter().all(|k| *k == Kind::Text);
    let across = filled(row).iter().filter(|&&k| k > c && kind_of(&row[k]) != Some(Kind::Text)).count() >= 2;
    (PERIODS.contains(&word.trim_end_matches(':')) && across && words && filled(next).len() == 1
        && label.chars().count() <= 60 && split_key_value(label).is_none())
    .then_some(c)
}

/// The first row of data when the row taken for the header is itself one: it holds an amount
/// over a column of amounts. The table then has no heading, and that row must not be lost.
pub(crate) fn first_row_without_heading(grid: &Grid, at: usize) -> Option<usize> {
    let amounts = |r: usize| filled(&grid.rows[r]).into_iter().filter(|&c| is_amount(&grid.rows[r][c])).collect::<Vec<_>>();
    let cols = amounts(at);
    let under = |c: usize| {
        let kinds: Vec<Kind> = grid.rows.iter().skip(at + 1).take(40).filter_map(|r| kind_of(&r[c])).collect();
        kinds.iter().filter(|k| **k == Kind::Num).count() * 2 > kinds.len()
    };
    let climbing = cols.len() >= 2 && cols.windows(2).all(|w| number(&grid.rows[at][w[0]]) < number(&grid.rows[at][w[1]]));
    if is_names(grid, at) || cols.is_empty() || climbing || !cols.iter().any(|&c| under(c)) {
        return None;
    }
    let like = |r: usize| amounts(r).iter().any(|c| cols.contains(c)) && filled(&grid.rows[r]).len() >= 2;
    Some((0..at).rev().take_while(|&r| like(r)).last().unwrap_or(at))
}

/// The row of names above a row of data that was taken for the header, across blank rows,
/// section labels and other rows of data. Long names, or a first row of data with words in
/// it, can hide it from the search. The names have to stand over the amounts.
pub(crate) fn heading_above(grid: &Grid, body: usize) -> Option<usize> {
    let row = &grid.rows[body];
    let cols: Vec<usize> = filled(row).into_iter().filter(|&c| is_amount(&row[c])).collect();
    let data = |r: usize| {
        let there = filled(&grid.rows[r]);
        there.len() < 2 || there.iter().any(|&c| is_amount(&grid.rows[r][c]))
    };
    let at = (0..body).rev().find(|&r| !data(r))?;
    let over: Vec<String> = cols.iter().map(|&c| header_text(&grid.rows[at][c])).filter(|t| !t.is_empty()).collect();
    let different = over.iter().collect::<HashSet<_>>().len();
    let near = cols.len() >= 2 || at + 1 == body;
    (near && !is_key_box(grid, at) && over.len() * 2 >= cols.len() && different * 2 >= over.len()).then_some(at)
}

fn number(cell: &Cell) -> Option<f64> {
    match read_cell(cell) {
        Reading::Num { value, .. } => Some(value),
        _ => None,
    }
}

/// Does a group of the row above `at` begin at column `c`? Names under one group do not
/// reach into the next. A title or a key line alone on its row begins no group.
pub(crate) fn group_begins(grid: &Grid, at: usize, c: usize) -> bool {
    at > 0 && !grid.rows[at - 1][c].is_empty() && filled(&grid.rows[at - 1]).len() >= 2
}

/// The years that stand in a row more than once, when they fill most of it: 2031 and 2032
/// under every group, beside a column for some other year.
pub(crate) fn repeated(years: &[i64]) -> Vec<i64> {
    let again: Vec<i64> = years.iter().copied().filter(|y| years.iter().filter(|x| *x == y).count() > 1).collect();
    if again.len() * 3 >= years.len() * 2 { again } else { Vec::new() }
}
