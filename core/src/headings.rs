//! Questions about headings that `layout` asks while it looks for a table: what to call a
//! column whose joined heading is long, and which rows belong to the heading.
//!
//! They stand apart from `layout` because each is a rule of its own, with its own reason
//! and its own test in `tests/headings.rs`.

use std::collections::HashSet;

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
