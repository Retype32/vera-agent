//! A heading printed over several columns, and which of those columns it names.
//!
//! In a sheet a wide heading covers cells that hold nothing of their own. Some of them have
//! data underneath and lose their name if the heading stays with the first column only.
//! Others are gaps for the eye: given the name, an empty column looks like one more
//! "Price" to choose from. So a covered column takes the heading when it holds data and is
//! dropped when it does not.

use crate::grid::Grid;
use crate::layout::header_text;

/// Settle the headings of the columns under wide headings on rows `top..=bottom`.
pub(crate) fn settle(grid: &Grid, top: usize, bottom: usize, texts: &mut [String]) {
    let body = &grid.rows[bottom + 1..];
    let filled = |c: usize| body.iter().filter(|r| !r[c].is_empty()).count();
    let wide = body.iter().filter(|r| r.iter().filter(|cell| !cell.is_empty()).count() >= 2).count();
    for (c, text) in texts.iter_mut().enumerate() {
        if (top..=bottom).any(|r| !grid.rows[r][c].is_empty()) {
            continue; // a heading of its own, even over an empty column
        }
        if filled(c) == 0 {
            text.clear();
        } else if text.is_empty() && filled(c) >= 2 && filled(c) * 10 >= wide * 3 {
            // A cell or two is a remark beside the table, as it is for a column without a heading.
            let over = |r: usize| grid.merges.iter().find(|m| m.top == r && m.right > m.left && m.covers(r, c));
            if let Some(m) = (top..=bottom).rev().find_map(over) {
                *text = header_text(&grid.rows[m.top][m.left]);
            }
        }
    }
}

/// Group names of row `at` where the file merges some of them and not others. A name that
/// is not merged goes on over the unnamed cells to its right, as long as the names under it
/// are used elsewhere too and so need a group: "Week 1" over "rank" and "score".
pub(crate) fn carry_on(grid: &Grid, at: usize, names: &mut [String], below: &[String]) {
    let merged = |c: usize| grid.merges.iter().any(|m| m.covers(at, c));
    let repeated = |c: usize| {
        !below[c].is_empty() && below.iter().filter(|b| b.eq_ignore_ascii_case(&below[c])).count() > 1
    };
    let mut group: Option<String> = None;
    for (c, name) in names.iter_mut().enumerate() {
        if merged(c) || !repeated(c) {
            group = None;
        } else if !grid.rows[at][c].is_empty() {
            group = Some(name.clone());
        } else if let Some(group) = &group {
            name.clone_from(group);
        }
    }
}

#[cfg(test)]
mod tests {
    use crate::grid::{Grid, Merge};
    use crate::layout::{analyse, Table};

    fn read(csv: &str, merges: &[(usize, usize, usize, usize)]) -> Table {
        let mut grid = Grid::from_csv_str(csv);
        grid.merges = merges.iter().map(|&(top, left, bottom, right)| Merge { top, left, bottom, right }).collect();
        analyse(&grid, "t").unwrap()
    }

    fn heads(t: &Table) -> Vec<&str> {
        t.layout.columns.iter().map(|c| c.header.as_str()).collect()
    }

    #[test]
    fn an_empty_column_under_a_wide_heading_is_no_column() {
        let t = read("Yard,,Price,\nKarn,,4,\nLode,,5,\nMast,,6,\n", &[(0, 0, 0, 1), (0, 2, 0, 3)]);
        assert_eq!(heads(&t), ["Yard", "Price"]);
        let t = read(
            ",Winter,,,Summer,,\nYard,Low,High,,Low,High,\nKarn,4,9,,3,8,\nLode,5,8,,2,7,\n",
            &[(0, 1, 0, 3), (0, 4, 0, 6)],
        );
        assert_eq!(heads(&t), ["Yard", "Winter Low", "Winter High", "Summer Low", "Summer High"]);
    }

    #[test]
    fn an_empty_column_with_a_heading_of_its_own_stays() {
        let t = read("Yard,Price,Remark\nKarn,4,\nLode,5,\nMast,6,\n", &[]);
        assert_eq!(heads(&t), ["Yard", "Price", "Remark"]);
    }

    #[test]
    fn columns_with_data_under_a_wide_heading_take_its_name() {
        let t = read("Yard and code,,Price\nKarn,K7,4\nLode,L2,5\nMast,M9,6\n", &[(0, 0, 0, 1)]);
        assert_eq!(heads(&t), ["Yard and code", "Yard and code", "Price"]);
        assert_eq!(t.layout.columns[1].name, "yard_and_code_2");
    }

    #[test]
    fn a_group_that_is_not_merged_still_covers_its_columns() {
        let t = read(
            "Player,Club,,Week 1,,Week 2,\n,,,rank,score,rank,score\nKarn,Ulm,Vint,1,40,2,31\nLode,Ulm,Wold,2,35,1,44\n",
            &[(0, 0, 1, 0), (0, 1, 1, 2)],
        );
        assert_eq!(heads(&t)[3..], ["Week 1 rank", "Week 1 score", "Week 2 rank", "Week 2 score"]);
    }

    #[test]
    fn dashes_for_missing_figures_do_not_hide_a_second_heading_row() {
        let t = read(
            "Player,Fee,Week 1,\n,,rank,score\nKarn,5,1,40\nLode,6,2,35\nMast,7,-,-\nNorn,8,-,-\nOrla,9,-,-\n",
            &[(0, 0, 1, 0), (0, 1, 1, 1), (0, 2, 0, 3)],
        );
        assert_eq!(heads(&t), ["Player", "Fee", "Week 1 rank", "Week 1 score"]);
    }
}
