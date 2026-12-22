//! Questions about headings that `layout` asks while it looks for a table: what to call a
//! column whose joined heading is long, and which rows belong to the heading.
//!
//! They stand apart from `layout` because each is a rule of its own, with its own reason
//! and its own test in `tests/headings.rs`.

use std::collections::HashSet;

use crate::grid::{Cell, Grid, Merge};
use crate::layout::{filled, header_text, is_year, kind_of, split_key_value, Kind};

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
