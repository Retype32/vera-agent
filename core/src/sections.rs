//! Which part of a table a row stands in, when the row's own name does not say.
//!
//! Published tables use one set of row names several times over: "Full time" and "Part time"
//! under "North", then again under "South". The part is named once, above its rows, in one
//! of four ways, and a row read without it cannot be told from its namesakes:
//!
//! * a line of its own ("North"), which `layout` finds. Here it is decided whether such lines
//!   are parts or remarks, and which of them stand inside others;
//! * a row with figures of its own ("North 120", then its parts);
//! * a total that is printed first and followed by its parts, more than once in a table;
//! * a name beside the first row of each group, in a column without a heading.
//!
//! All of it goes by position and by names that come back. A part is only given where it
//! tells every repeated row apart; where that fails the table is read as before.

use std::collections::{HashMap, HashSet};

use crate::grid::Cell;

/// A line under the header, as far as parts are concerned.
#[derive(Debug, Clone, PartialEq)]
pub enum Line {
    /// A row of data: what names it, all its names together, and the section it is in.
    Data { label: String, key: String },
    /// A line that holds one name and nothing else.
    Section(String),
    /// A printed total.
    Total(String),
    Other,
}

/// Longer lines are remarks.
const MAX_NAME: usize = 80;

fn folded(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase()
}

/// Are lines of one name parts of the table although data stands above the first of them?
/// `names` says for each line whether it is in the column that names the rows.
pub fn start_late(lines: &[Line], names: &[bool]) -> bool {
    let mut found = 0;
    for (i, line) in lines.iter().enumerate() {
        let Line::Section(text) = line else { continue };
        let rows_follow = lines.get(i + 1).is_some_and(|next| *next != Line::Other);
        if !rows_follow {
            continue;
        }
        if !names[i] || text.chars().count() > MAX_NAME || text.trim_end().ends_with('.') {
            return false;
        }
        found += 1;
    }
    found >= 2
}

/// Does the table go on after the total at `body[at]`? It does when rows as full as the ones above
/// come back under the same names: the total then closes or opens one part, not the report.
pub fn goes_on(body: &[(usize, &Vec<Cell>)], at: usize, cols: &[usize]) -> bool {
    if cols.len() < 3 {
        return false;
    }
    let read = |row: &Vec<Cell>| {
        let full = cols.iter().filter(|&&c| !row[c].is_empty()).count();
        cols.iter().find_map(|&c| row[c].as_text()).map(|name| (folded(name), full))
    };
    let above: Vec<(String, usize)> = body[..at].iter().filter_map(|(_, r)| read(r)).filter(|(_, n)| *n >= 3).collect();
    let mut widths: Vec<usize> = above.iter().map(|(_, n)| *n).collect();
    widths.sort_unstable();
    let Some(&usual) = widths.get(widths.len() / 2) else { return false };
    let names: HashSet<&str> = above.iter().map(|(name, _)| name.as_str()).collect();
    let again: HashSet<String> = body[at + 1..]
        .iter()
        .filter_map(|(_, r)| read(r))
        .filter(|(name, full)| full * 5 >= usual * 4 && names.contains(name.as_str()))
        .map(|(name, _)| name)
        .collect();
    again.len() >= 2
}

/// For each line that is a section, whether it stands inside another one; `None` when all are on
/// one level or nothing shows which is inside which. `gaps` says whether a blank row is above a line.
///
/// "Harbour" under "Private" and again under "Public" is inside both.
pub fn inside(lines: &[Line], gaps: &[bool]) -> Option<Vec<bool>> {
    let sections: Vec<(usize, String)> = lines
        .iter()
        .enumerate()
        .filter_map(|(i, l)| if let Line::Section(t) = l { Some((i, folded(t))) } else { None })
        .collect();
    let is_section = |i: usize| matches!(lines.get(i), Some(Line::Section(_)));
    let mut times: HashMap<&str, usize> = HashMap::new();
    for (_, name) in &sections {
        *times.entry(name).or_default() += 1;
    }
    let mut outer: HashSet<&str> = HashSet::new();
    let mut inner: HashSet<&str> = times.iter().filter(|(_, &n)| n > 1).map(|(name, _)| *name).collect();
    for (i, name) in &sections {
        // A stack that opens the table is as often a unit ("Tonnes") over the first section.
        if *i == sections[0].0 && is_section(i + 1) {
            continue;
        }
        if is_section(i + 1) {
            outer.insert(name);
        } else if *i > sections[0].0 + 1 && is_section(i - 1) {
            inner.insert(name);
        }
    }
    if inner.is_empty() || outer.intersection(&inner).next().is_some() {
        return None;
    }
    let open: Vec<&(usize, String)> =
        sections.iter().filter(|(_, n)| !outer.contains(n.as_str()) && !inner.contains(n.as_str())).collect();
    // A blank row above every outer one and above no inner one settles the rest.
    let first = sections[0].0;
    let settled = !gaps.iter().enumerate().any(|(i, gap)| {
        is_section(i) && i != first && {
            let name = &sections.iter().find(|(at, _)| *at == i).expect("a section").1;
            (*gap && inner.contains(name.as_str())) || (!*gap && outer.contains(name.as_str()))
        }
    });
    if settled && open.iter().any(|(i, _)| *i != first && gaps[*i]) {
        for (i, name) in open {
            if *i == first || gaps[*i] { outer.insert(name) } else { inner.insert(name) };
        }
    } else {
        // Otherwise each has to be followed by an inner one before the next outer one.
        for (_, name) in open {
            let at = sections.iter().position(|(_, n)| n == name).expect("a section");
            if !sections.get(at + 1).is_some_and(|(_, next)| inner.contains(next.as_str())) {
                return None;
            }
            outer.insert(name);
        }
    }
    let flags: Vec<bool> = lines
        .iter()
        .map(|l| matches!(l, Line::Section(t) if inner.contains(folded(t).as_str())))
        .collect();
    (outer.len() >= 2 && !flags[first]).then_some(flags)
}

#[cfg(test)]
mod tests {
    use crate::grid::Grid;
    use crate::layout::{analyse, Table};

    fn read(csv: &str) -> Table {
        analyse(&Grid::from_csv_str(csv), "t.csv").unwrap()
    }

    /// The values of one column, "" for a blank.
    fn values(t: &Table, name: &str) -> Vec<String> {
        let at = t.layout.columns.iter().position(|c| c.name == name).unwrap_or_else(|| {
            panic!("no column {name} in {:?}", t.layout.columns.iter().map(|c| &c.name).collect::<Vec<_>>())
        });
        t.rows.iter().map(|r| r.1[at].clone().unwrap_or_default()).collect()
    }

    fn has(t: &Table, name: &str) -> bool {
        t.layout.columns.iter().any(|c| c.name == name)
    }

    #[test]
    fn sections_that_start_below_the_first_rows_are_kept() {
        let t = read("Berth,Boats,Crew\nEvery berth,90,31\nBy harbour,,\nEastquay,50,12\nWestquay,40,19\nBy size,,\nSmall,70,11\nLarge,20,20\n");
        assert_eq!(values(&t, "section"), ["", "By harbour", "By harbour", "By size", "By size"]);
    }

    #[test]
    fn a_remark_between_rows_is_no_section() {
        let t = read("Berth,Boats,Crew\nEastquay,50,12\nClosed for repairs in spring.,,\nWestquay,40,19\nCounted twice.,,\nNorthquay,7,3\n");
        assert!(!has(&t, "section"));
        let t = read("Berth,Boats,Crew\nEastquay,50,12\nRepairs,,\nWestquay,40,19\n");
        assert!(!has(&t, "section"));
    }

    #[test]
    fn years_on_lines_of_their_own_are_sections() {
        let t = read("Berth,Boats,Crew\n2031,,\nEastquay,50,12\nWestquay,40,19\n2032,,\nEastquay,53,14\nWestquay,41,17\n");
        assert_eq!(values(&t, "section"), ["2031", "2031", "2032", "2032"]);
    }

    #[test]
    fn a_section_that_comes_back_stands_inside_the_others() {
        let t = read("Berth,Boats,Crew\nPublic,,\nEvery berth,90,31\nHarbour,,\nEastquay,50,12\nPrivate,,\nEvery berth,60,22\nHarbour,,\nEastquay,35,8\n");
        assert_eq!(values(&t, "section"), ["Public", "Public", "Private", "Private"]);
        assert_eq!(values(&t, "subsection"), ["", "Harbour", "", "Harbour"]);
    }

    #[test]
    fn blank_rows_show_which_sections_are_the_outer_ones() {
        let t = read("Berth,Boats,Crew\nPublic,,\nEvery berth,90,31\nHarbour,,\nEastquay,50,12\n,,\nPrivate,,\nEvery berth,60,22\nSize,,\nSmall,25,4\nHarbour,,\nEastquay,35,8\n");
        assert_eq!(values(&t, "section"), ["Public", "Public", "Private", "Private", "Private"]);
        assert_eq!(values(&t, "subsection"), ["", "Harbour", "", "Size", "Harbour"]);
    }

    #[test]
    fn a_unit_above_the_first_section_is_not_an_outer_one() {
        let t = read("Berth,Boats,Crew\nThousands,,\nPublic,,\nEastquay,50,12\nPrivate,,\nEastquay,35,8\n");
        assert_eq!(values(&t, "section"), ["Public", "Private"]);
        assert!(!has(&t, "subsection"));
    }

    #[test]
    fn a_table_goes_on_after_a_total_when_its_rows_come_back() {
        let t = read("Post,Staff,Days\nSummer,,\nTotal,90,31\nDeck,50,12\nGalley,40,19\nWinter,,\nTotal,44,20\nDeck,24,9\nGalley,20,11\n");
        assert_eq!(values(&t, "section"), ["Summer", "Summer", "Winter", "Winter"]);
        assert_eq!(values(&t, "staff"), ["50", "40", "24", "20"]);
        // What follows a closing total under other names is still no data.
        let t = read("Post,Staff,Days\nDeck,50,12\nGalley,40,19\nTotal,90,31\nSigned,1,1\nChecked,2,2\n");
        assert_eq!(t.rows.len(), 2);
    }

}
