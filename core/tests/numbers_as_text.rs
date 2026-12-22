//! Figures that a report writes as text: marks beside them, units, decimal commas, codes for
//! "no figure". A figure that stays text cannot be added up; one read by the wrong custom is
//! a thousand times too large or too small. All tables here are invented.

use vera_core::grid::Grid;
use vera_core::layout::{analyse, Table};

fn read(csv: &str) -> Table {
    analyse(&Grid::from_csv_bytes(csv.as_bytes()).unwrap(), "t.csv").unwrap()
}

/// A column's type and its values; a blank is "".
fn column(t: &Table, name: &str) -> (String, Vec<String>) {
    let at = t.layout.columns.iter().position(|c| c.name == name).expect("a column of that name");
    let values = t.rows.iter().map(|(_, r)| r[at].clone().unwrap_or_default()).collect();
    (t.layout.columns[at].kind.clone(), values)
}

fn is(kind: &str, values: &[&str]) -> (String, Vec<String>) {
    (kind.to_string(), values.iter().map(|v| v.to_string()).collect())
}

fn says(t: &Table, what: &str) -> bool {
    t.layout.warnings.iter().any(|w| w.contains(what))
}

#[test]
fn a_mark_beside_a_figure_does_not_make_it_a_word() {
    let t = read("Herb;Effect;Yield\nSorrel;0.41*;12\nLovage;1.7***;15 r\nTansy;-0.62†;18\nBorage;2.05 [b];21\n");
    assert_eq!(column(&t, "effect"), is("decimal", &["0.41", "1.7", "-0.62", "2.05"]));
    assert_eq!(column(&t, "yield"), is("int", &["12", "15", "18", "21"]));
    assert!(says(&t, "marks"), "{:?}", t.layout.warnings);
}

#[test]
fn a_letter_after_every_number_is_part_of_a_name() {
    assert_eq!(column(&read("Room,Beds\n12e,2\n14e,3\n15e,1\n17e,4\n"), "room").0, "text");
    assert_eq!(column(&read("Class,Pupils\n7A,21\n8A,23\n9A,19\n"), "class"), is("text", &["7A", "8A", "9A"]));
}

#[test]
fn a_nought_before_the_comma_makes_it_a_decimal_comma() {
    // Read as a thousands comma, 0,127 was 127.
    let t = read("Herb;Share\nSorrel;0,127\nLovage;0,348\nTansy;0,525\n");
    assert_eq!(column(&t, "share"), is("decimal", &["0.127", "0.348", "0.525"]));
}

#[test]
fn one_column_is_written_by_one_custom() {
    let t = read("Herb;Dose\nSorrel;12,5\nLovage;1,234\nTansy;8,75\n");
    assert_eq!(column(&t, "dose"), is("decimal", &["12.5", "1.234", "8.75"]));
    let t = read("Herb;Seeds\nSorrel;1.204.300\nLovage;1.234\nTansy;87\n");
    assert_eq!(column(&t, "seeds"), is("int", &["1204300", "1234", "87"]));
}

#[test]
fn a_column_that_does_not_say_follows_the_rest_of_the_sheet() {
    let t = read("Herb;Seeds;Price\nSorrel;1.204;3,50\nLovage;2.350;12,25\nTansy;8.700;4,10\nTotal;12.254;19,85\n");
    assert_eq!(column(&t, "seeds"), is("int", &["1204", "2350", "8700"]));
    assert_eq!(t.layout.totals[0].values["seeds"], "12254", "the printed total is read the same way");
    assert!(says(&t, "decimal comma"), "{:?}", t.layout.warnings);
}

#[test]
fn a_sheet_that_does_not_say_is_read_as_before() {
    let t = read("Herb;Seeds;Weight\nSorrel;1,204;1.204\nLovage;2,350;2.350\nTansy;8,700;8.700\n");
    assert_eq!(column(&t, "seeds").1, ["1204", "2350", "8700"]);
    assert_eq!(column(&t, "weight").1, ["1.204", "2.35", "8.7"]);
}

#[test]
fn a_list_of_codes_does_not_set_the_custom_for_the_sheet() {
    let t = read("Herb;Plots;Seeds\nSorrel;11,21;1,204\nLovage;all;2,350\nTansy;none left;8,700\n");
    assert_eq!(column(&t, "seeds").1, ["1204", "2350", "8700"]);
}

#[test]
fn a_unit_after_every_figure_is_taken_off_and_said() {
    let t = read("Herb,Share,Weight,Price\nSorrel,12%,3 kg,EUR 4.50\nLovage,30.5%,11 kg,EUR 6.00\nTansy,57.5%,8 kg,EUR 2.25\n");
    assert_eq!(column(&t, "share"), is("decimal", &["12", "30.5", "57.5"]));
    assert_eq!(column(&t, "weight"), is("int", &["3", "11", "8"]));
    assert_eq!(column(&t, "price"), is("decimal", &["4.5", "6", "2.25"]));
    assert!(says(&t, "'Weight' are in kg"), "{:?}", t.layout.warnings);
}

#[test]
fn different_units_in_one_column_stay_text() {
    let t = read("Herb,Price,Share\nSorrel,EUR 4,12%\nLovage,CHF 6,30\nTansy,EUR 2,57%\n");
    assert_eq!(column(&t, "price").0, "text", "euros and francs do not add up");
    assert_eq!(column(&t, "share").0, "text", "30 may be another kind of figure than 12%");
}

#[test]
fn codes_for_no_figure_are_blanks_among_figures() {
    let t = read("Herb,Found,Lost\nSorrel,14,3\nLovage,[c],E ..\nTansy,22,5\nBorage,tbc,#DIV/0!\nChervil,9,6\n");
    assert_eq!(column(&t, "found"), is("int", &["14", "", "22", "", "9"]));
    assert_eq!(column(&t, "lost"), is("int", &["3", "", "5", "", "6"]));
    assert!(says(&t, "blank, not as zero"), "{:?}", t.layout.warnings);
}

#[test]
fn codes_are_words_where_figures_are_few() {
    assert_eq!(column(&read("Herb,Risk\nSorrel,c\nLovage,c\nTansy,3\nBorage,c\n"), "risk").0, "text");
}

#[test]
fn a_limit_is_not_a_blank() {
    // The smallest value of all would be missing from "which is lowest?".
    assert_eq!(column(&read("Herb,P\nSorrel,0.04\nLovage,<0.001\nTansy,0.31\n"), "p").0, "text");
    assert_eq!(column(&read("Herb,Lead\nSorrel,4\nLovage,BLQ\nTansy,31\nBorage,9\n"), "lead").0, "text");
}

#[test]
fn two_numbers_with_a_space_between_are_not_one_number() {
    // An estimate and its error: 152 and 37, never 15237.
    assert_eq!(column(&read("Herb;Mean\nSorrel;152 37\nLovage;206 48\nTansy;98 12\n"), "mean").0, "text");
    let t = read("Herb;Seeds\nSorrel;1 204\nLovage;12 350\nTansy;1 008 700\n");
    assert_eq!(column(&t, "seeds").1, ["1204", "12350", "1008700"]);
}

#[test]
fn a_printed_minus_sign_is_a_minus() {
    let t = read("Herb,Change\nSorrel,\u{2212}4.5\nLovage,\u{2013}12\nTansy,3\n");
    assert_eq!(column(&t, "change"), is("decimal", &["-4.5", "-12", "3"]));
}

#[test]
fn an_error_in_brackets_under_a_starred_estimate_is_not_a_negative_number() {
    let t = read("Herb;Model\nSorrel;0.41***\n;(0.007)\nLovage;1.7*\n;(0.012)\nTansy;0.93\n;(0.31)\n");
    assert_eq!(column(&t, "model"), is("decimal", &["0.41", "", "1.7", "", "0.93", ""]));
    assert!(says(&t, "errors of the estimates"), "{:?}", t.layout.warnings);
    let t = read("Herb;Profit\nSorrel;410\nLovage;(12)\nTansy;(7)\n");
    assert_eq!(column(&t, "profit"), is("int", &["410", "-12", "-7"]), "without stars brackets are a loss");
}
