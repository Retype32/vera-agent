//! Sheets that were not read because their row of headings was not known for one. All invented.

use vera_core::grid::Grid;
use vera_core::layout::{analyse, tables, Table};

fn grid(csv: &str) -> Grid {
    Grid::from_csv_bytes(csv.as_bytes()).unwrap()
}

fn headings(t: &Table) -> Vec<&str> {
    t.layout.columns.iter().map(|c| c.header.as_str()).collect()
}

#[test]
fn columns_can_be_numbered() {
    let sheet = grid("Taster,Table,1,2,3,4,5,6,Points\n31,A,4,0,2,5,1,1,13\n32,A,3,3,0,4,2,0,12\n33,B,5,1,1,2,2,4,15\n");
    let t = analyse(&sheet, "t.csv").unwrap();
    assert_eq!(headings(&t), ["Taster", "Table", "1", "2", "3", "4", "5", "6", "Points"]);
    assert_eq!(t.rows.len(), 3);
}

#[test]
fn rows_of_figures_without_headings_are_still_refused() {
    assert!(analyse(&grid("Sorrel,4,9,2,7\nLovage,3,8,1,6\nTansy,5,5,0,2\n"), "t.csv").is_err());
}

#[test]
fn spans_of_numbers_can_name_columns() {
    let t = analyse(&grid("Plot kind,All,1–3,4–8,9–15\nWalled,71,10,24,37\nOpen,58,9,31,18\nGlass,23,4,12,7\n"), "t.csv").unwrap();
    assert_eq!(headings(&t), ["Plot kind", "All", "1–3", "4–8", "9–15"]);
    assert_eq!(t.rows.len(), 3);
}

#[test]
fn a_row_of_limits_does_not_start_a_second_table() {
    let sheet = grid(
        "Losses,Y 1,Y 2,Y 3\nCrates,410,388,365\nRate,0.31,0.29,0.27\n\nAllowed,≤0.30%,≤0.30%,≤0.30%\nCounted,0.28,0.26,0.25\n",
    );
    assert_eq!(analyse(&sheet, "t.csv").unwrap().rows.len(), 4);
}

#[test]
fn one_heading_over_a_blank_corner_heads_a_table() {
    let t = analyse(&grid("Seedlings\n,Planted under glass\n2031,1204\n2032,1377\n2033,1290\n"), "t.csv").unwrap();
    assert_eq!(headings(&t), ["", "Planted under glass"]);
    assert_eq!(t.rows.len(), 3);
    assert_eq!(t.layout.title.as_deref(), Some("Seedlings"));
}

#[test]
fn two_such_tables_are_never_mixed() {
    let sheet = grid(
        "Seedlings\n,Planted under glass\n2031,1204\n2032,1377\n\nCuttings\n,Planted under glass\n2031,310\n2032,295\n",
    );
    assert!(analyse(&sheet, "t.csv").unwrap_err().contains("more than one table"));
    let found = tables(&sheet, "t.csv").unwrap();
    assert_eq!((found[0].rows.len(), found[1].rows.len()), (2, 2));
    assert_eq!(found[1].layout.title.as_deref(), Some("Cuttings"));
}

#[test]
fn the_first_name_and_number_under_a_lone_heading_are_data() {
    let t = analyse(&grid("Seedlings\n,Under glass\nSorrel,1204\nLovage,1377\nTansy,1290\n"), "t.csv").unwrap();
    assert_eq!(headings(&t), ["", "Under glass"]);
    assert_eq!(t.rows.len(), 3);
}
