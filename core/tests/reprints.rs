//! One table whose heading is printed again over every block: read as one table, each row with its block.

use vera_core::grid::Grid;
use vera_core::layout::{analyse, tables, Table};

fn grid(csv: &str) -> Grid {
    Grid::from_csv_bytes(csv.as_bytes()).unwrap()
}

fn read(csv: &str) -> Table {
    analyse(&grid(csv), "t.csv").unwrap()
}

fn column<'a>(t: &'a Table, name: &str) -> Vec<&'a str> {
    let at = t.layout.columns.iter().position(|c| c.name == name).unwrap_or_else(|| panic!("no column {name}"));
    t.rows.iter().map(|(_, r)| r[at].as_deref().unwrap_or("")).collect()
}

#[test]
fn a_name_in_the_corner_of_each_heading_is_the_block() {
    let t = read(
        "2031,Dyed,,Plain,\n,Bales,Rolls,Bales,Rolls\nWool,4,17,8,3\nFlax,6,25,1,9\n,,,,\n\
         2032,Dyed,,Plain,\n,Bales,Rolls,Bales,Rolls\nWool,5,18,7,2\nFlax,9,21,4,6\n",
    );
    assert_eq!(column(&t, "section"), ["2031", "2031", "2032", "2032"]);
    assert_eq!(column(&t, "column_a"), ["Wool", "Flax", "Wool", "Flax"]);
    assert_eq!(column(&t, "dyed_rolls"), ["17", "25", "18", "21"]);
}

#[test]
fn a_line_above_each_heading_is_the_block() {
    let t = read(
        "Cloth trial\nRun one\nYarn,Bales,Rolls\nWool,4,17\nFlax,6,25\n,,\n\
         Run two\nYarn,Bales,Rolls\nWool,5,18\nFlax,9,21\n",
    );
    assert_eq!(column(&t, "section"), ["Run one", "Run one", "Run two", "Run two"]);
    assert_eq!(column(&t, "bales"), ["4", "6", "5", "9"]);
}

#[test]
fn a_key_shared_by_the_lines_names_the_column() {
    let t = read("Mill: Upper\nYarn,Bales,Rolls\nWool,4,17\nFlax,6,25\n,,\nMill: Lower\nYarn,Bales,Rolls\nSilk,5,18\nJute,9,21\n");
    assert_eq!(column(&t, "mill"), ["Upper", "Upper", "Lower", "Lower"]);
}

#[test]
fn every_block_keeps_its_rows_after_a_total() {
    let t = read(
        "Run one\nYarn,Bales,Rolls\nWool,4,17\nFlax,6,25\nTotal,10,42\n,,\n\
         Run two\nYarn,Bales,Rolls\nWool,5,18\nFlax,9,21\nTotal,14,39\n",
    );
    assert_eq!(column(&t, "bales"), ["4", "6", "5", "9"]);
    let covers: Vec<_> = t.layout.totals.iter().map(|t| t.covers).collect();
    assert_eq!(covers, [Some((3, 4)), Some((9, 10))]);
}

#[test]
fn a_heading_printed_again_on_a_new_page_is_no_block() {
    let t = read(
        "Stock list\nYarn,Bales,Rolls\nWool,4,17\nFlax,6,25\nPage 2\nYarn,Bales,Rolls\nSilk,5,18\nJute,9,21\n",
    );
    assert_eq!(t.layout.columns.len(), 3);
    assert_eq!(t.rows.len(), 4);
}

#[test]
fn tables_about_other_things_stay_apart() {
    // Same measures, other rows: two tables, not two blocks.
    let g = grid("Shop,Bales,Rolls\nArlo,4,17\nBrin,6,25\n,,\nDriver,Bales,Rolls\nCato,5,18\nDena,9,21\n");
    assert_eq!(tables(&g, "t").unwrap().len(), 2);
    // Same years under other groups.
    let g = grid(
        ",Budget,,Spent,\n,2031,2032,2031,2032\nWool,4,17,8,3\nFlax,6,25,1,9\n,,,,\n\
         ,Ordered,,Paid,\n,2031,2032,2031,2032\nWool,5,18,7,2\nFlax,9,21,4,6\n",
    );
    assert_eq!(tables(&g, "t").unwrap().len(), 2);
}
