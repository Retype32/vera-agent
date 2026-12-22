//! Files whose name does not say what they are. All made up here.

use std::path::PathBuf;

use vera_core::grid::{sheets, Cell, Grid};

fn file(name: &str, bytes: &[u8]) -> PathBuf {
    let path = std::env::temp_dir().join(format!("vera-{}-{name}", std::process::id()));
    std::fs::write(&path, bytes).unwrap();
    path
}

fn text(grid: &Grid, row: usize, col: usize) -> &str {
    grid.rows[row][col].as_text().unwrap_or("")
}

#[test]
fn a_new_workbook_named_xls_or_csv_is_read() {
    let mut book = rust_xlsxwriter::Workbook::new();
    let sheet = book.add_worksheet();
    sheet.write(0, 0, "Herb").unwrap();
    sheet.write(1, 0, "Sorrel").unwrap();
    let bytes = book.save_to_buffer().unwrap();
    for name in ["new.xls", "new.csv"] {
        let path = file(name, &bytes);
        let grid = Grid::read(&path, None).unwrap();
        assert_eq!((text(&grid, 1, 0), grid.format.as_str()), ("Sorrel", "xlsx"));
        assert_eq!(sheets(&path).unwrap()[0].name.as_deref(), Some("Sheet1"));
        std::fs::remove_file(path).ok();
    }
}

#[test]
fn text_named_xls_is_read_as_text() {
    let path = file("text.xls", b"Herb\tSeeds\nSorrel\t12\n");
    let grid = Grid::read(&path, None).unwrap();
    assert_eq!((text(&grid, 1, 0), text(&grid, 1, 1)), ("Sorrel", "12"));
    assert_eq!(sheets(&path).unwrap()[0].name, None);
    std::fs::remove_file(path).ok();
}

#[test]
fn a_web_page_named_xls_is_refused_with_what_to_do() {
    let path = file("page.xls", b"\n<html><table><tr><td>Herb</td></tr></table></html>");
    let refused = Grid::read(&path, None).unwrap_err();
    std::fs::remove_file(path).ok();
    assert!(refused.contains("web page") && refused.contains("save it as .xlsx"), "{refused}");
}

#[test]
fn a_damaged_workbook_is_not_taken_for_text() {
    let path = file("damaged.xlsx", b"\x01\x02\x00\x00,\x00;\x00");
    assert!(Grid::read(&path, None).unwrap_err().contains("cannot open workbook"));
    std::fs::remove_file(path).ok();
}

#[test]
fn excels_unicode_text_is_read() {
    let mut bytes = vec![0xFF, 0xFE];
    bytes.extend("Βότανο\tSeeds\r\nΡίγανη\t12\r\n".encode_utf16().flat_map(u16::to_le_bytes));
    let grid = Grid::from_csv_bytes(&bytes).unwrap();
    assert_eq!(text(&grid, 1, 0), "Ρίγανη");
    assert_eq!(grid.rows[1][1], Cell::Text("12".into()));
}

#[test]
fn text_is_known_for_text_when_a_letter_is_cut_at_the_edge_of_what_is_looked_at() {
    // 512 bytes are looked at, and each Greek letter here is two bytes.
    let path = file("greek.xls", format!("Herb\tSeeds\n{}\t12\n", "ρ".repeat(400)).as_bytes());
    let grid = Grid::read(&path, None).unwrap();
    std::fs::remove_file(path).ok();
    assert_eq!(text(&grid, 1, 1), "12");
}
