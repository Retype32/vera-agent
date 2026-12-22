//! Headings the reader once joined wrongly, cut short, or took from a row of data.
//! Every table here is made up.

use vera_core::grid::{Grid, Merge};
use vera_core::layout::{analyse, Table};

fn read(csv: &str, merges: &[(usize, usize, usize, usize)]) -> Table {
    let mut grid = Grid::from_csv_bytes(csv.as_bytes()).unwrap();
    grid.merges = merges.iter().map(|&(top, left, bottom, right)| Merge { top, left, bottom, right }).collect();
    analyse(&grid, "t.csv").unwrap()
}

fn heads(t: &Table) -> Vec<&str> {
    t.layout.columns.iter().map(|c| c.header.as_str()).collect()
}

fn names(t: &Table) -> Vec<&str> {
    t.layout.columns.iter().map(|c| c.name.as_str()).collect()
}

// ------------------------------------------------------- names cut to length --

#[test]
fn a_long_name_keeps_the_words_that_tell_it_from_its_neighbours() {
    let t = read(
        "Harbour,Boats kept at the harbour through the winter,,,\n\
         ,Share of boats that were repaired before the season,Share of boats that were painted before the season,\
         Share of boats that were not insured before the season,Share of boats that were sold before the season\n\
         Lowmere,1,2,3,4\nSandhope,5,6,7,8\nTarn,9,10,11,12\n",
        &[(0, 1, 0, 4), (0, 0, 1, 0)],
    );
    let names = names(&t);
    assert!(names.iter().all(|n| n.len() <= 56), "{names:?}");
    for (name, word) in names[1..].iter().zip(["repaired", "painted", "not_insured", "sold"]) {
        assert!(name.contains(word), "{name} has lost '{word}'");
    }
    let whole = heads(&t)[1].to_lowercase();
    assert!(names[1].split('_').all(|w| whole.split(' ').any(|h| h == w)), "a word was cut: {}", names[1]);
}

#[test]
fn a_long_name_keeps_its_own_heading_and_its_numbers() {
    let t = read(
        "Harbour,2031 survey of the working boats kept in the northern and southern harbours,,\n\
         ,Crewed for 5 to 9 days,Crewed for 10 to 14 days,Not crewed\nLowmere,1,2,3\nSandhope,5,6,7\nTarn,9,10,11\n",
        &[(0, 1, 0, 3), (0, 0, 1, 0)],
    );
    let names = names(&t);
    assert!(names[1].starts_with("n_2031_") && names[1].ends_with("5_to_9_days"), "{names:?}");
    assert!(names[2].ends_with("10_to_14_days") && names[3].ends_with("not_crewed"), "{names:?}");
}

#[test]
fn a_long_name_is_never_cut_down_to_fit_two_columns() {
    let t = read(
        "Task,Average hours a day spent on tasks around the harbour,,,,,\n\
         ,Married skippers,,Married deckhands,,Single skippers,\n\
         ,Working full time,Working part time,Working full time,Working part time,Working full time,Working part time\n\
         Nets,1,2,3,4,5,6\nPaint,2,3,4,5,6,7\nRopes,3,4,5,6,7,8\n",
        &[(0, 0, 2, 0), (0, 1, 0, 6), (1, 1, 1, 2), (1, 3, 1, 4), (1, 5, 1, 6)],
    );
    let names = names(&t);
    assert!(names[1].contains("married") && names[1].contains("skippers"), "{names:?}");
    assert!(names[3].contains("deckhands") && names[5].contains("single"), "{names:?}");
}

// ---------------------------------------------------- which rows are heading --

#[test]
fn names_merged_down_say_how_deep_the_heading_is() {
    // The middle row holds one word, which alone would not pass for a row of names.
    let t = read(
        "Feed,Unit,Trials,Dry,,Soaked,,Source\n,,,,,(overnight),,\n,,,50g,80g,50g,80g,\n\
         Oats,g,6,1,2,3,4,a\nBarley,g,7,2,3,4,5,b\nPeas,g,8,3,4,5,6,c\n",
        &[(0, 0, 2, 0), (0, 1, 2, 1), (0, 2, 2, 2), (0, 3, 1, 4), (0, 5, 0, 6), (1, 5, 1, 6), (0, 7, 2, 7)],
    );
    assert_eq!(heads(&t)[3..7], ["Dry 50g", "Dry 80g", "Soaked (overnight) 50g", "Soaked (overnight) 80g"]);
    assert_eq!((t.layout.header_row, t.rows.len()), (3, 3));
}

#[test]
fn a_label_merged_down_its_rows_is_not_part_of_the_heading() {
    let t = read(
        "Yard,Kind,Count\nEast,Sloop,4\n,Ketch,5\nWest,Sloop,6\n,Ketch,7\n",
        &[(1, 0, 2, 0), (3, 0, 4, 0)],
    );
    assert_eq!((t.layout.header_row, t.rows.len()), (1, 4));
}

#[test]
fn a_box_of_key_lines_above_the_table_is_not_part_of_its_heading() {
    let t = read(
        "Skipper:,,,Week:,\nR. Holm,,,3 to 9 May,\nDay,Trip,Berth,Fares,Fuel\nMon,1,B2,40,9\nTue,2,B3,55,8\nWed,3,B2,61,7\n",
        &[(0, 3, 0, 4), (1, 3, 1, 4)],
    );
    assert_eq!(heads(&t), ["Day", "Trip", "Berth", "Fares", "Fuel"]);
    // Where the names repeat, a group that ends in a colon still tells them apart.
    let t = read(
        "Berth,Change over:,,Change since:,\n,May,June,May,June\nB1,1,2,3,4\nB2,2,3,4,5\nB3,3,4,5,6\n",
        &[(0, 1, 0, 2), (0, 3, 0, 4)],
    );
    assert_eq!(heads(&t)[1..3], ["Change over: May", "Change over: June"]);
}

#[test]
fn a_row_that_says_one_thing_in_every_column_is_data() {
    let t = read(
        ",,Spring,Summer,Autumn,Winter\nDock 1,Tenant,Holm Ltd,Holm Ltd,Holm Ltd,Holm Ltd\n,Cargo,Salt,Salt,Salt,Salt\n,Tons,71,64,88,93\n\
         Dock 2,Tenant,Varn Co,Varn Co,Varn Co,Varn Co\n,Cargo,Tar,Tar,Tar,Tar\n,Tons,57,49,66,72\n",
        &[(1, 0, 3, 0), (4, 0, 6, 0)],
    );
    assert_eq!(heads(&t)[2..], ["Spring", "Summer", "Autumn", "Winter"]);
    assert_eq!((t.layout.header_row, t.rows.len()), (1, 6));
    // A row of units, or one measure under each of several groups, is still a heading.
    let t = read(
        "Berth,North,South,West\n,Boats,Boats,Boats\nB1,1,2,3\nB2,2,3,4\nB3,3,4,5\n", &[(0, 0, 1, 0)],
    );
    assert_eq!(heads(&t), ["Berth", "North Boats", "South Boats", "West Boats"]);
}

#[test]
fn numbers_that_count_up_from_one_can_name_columns() {
    let t = read(
        "Rower,Boat,1,2,3,4,5,6\nAnn,Red,81,77,92,68,85,79\nBea,Red,74,88,69,95,71,83\nCy,Blue,66,91,87,73,94,62\nDi,Blue,89,65,78,84,67,96\n", &[],
    );
    assert_eq!(heads(&t), ["Rower", "Boat", "1", "2", "3", "4", "5", "6"]);
    assert_eq!(t.rows.len(), 4);
    // Under a row of names they are only the numbers of the columns.
    let t = read("Berth,May,June,July,August\nB1,1,2,3,4\nB2,9,3,5,5\nB3,3,4,8,6\n", &[]);
    assert_eq!((t.layout.header_row, t.rows.len()), (1, 3));
}

#[test]
fn age_bands_can_name_columns() {
    let t = read(
        "Complaint,All,Under 5,5–9,10–14,15–19\nCough,100,10,20,30,40\nFever,90,9,18,27,36\nRash,50,5,10,15,20\n", &[],
    );
    assert_eq!(heads(&t), ["Complaint", "All", "Under 5", "5–9", "10–14", "15–19"]);
    assert_eq!(t.rows.len(), 3);
}

#[test]
fn the_name_of_the_row_labels_can_stand_under_the_word_for_the_years() {
    let t = read(
        "Time period,2031,2032,2033\nHarbour,,,\nLowmere,1.5,2.5,3.5\nSandhope,2.5,3.5,4.5\nTarn,3.5,4.5,5.5\n", &[],
    );
    assert_eq!(heads(&t), ["Harbour", "2031", "2032", "2033"]);
    assert_eq!(t.rows.len(), 3);
    // A year in the rows is what the word says, and the lone label is a section.
    let t = read("Year,Boats,Crew\nNorth,,\n2031,4,9\n2032,5,8\nSouth,,\n2031,6,7\n2032,7,6\n", &[]);
    assert_eq!(heads(&t), ["Section", "Year", "Boats", "Crew"]);
}

#[test]
fn a_table_without_a_heading_keeps_its_first_row() {
    let t = read("Quay report,\n,\nRopes sold,46\nNets sold,39\nSails sold,52\nOars sold,63\n", &[]);
    assert_eq!(names(&t), ["column_a", "column_b"]);
    assert_eq!(t.rows.len(), 4);
    assert_eq!(t.layout.header_row, 2);
    assert!(t.layout.warnings.iter().any(|w| w.contains("no heading")), "{:?}", t.layout.warnings);
    // A label that stands over the figures names them, and rows above the one first taken come back.
    let t = read(
        ",,Boats seen\n,EVERY PORT,1010\nHull,1-2 masts high,260\n,3-4 masts high,270\n,5-6 masts high,240\n,7-8 masts high,240\n", &[],
    );
    assert_eq!(names(&t), ["column_b", "boats_seen"]);
    assert_eq!(t.rows.len(), 5);
    // From the very first row of the sheet.
    let t = read("Ropes sold,46\nNets sold,39\nSails sold,52\nOars sold,63\n", &[]);
    assert_eq!((t.layout.header_row, t.rows.len()), (0, 4));
    // One year among names is a name.
    let t = read("Berth,Kind,2031\nB1,Sloop,4\nB2,Ketch,5\nB3,Sloop,6\n", &[]);
    assert_eq!((t.layout.header_row, t.rows.len()), (1, 3));
}

#[test]
fn a_name_in_a_middle_row_stops_where_the_next_group_begins() {
    let t = read(
        "Timber,Upper yard,,,Lower yard,,,Order for:\n,,,net,,,net,\n,2031,2032,gain,2031,2032,gain,2026\n\
         Oak,512,547,35,268,251,-17,900\nAsh,433,419,-14,376,390,14,800\nElm,625,688,63,157,149,-8,700\n",
        &[],
    );
    assert_eq!(
        heads(&t),
        ["Timber", "Upper yard 2031", "Upper yard 2032", "Upper yard net gain", "Lower yard 2031", "Lower yard 2032",
         "Lower yard net gain", "Order for: 2026"]
    );
    assert_eq!((t.layout.header_row, t.rows.len()), (3, 3));
}

#[test]
fn a_row_of_withheld_figures_does_not_hide_the_heading_far_above_it() {
    let mut csv = "Catch by harbour\n\n,,May NOTE,June NOTE,July NOTE,August NOTE,Season\n\nAll harbours,1,900,800,700,600,3000\n\n".to_string();
    for i in 0..12 {
        csv += &format!("Port {i},{i},{},{},{},{},{}\n", 10 + i, 20 + i, 30 + i, 40 + i, 90 + i);
        csv += &format!("Quay {i},{i},c,c,c,c,c\n");
    }
    let t = read(&csv.replace("NOTE", &"as landed and weighed at the quay before noon ".repeat(2)), &[]);
    assert!(heads(&t)[2].starts_with("May as landed") && heads(&t)[6] == "Season", "{:?}", heads(&t));
    assert_eq!((t.layout.header_row, t.rows.len()), (3, 25));
}

#[test]
fn names_right_above_a_first_row_with_a_number_are_its_heading() {
    let t = read("Crew list,,,,,\nNo.,,Skipper,,,\n1,Holm,Varn,Lowmere,North,Ann\n2,Okell,Rusk,Tarn,South,Bea\n3,Pell,Daunt,Eskby,West,Cy\n", &[]);
    assert_eq!(t.layout.header_row, 2);
    assert_eq!((heads(&t)[0], t.rows.len()), ("No.", 3));
}
