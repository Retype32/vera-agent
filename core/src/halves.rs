//! One list printed in halves next to each other, read as one list.
//!
//! A long list is often printed as "Part, Price, Part, Price" to fit a page: the second
//! pair goes on where the first one ends. Read across, every row pairs two things that
//! have nothing to do with each other, a count misses half of them and a ranking looks at
//! one half only. Here each half is read as a table of its own, and the rows are put under
//! each other with a column "Part" that says which half a row came from.
//!
//! The same headings twice can also be a comparison (the same goods at the old and the new
//! price) or two different lists. So the halves are joined only when their headings and
//! titles agree and they name different things; otherwise the sheet is read as before.

use std::collections::{HashMap, HashSet};

use crate::grid::{Cell, Grid};
use crate::layout::{fingerprint, header, header_text, letter, read_under, Column, Table};

/// How many rows are searched for the headings, and what the halves are called.
const HEADER_ROWS: usize = 60;
const PARTS: [&str; 6] = ["first", "second", "third", "fourth", "fifth", "sixth"];

/// Where the halves start and end, as grid columns, and the last column of what is printed
/// once in front of them (row numbers).
struct Cut {
    halves: Vec<(usize, usize)>,
    front: Option<usize>,
}

/// The table of a list printed in halves; `None` when the sheet is anything else.
pub fn read(grid: &Grid, file_name: &str) -> Option<Table> {
    let mut tried = HashSet::new();
    grid.rows
        .iter()
        .take(HEADER_ROWS)
        .filter_map(|row| cut(row))
        .filter(|found| tried.insert(found.halves.clone()))
        .find_map(|found| join(grid, file_name, &found))
}

/// The halves this row's headings fall into, when they are the same headings again and again.
fn cut(row: &[Cell]) -> Option<Cut> {
    let named: Vec<(usize, String)> = row
        .iter()
        .enumerate()
        .map(|(c, cell)| (c, header_text(cell).to_lowercase()))
        .filter(|(_, text)| !text.is_empty())
        .collect();
    let first = named.first()?;
    // Row numbers may stand in front once, with a heading of their own.
    for skip in 0..=1.min(named.len()) {
        let names = &named[skip..];
        for parts in 2..=PARTS.len().min(names.len() / 2) {
            if !names.len().is_multiple_of(parts) {
                continue;
            }
            let size = names.len() / parts;
            let text = |i: usize| &names[i].1;
            let distinct: HashSet<&String> = (0..size).map(text).collect();
            let words = (0..size).all(|i| text(i).chars().any(char::is_alphabetic));
            if distinct.len() < size || !words || (size..names.len()).any(|i| text(i) != text(i % size)) {
                continue;
            }
            // Every half is spaced like the first, or what stands under them would not match.
            let start = |p: usize| names[p * size].0;
            if (size..names.len()).any(|i| names[i].0 - start(i / size) != names[i % size].0 - start(0)) {
                continue;
            }
            let end = |p: usize| if p + 1 < parts { start(p + 1) } else { row.len() };
            let halves = (0..parts).map(|p| (start(p), end(p))).collect();
            let front = if skip == 1 { Some(first.0) } else { start(0).checked_sub(1) };
            return Some(Cut { halves, front });
        }
    }
    None
}

fn join(grid: &Grid, file_name: &str, found: &Cut) -> Option<Table> {
    let rows = 0..grid.rows.len();
    // Read across the whole sheet: headings on two rows show themselves by repeating.
    let (heading, confidence) = header(grid)?;
    let mut parts = Vec::new();
    for &(from, to) in &found.halves {
        let mut own = heading.clone();
        own.texts.iter_mut().enumerate().filter(|(c, _)| !(from..to).contains(c)).for_each(|(_, t)| t.clear());
        let mut part = read_under(&grid.only(rows.clone(), from..to), file_name, (own, confidence)).ok()?;
        // Text in the empty columns behind the last half is not part of the list.
        part.layout.columns.iter().all(|c| !c.header.is_empty()).then_some(())?;
        if part.rows.len() < 2 {
            return None;
        }
        part.layout.source.cols = grid.width();
        parts.push(part);
    }
    let heads = |t: &Table| t.layout.columns.iter().map(|c| c.header.to_lowercase()).collect::<Vec<_>>();
    let (same, title) = (heads(&parts[0]), parts[0].layout.title.clone());
    if parts.iter().any(|p| heads(p) != same)
        // A title over each half says what sets them apart; one over the first is the sheet's.
        || parts[1..].iter().any(|p| p.layout.title.is_some() && p.layout.title != title)
        || !name_different_things(&parts)
    {
        return None;
    }
    let numbers = match found.front {
        Some(last) => row_numbers(grid, last, parts[0].layout.header_row)?,
        None => HashMap::new(),
    };
    Some(stack(parts, found, numbers))
}

/// Do the rows of the halves name different things? The first column has to hold names or
/// periods, and hardly any may stand in two halves.
fn name_different_things(parts: &[Table]) -> bool {
    let names_rows = |c: &Column| match c.kind.as_str() {
        "text" | "date" => true,
        "int" => [&c.min, &c.max].iter().all(|v| {
            v.as_ref().and_then(|v| v.parse::<i64>().ok()).is_some_and(|y| (1900..=2100).contains(&y))
        }),
        _ => false,
    };
    if !parts.iter().all(|p| names_rows(&p.layout.columns[0])) {
        return false;
    }
    let names: Vec<usize> = (0..parts[0].layout.columns.len())
        .filter(|&k| {
            k == 0 || parts.iter().all(|p| matches!(p.layout.columns[k].kind.as_str(), "text" | "date" | "datetime"))
        })
        .collect();
    let mut seen: HashSet<Vec<Option<String>>> = HashSet::new();
    let (mut all, mut again) = (0, 0);
    for part in parts {
        let rows: HashSet<Vec<Option<String>>> =
            part.rows.iter().map(|(_, row)| names.iter().map(|&k| row[k].clone()).collect()).collect();
        all += rows.len();
        again += rows.iter().filter(|n| seen.contains(*n)).count();
        seen.extend(rows);
    }
    again * 10 <= all
}

/// Whole numbers printed once in front of the halves, by file row. `None` when something
/// else stands there: then the first half's names belong to every half.
fn row_numbers(grid: &Grid, last: usize, header_row: usize) -> Option<HashMap<usize, i64>> {
    let mut numbers = HashMap::new();
    for (r, row) in grid.rows.iter().enumerate().skip(header_row) {
        match row[..=last].iter().filter(|c| !header_text(c).is_empty()).collect::<Vec<_>>()[..] {
            [] => {}
            [cell] => {
                numbers.insert(r + 1, header_text(cell).parse().ok()?);
            }
            _ => return None,
        }
    }
    let mut values: Vec<i64> = numbers.values().copied().collect();
    values.sort_unstable();
    values.windows(2).all(|w| w[1] == w[0] + 1).then_some(numbers)
}

fn stack(parts: Vec<Table>, found: &Cut, numbers: HashMap<usize, i64>) -> Table {
    let from: Vec<String> = found.halves.iter().map(|h| letter(h.0)).collect();
    let mut parts = parts.into_iter().zip(PARTS);
    let (mut table, name) = parts.next().expect("at least two halves");
    label(&mut table, name);
    for (mut part, name) in parts {
        label(&mut part, name);
        for (into, more) in table.layout.columns.iter_mut().zip(&part.layout.columns) {
            if into.kind != more.kind {
                let numeric = |k: &str| k == "int" || k == "decimal";
                into.kind = if numeric(&into.kind) && numeric(&more.kind) { "decimal" } else { "text" }.into();
            }
            into.fill_down |= more.fill_down;
            into.id_like &= more.id_like;
            into.bad_cells += more.bad_cells;
        }
        table.rows.append(&mut part.rows);
        table.layout.totals.append(&mut part.layout.totals);
        let (counts, more) = (&mut table.layout.row_counts, &part.layout.row_counts);
        counts.data += more.data;
        counts.subtotal += more.subtotal;
        counts.total += more.total;
        counts.section += more.section;
        counts.note += more.note;
        for warning in part.layout.warnings {
            if !table.layout.warnings.contains(&warning) {
                table.layout.warnings.push(warning);
            }
        }
    }
    for k in 0..table.layout.columns.len() {
        let values: Vec<&String> = table.rows.iter().filter_map(|(_, row)| row[k].as_ref()).collect();
        describe(&mut table.layout.columns[k], &values);
    }
    let mut part = Column {
        name: "part".into(),
        header: "Part".into(),
        source: None,
        kind: "text".into(),
        non_null: 0,
        distinct: 0,
        min: None,
        max: None,
        samples: vec![],
        fill_down: false,
        id_like: false,
        day_first: None,
        bad_cells: 0,
    };
    let values: Vec<&String> = table.rows.iter().filter_map(|(_, row)| row.last()?.as_ref()).collect();
    describe(&mut part, &values);
    let mut n = 2;
    while table.layout.columns.iter().any(|c| c.name == part.name) {
        part.name = format!("part_{n}");
        n += 1;
    }
    table.layout.columns.push(part);
    table.layout.warnings.push(format!(
        "The list is printed in {} parts next to each other (from columns {}). They are read as one list; \
         'Part' says which one a row is from.",
        found.halves.len(),
        from.join(", ")
    ));
    if !numbers.is_empty() {
        table.layout.warnings.push("The row numbers in front of the list were left out.".into());
    }
    table.layout.fingerprint = fingerprint(&table.layout.columns);
    table
}

/// Mark every row, and every total, with the half it came from.
fn label(table: &mut Table, name: &str) {
    for (_, row) in &mut table.rows {
        row.push(Some(name.to_string()));
    }
    for total in &mut table.layout.totals {
        total.part = Some(name.to_string());
    }
}

/// Count a column's values again after rows were added.
fn describe(column: &mut Column, values: &[&String]) {
    column.non_null = values.len();
    column.distinct = values.iter().collect::<HashSet<_>>().len();
    column.samples.clear();
    for v in values {
        if column.samples.len() < 5 && !column.samples.contains(v) {
            column.samples.push((*v).clone());
        }
    }
    let by: fn(&&&String, &&&String) -> std::cmp::Ordering = match column.kind.as_str() {
        "int" | "decimal" => |a, b| {
            let number = |v: &str| v.parse::<f64>().unwrap_or(f64::NAN);
            number(a).total_cmp(&number(b))
        },
        "date" | "datetime" => |a, b| a.cmp(b),
        _ => {
            (column.min, column.max) = (None, None);
            return;
        }
    };
    column.min = values.iter().min_by(by).map(|v| v.to_string());
    column.max = values.iter().max_by(by).map(|v| v.to_string());
}

#[cfg(test)]
mod tests {
    use crate::grid::Grid;
    use crate::layout::{analyse, tables, Table};

    fn table(csv: &str) -> Table {
        analyse(&Grid::from_csv_str(csv), "t.csv").unwrap()
    }

    fn column(t: &Table, name: &str) -> Vec<String> {
        let k = t.layout.columns.iter().position(|c| c.name == name).unwrap_or_else(|| panic!("no column {name}"));
        t.rows.iter().map(|(_, row)| row[k].clone().unwrap_or_default()).collect()
    }

    #[test]
    fn a_list_printed_in_halves_is_one_list() {
        let t = table("Bolt,Price,Bolt,Price\nKarn,4,Ulm,7\nLode,5,Vint,8\nMast,6,Wold,9\n");
        assert_eq!(column(&t, "bolt"), ["Karn", "Lode", "Mast", "Ulm", "Vint", "Wold"]);
        assert_eq!(column(&t, "price"), ["4", "5", "6", "7", "8", "9"]);
        assert_eq!(column(&t, "part"), ["first", "first", "first", "second", "second", "second"]);
        assert_eq!(t.rows.iter().map(|r| r.0).collect::<Vec<_>>(), [2, 3, 4, 2, 3, 4]);
        let price = &t.layout.columns[1];
        assert_eq!((price.min.as_deref(), price.max.as_deref(), price.non_null), (Some("4"), Some("9"), 6));
        assert!(t.layout.warnings.iter().any(|w| w.contains("read as one list")), "{:?}", t.layout.warnings);
    }

    #[test]
    fn halves_may_have_a_gap_and_different_lengths() {
        let grid = Grid::from_csv_str("Bolt,Price,,Bolt,Price\nKarn,4,,Ulm,7\nLode,5,,Vint,8\nMast,6,,,\nNorn,2,,,\n");
        let found = tables(&grid, "t").unwrap();
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].rows.len(), 6);
    }

    #[test]
    fn each_half_keeps_its_own_total_and_row_numbers_are_left_out() {
        let t = table(
            ",Bench,,Bench,\n,Job,Fee,Job,Fee\n1,J-ad,40,J-bk,15\n2,J-ae,25,J-bm,35\n3,J-af,10,J-bn,55\n,Totals,75,Totals,105\n",
        );
        assert_eq!(t.rows.len(), 6);
        let totals: Vec<_> =
            t.layout.totals.iter().map(|x| (x.part.as_deref().unwrap(), x.values.values().next().unwrap().as_str())).collect();
        assert_eq!(totals, [("first", "75"), ("second", "105")]);
    }

    #[test]
    fn headings_on_two_rows_stay_together() {
        let t = table("Bolt,Unit,Bolt,Unit\nName,Price,Name,Price\nKarn,4,Ulm,7\nLode,5,Vint,8\nMast,6,Wold,9\n");
        assert_eq!(t.layout.columns.iter().map(|c| c.header.as_str()).collect::<Vec<_>>(), ["Bolt Name", "Unit Price", "Part"]);
        assert_eq!(t.rows.len(), 6);
    }

    #[test]
    fn a_column_that_is_text_in_one_half_is_text_in_both() {
        let t = table("Bolt,Code,Bolt,Code\nKarn,41,Ulm,B7\nLode,52,Vint,B8\nMast,63,Wold,B9\n");
        assert_eq!(t.layout.columns[1].kind, "text");
        assert_eq!(column(&t, "code")[0], "41");
    }

    fn not_joined(csv: &str) {
        let found = tables(&Grid::from_csv_str(csv), "t").unwrap();
        assert!(found.iter().all(|t| t.layout.columns.iter().all(|c| c.name != "part")), "joined: {csv}");
    }

    #[test]
    fn a_comparison_of_the_same_things_is_not_one_list() {
        not_joined("Bolt,Price,Bolt,Price\nKarn,4,Karn,7\nLode,5,Lode,8\nMast,6,Mast,9\n");
    }

    #[test]
    fn halves_under_different_titles_are_different_lists() {
        not_joined("Winter,,,Summer,\nBolt,Price,,Bolt,Price\nKarn,4,,Ulm,7\nLode,5,,Vint,8\nMast,6,,,\n");
    }

    #[test]
    fn figures_repeated_for_one_row_name_are_not_halves() {
        not_joined("Yard,Low,High,Low,High\nKarn,4,9,3,8\nLode,5,8,2,7\nMast,6,7,1,6\n");
        not_joined("Low,High,Low,High\n4,9,3,8\n5,8,2,7\n6,7,1,6\n");
    }
}
