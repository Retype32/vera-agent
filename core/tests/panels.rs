//! One table printed in blocks: every block read, each row told apart by the block it is in.

use vera_core::grid::Grid;
use vera_core::layout::{analyse, Table};

fn read(csv: &str) -> Table {
    analyse(&Grid::from_csv_bytes(csv.as_bytes()).unwrap(), "t.csv").unwrap()
}

fn column<'a>(t: &'a Table, name: &str) -> Vec<&'a str> {
    let at = t.layout.columns.iter().position(|c| c.name == name).unwrap_or_else(|| panic!("no column {name}"));
    t.rows.iter().map(|(_, r)| r[at].as_deref().unwrap_or("")).collect()
}

// ---------------------------------------------- a total in every block --

#[test]
fn every_block_with_a_total_of_its_own_is_read() {
    let t = read(
        "Craft,Looms,Kilns\nHarbour side,,\nWeavers,41,7\nPotters,3,28\nTotal,44,35\n\
         Hill side,,\nWeavers,16,2\nPotters,5,9\nTotal,21,11\n",
    );
    assert_eq!(column(&t, "section"), ["Harbour side", "Harbour side", "Hill side", "Hill side"]);
    assert_eq!(column(&t, "looms"), ["41", "3", "16", "5"]);
    // Each total is checked against its own block, not against the whole table.
    let covers: Vec<_> = t.layout.totals.iter().map(|t| (t.kind.as_str(), t.covers)).collect();
    assert_eq!(covers, [("subtotal", Some((3, 4))), ("subtotal", Some((7, 8)))]);
}

#[test]
fn a_grand_total_after_the_blocks_is_still_the_grand_total() {
    let t = read(
        "Craft,Looms,Kilns\nHarbour side,,\nWeavers,41,7\nPotters,3,28\nTotal,44,35\n\
         Hill side,,\nWeavers,16,2\nPotters,5,9\nTotal,21,11\nGrand total,65,46\n",
    );
    let kinds: Vec<_> = t.layout.totals.iter().map(|t| t.kind.as_str()).collect();
    assert_eq!(kinds, ["subtotal", "subtotal", "grand"]);
    assert_eq!(t.rows.len(), 4);
}

#[test]
fn a_total_that_opens_its_block_is_a_row_of_it() {
    let t = read(
        "Craft,Looms,Kilns\nHarbour side,,\n\"Total, all crafts\",44,35\nWeavers,41,7\nPotters,3,28\n,,\n\
         Hill side,,\n\"Total, all crafts\",21,11\nWeavers,16,2\nPotters,5,9\n",
    );
    assert_eq!(column(&t, "looms"), ["44", "41", "3", "21", "16", "5"]);
    assert_eq!(column(&t, "section")[3..], ["Hill side"; 3]);
    assert!(t.layout.totals.is_empty());
}

#[test]
fn blocks_headed_by_their_own_total_need_no_section() {
    let t = read(
        "Group,Looms,Kilns\n\"Total, all ages\",60,40\nWeavers,41,12\nPotters,19,28\n,,\n\
         \"Total, over 40\",30,22\nWeavers,20,4\nPotters,10,18\n",
    );
    assert_eq!(column(&t, "looms"), ["60", "41", "19", "30", "20", "10"]);
}

#[test]
fn a_group_called_total_down_the_side_is_no_total() {
    let t = read(
        "Ware,Code,Buyer,2021,2022\nTotal,71,Ostrel,50,61\n,72,Pemly,20,22\n,,Total,70,83\n\
         Glazed,71,Ostrel,31,40\n,72,Pemly,12,9\n,,Total,43,49\n",
    );
    assert_eq!(column(&t, "ware"), ["Total", "Total", "Glazed", "Glazed"]);
    assert_eq!(column(&t, "n_2021"), ["50", "20", "31", "12"]);
    assert_eq!(t.layout.totals.len(), 2);
}

#[test]
fn a_recap_under_the_total_stays_out() {
    // The same figures again.
    let t = read("Shop,Sales,Tax\nArlo,10,1\nBrin,20,2\nTotal,30,3\n,,\nArlo,10,1\nBrin,20,2\n");
    assert_eq!(t.rows.len(), 2);
    // Another measure under a line that names it, while the first block has no name.
    let t = read("Shop,Sales,Tax\nArlo,10,1\nBrin,20,2\nTotal,30,3\nOrders,,\nArlo,3,4\nBrin,5,6\nTotal,8,10\n");
    assert_eq!(t.rows.len(), 2);
    assert!(t.layout.warnings.iter().any(|w| w.contains("rows 6 to 7") && w.contains("left out")), "{:?}", t.layout.warnings);
    // Nothing tells the second Arlo from the first.
    let t = read("Shop,Sales,Tax\nArlo,10,1\nBrin,20,2\nTotal,30,3\n,,\nArlo,3,4\nBrin,5,6\nTotal,8,10\n");
    assert_eq!(t.rows.len(), 2);
}

#[test]
fn one_total_over_several_currencies_still_ends_the_table() {
    let t = read("Shop,Unit,Sales\nArlo,EUR,10\nBrin,USD,20\nTotal,EUR,10\n,USD,20\n");
    assert_eq!(t.rows.len(), 2);
}
