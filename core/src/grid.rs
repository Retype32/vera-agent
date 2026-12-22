//! Reading a report file into a grid of raw cells.
//!
//! Nothing is interpreted here: a cell is what the file says it is. Text that looks
//! like a number or a date is recognised later, column by column, in `layout`.

use std::fs::File;
use std::io::{BufReader, Read, Seek, Write};
use std::path::Path;

use calamine::{open_workbook_auto, Data, DataRef, Reader, Sheets, Xls, Xlsx, XlsxError};
use chrono::{NaiveDate, NaiveDateTime};

use crate::opening;

#[derive(Debug, Clone, PartialEq)]
pub enum Cell {
    Empty,
    Text(String),
    Num(f64),
    Date(NaiveDate),
    DateTime(NaiveDateTime),
    Bool(bool),
}

impl Cell {
    pub fn is_empty(&self) -> bool {
        matches!(self, Cell::Empty)
    }

    pub fn as_text(&self) -> Option<&str> {
        match self {
            Cell::Text(s) => Some(s),
            _ => None,
        }
    }
}

/// The most cells a grid may lay out, blanks included. A file of a few kilobytes can place
/// one cell in each far corner of a sheet and so ask for hundreds of gigabytes.
const MAX_CELLS: usize = 25_000_000;

/// The most bytes a workbook may unpack to. xlsx, xlsb and ods files are zip archives, and a
/// crafted one of 3 MB unpacks to 3 GB. Real workbooks grow about tenfold.
const MAX_UNPACKED: u64 = 1_000_000_000;

/// Refuse an archive that unpacks to more than `limit` bytes. It is unpacked and counted, part
/// by part and without keeping any of it, because the size an archive states can be made up.
fn unpacks_within(path: &Path, limit: u64) -> Result<(), String> {
    let file = File::open(path).map_err(|e| format!("cannot read file: {e}"))?;
    // An old xls file is no archive; a damaged one gets its error from the workbook reader.
    let Ok(mut archive) = zip::ZipArchive::new(BufReader::new(file)) else {
        return Ok(());
    };
    let mut total = 0;
    for i in 0..archive.len() {
        let Ok(part) = archive.by_index(i) else { continue };
        // A part that breaks off is counted as far as it goes.
        let mut counted = Counted(0);
        let _ = std::io::copy(&mut part.take(limit - total + 1), &mut counted);
        total += counted.0;
        if total > limit {
            return Err(format!(
                "the workbook unpacks to more than {} MB, more than Vera reads. If it is a real report, \
                 save the sheet you need as CSV",
                grouped((limit / 1_000_000) as usize)
            ));
        }
    }
    Ok(())
}

/// Counts the bytes written to it and forgets them.
struct Counted(u64);

impl Write for Counted {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        self.0 += bytes.len() as u64;
        Ok(bytes.len())
    }

    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

/// Every workbook is opened here, after its size has been checked.
fn open_workbook(path: &Path, ending: &str) -> Result<Sheets<BufReader<File>>, String> {
    unpacks_within(path, MAX_UNPACKED)?;
    let file = || File::open(path).map(BufReader::new).map_err(|e| format!("cannot read file: {e}"));
    match ending {
        "xls" => Xls::new(file()?).map(Sheets::Xls).map_err(|e| format!("cannot open workbook: {e}")),
        "xlsx" => Xlsx::new(file()?).map(Sheets::Xlsx).map_err(|e| format!("cannot open workbook: {e}")),
        _ => open_workbook_auto(path).map_err(|e| format!("cannot open workbook: {e}")),
    }
}

/// Refuse a grid too large to lay out, before any memory is asked for.
fn fits(rows: usize, cols: usize, what: &str) -> Result<(), String> {
    if rows.saturating_mul(cols) <= MAX_CELLS {
        return Ok(());
    }
    Err(format!(
        "{what} spreads over {} rows by {} columns, more than Vera can lay out ({} cells at most). \
         Often a single stray cell far from the table is the cause: delete the empty rows and columns \
         around the table and save the file again",
        grouped(rows),
        grouped(cols),
        grouped(MAX_CELLS)
    ))
}

/// 1048576 as "1,048,576".
fn grouped(n: usize) -> String {
    let digits = n.to_string();
    let mut out = String::new();
    for (i, d) in digits.chars().enumerate() {
        if i > 0 && (digits.len() - i).is_multiple_of(3) {
            out.push(',');
        }
        out.push(d);
    }
    out
}

/// How many cells of a sheet are filled, and the last row and column they reach, counted
/// from 1.
#[derive(Debug, Default)]
struct Extent {
    filled: usize,
    rows: usize,
    cols: usize,
}

impl Extent {
    fn add(&mut self, row: u32, col: u32) {
        self.filled += 1;
        self.rows = self.rows.max(row as usize + 1);
        self.cols = self.cols.max(col as usize + 1);
    }
}

/// Measure a sheet without laying it out. The xlsx and xlsb readers hand over one cell at a
/// time. An xls sheet is at most 65,536 rows by 256 columns, and the ods reader has a limit
/// of its own, so those two can be read whole.
fn extent<R: Read + Seek>(book: &mut Sheets<R>, name: &str) -> Result<Extent, String> {
    let mut found = Extent::default();
    match book {
        Sheets::Xlsx(b) => {
            let mut cells = match b.worksheet_cells_reader(name) {
                Ok(cells) => cells,
                // A chart on a sheet of its own holds no cells.
                Err(XlsxError::NotAWorksheet(_)) => return Ok(found),
                Err(e) => return Err(e.to_string()),
            };
            while let Some(cell) = cells.next_cell().map_err(|e| e.to_string())? {
                if !matches!(cell.get_value(), DataRef::Empty) {
                    let (row, col) = cell.get_position();
                    found.add(row, col);
                }
            }
        }
        Sheets::Xlsb(b) => {
            let mut cells = b.worksheet_cells_reader(name).map_err(|e| e.to_string())?;
            while let Some(cell) = cells.next_cell().map_err(|e| e.to_string())? {
                if !matches!(cell.get_value(), DataRef::Empty) {
                    let (row, col) = cell.get_position();
                    found.add(row, col);
                }
            }
        }
        _ => {
            let range = book.worksheet_range(name).map_err(|e| e.to_string())?;
            let (row0, col0) = range.start().unwrap_or((0, 0));
            for (r, c, cell) in range.cells() {
                if !matches!(cell, Data::Empty) {
                    found.add(row0 + r as u32, col0 + c as u32);
                }
            }
        }
    }
    Ok(found)
}

/// One sheet of a file and how many cells in it are filled.
#[derive(Debug, Clone, serde::Serialize)]
pub struct SheetInfo {
    /// The sheet's name; `None` for a CSV, which has one unnamed sheet.
    pub name: Option<String>,
    pub filled: usize,
}

/// The sheets of a file, in the order the workbook lists them. A workbook can hold
/// several reports, one per sheet; this is how a caller finds them all.
pub fn sheets(path: &Path) -> Result<Vec<SheetInfo>, String> {
    let ext = path.extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase();
    let ext = opening::true_ending(path, &ext)?;
    if !matches!(ext.as_str(), "xlsx" | "xlsm" | "xls" | "xlsb" | "ods") {
        let grid = Grid::read(path, None)?;
        let filled = grid.rows.iter().flatten().filter(|c| !c.is_empty()).count();
        return Ok(vec![SheetInfo { name: None, filled }]);
    }
    let mut book = open_workbook(path, &ext)?;
    let names = book.sheet_names().to_vec();
    Ok(names
        .into_iter()
        .map(|name| {
            let filled = extent(&mut book, &name).map_or(0, |e| e.filled);
            SheetInfo { name: Some(name), filled }
        })
        .collect())
}

#[derive(Debug, Clone)]
pub struct Grid {
    /// Rows of equal width. `rows[0]` is row 1 of the file.
    pub rows: Vec<Vec<Cell>>,
    pub sheet: Option<String>,
    /// "xlsx", "xls", "ods", "csv".
    pub format: String,
    /// Cells the file says are merged into one. The first holds the text, the others are
    /// empty. A CSV cannot say this, so there it is worked out from the blanks.
    pub merges: Vec<Merge>,
}

/// A block of merged cells: first and last row and column, counted from 0.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Merge {
    pub top: usize,
    pub left: usize,
    pub bottom: usize,
    pub right: usize,
}

impl Merge {
    pub fn covers(&self, row: usize, col: usize) -> bool {
        (self.top..=self.bottom).contains(&row) && (self.left..=self.right).contains(&col)
    }
}

impl Grid {
    pub fn width(&self) -> usize {
        self.rows.first().map_or(0, Vec::len)
    }

    fn square(mut rows: Vec<Vec<Cell>>, sheet: Option<String>, format: &str) -> Result<Grid, String> {
        let width = rows.iter().map(Vec::len).max().unwrap_or(0);
        fits(rows.len(), width, "the report")?;
        for row in &mut rows {
            row.resize(width, Cell::Empty);
        }
        Ok(Grid { rows, sheet, format: format.to_string(), merges: Vec::new() })
    }

    /// Read a file, choosing the reader from its extension.
    pub fn read(path: &Path, sheet: Option<&str>) -> Result<Grid, String> {
        let ext = path
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let ext = opening::true_ending(path, &ext)?;
        match ext.as_str() {
            "csv" | "tsv" | "txt" => {
                if let Some(wanted) = sheet {
                    return Err(format!("no sheet named '{wanted}': a .{ext} file is one table without sheets"));
                }
                let bytes = std::fs::read(path).map_err(|e| format!("cannot read file: {e}"))?;
                Grid::from_csv_bytes(&bytes)
            }
            "xlsx" | "xlsm" | "xls" | "xlsb" | "ods" => Grid::read_workbook(path, sheet, &ext),
            other => Err(format!(
                "unsupported file type '.{other}' (supported: xlsx, xls, ods, csv)"
            )),
        }
    }

    fn read_workbook(path: &Path, sheet: Option<&str>, ext: &str) -> Result<Grid, String> {
        let mut book = open_workbook(path, ext)?;
        let names = book.sheet_names().to_vec();
        if names.is_empty() {
            return Err("the workbook has no sheets".into());
        }
        let chosen = match sheet {
            Some(wanted) => names
                .iter()
                .find(|n| n.eq_ignore_ascii_case(wanted))
                .cloned()
                .ok_or_else(|| format!("no sheet named '{wanted}' (sheets: {})", names.join(", ")))?,
            None => {
                // The sheet with the most filled cells is taken as the report.
                let mut best = (names[0].clone(), 0usize);
                for name in &names {
                    let filled = extent(&mut book, name).map_or(0, |e| e.filled);
                    if filled > best.1 {
                        best = (name.clone(), filled);
                    }
                }
                best.0
            }
        };
        let reach = extent(&mut book, &chosen).map_err(|e| format!("cannot read sheet '{chosen}': {e}"))?;
        fits(reach.rows, reach.cols, &format!("the sheet '{chosen}'"))?;
        let range = book
            .worksheet_range(&chosen)
            .map_err(|e| format!("cannot read sheet '{chosen}': {e}"))?;
        // A range starts at the first used cell; pad so that grid row 0 is file row 1.
        let (row0, col0) = range.start().map_or((0, 0), |(r, c)| (r as usize, c as usize));
        let mut rows: Vec<Vec<Cell>> = vec![Vec::new(); row0];
        for raw in range.rows() {
            let mut row = vec![Cell::Empty; col0];
            row.extend(raw.iter().map(convert));
            rows.push(row);
        }
        // A file whose merged cells cannot be listed is still read, as if it had none.
        let listed = match &mut book {
            Sheets::Xlsx(b) => b.merge_cells_by_sheet_name(&chosen).unwrap_or_default(),
            Sheets::Xls(b) => b.merge_cells_by_sheet_name(&chosen).unwrap_or_default(),
            _ => Vec::new(),
        };
        let mut grid = Grid::square(rows, Some(chosen), ext)?;
        let (height, width) = (grid.rows.len(), grid.width());
        grid.merges = listed
            .iter()
            .filter(|d| (d.start.0 as usize) < height && (d.start.1 as usize) < width)
            .map(|d| Merge {
                top: d.start.0 as usize,
                left: d.start.1 as usize,
                bottom: (d.end.0 as usize).min(height - 1),
                right: (d.end.1 as usize).min(width - 1),
            })
            .collect();
        Ok(grid)
    }

    /// The same sheet with everything outside the given rows and columns left empty, so
    /// that what is kept is still at its own row number and column letter.
    pub fn only(&self, rows: std::ops::Range<usize>, cols: std::ops::Range<usize>) -> Grid {
        let mut kept = self.clone();
        for (r, row) in kept.rows.iter_mut().enumerate() {
            for (c, cell) in row.iter_mut().enumerate() {
                if !rows.contains(&r) || !cols.contains(&c) {
                    *cell = Cell::Empty;
                }
            }
        }
        kept.merges.retain(|m| rows.contains(&m.top) && cols.contains(&m.left));
        kept
    }

    pub fn from_csv_bytes(bytes: &[u8]) -> Result<Grid, String> {
        let text = opening::decoded(bytes);
        Grid::parse_csv(&text)
    }

    /// The grid of a CSV known to be sound, for tests.
    #[cfg(test)]
    pub fn from_csv_str(text: &str) -> Grid {
        Grid::parse_csv(text).expect("a CSV that can be read")
    }

    fn parse_csv(text: &str) -> Result<Grid, String> {
        let delimiter = sniff_delimiter(text);
        // One record per line of the file, so that a row's number is its line. A quoted
        // field may run over several lines: those lines are one record, and the lines it
        // ran over stay as empty rows.
        let mut rows: Vec<Vec<Cell>> = Vec::new();
        let mut pending = String::new();
        let mut extra_lines = 0usize;
        let mut quoted = false;
        for line in text.split('\n') {
            let line = line.strip_suffix('\r').unwrap_or(line);
            if !quoted {
                pending.push_str(line);
            } else {
                pending.push('\n');
                pending.push_str(line);
                extra_lines += 1;
            }
            quoted = ends_inside_quotes(line, delimiter, quoted);
            if quoted {
                continue;
            }
            let row = record(&pending, delimiter);
            rows.push(row);
            rows.extend(std::iter::repeat_n(Vec::new(), extra_lines));
            pending.clear();
            extra_lines = 0;
        }
        if quoted {
            // Taken as one long field, every line after the quote would vanish without a word.
            return Err(format!(
                "a quotation mark opened on line {} is never closed, so where that field ends is not known",
                rows.len() + 1
            ));
        }
        while rows.last().is_some_and(|r| r.iter().all(Cell::is_empty)) {
            rows.pop();
        }
        Grid::square(rows, None, "csv")
    }
}

fn convert(data: &Data) -> Cell {
    match data {
        Data::Empty | Data::Error(_) => Cell::Empty,
        Data::Int(i) => Cell::Num(*i as f64),
        Data::Float(f) => Cell::Num(*f),
        Data::Bool(b) => Cell::Bool(*b),
        Data::String(s) | Data::DateTimeIso(s) | Data::DurationIso(s) => {
            let t = s.trim();
            if t.is_empty() {
                Cell::Empty
            } else {
                Cell::Text(t.to_string())
            }
        }
        Data::DateTime(dt) => {
            if dt.is_duration() {
                return Cell::Num(dt.as_f64());
            }
            match dt.as_datetime() {
                Some(v) if v.time() == chrono::NaiveTime::MIN => Cell::Date(v.date()),
                Some(v) => Cell::DateTime(v),
                None => Cell::Num(dt.as_f64()),
            }
        }
    }
}

/// The cells of one record. Setting up the CSV reader takes far longer than one line does, so
/// a line without quotes, which is nearly every line, is split directly.
fn record(text: &str, delimiter: u8) -> Vec<Cell> {
    let cell = |field: &str| match field.trim() {
        "" => Cell::Empty,
        t => Cell::Text(t.to_string()),
    };
    if text.is_empty() {
        return Vec::new();
    }
    if !text.contains(['"', '\r']) {
        return text.split(delimiter as char).map(cell).collect();
    }
    let mut reader = csv::ReaderBuilder::new()
        .has_headers(false)
        .flexible(true)
        .delimiter(delimiter)
        .from_reader(text.as_bytes());
    match reader.records().next() {
        Some(Ok(record)) => record.iter().map(cell).collect(),
        _ => Vec::new(),
    }
}

/// Does a line end inside a quoted field? `quoted` says whether it began inside one. As in
/// the CSV reader, a quote opens a field only as its first character, so the inch mark in
/// `19" screen` opens nothing, and a doubled quote inside a field does not close it.
fn ends_inside_quotes(line: &str, delimiter: u8, mut quoted: bool) -> bool {
    let bytes = line.as_bytes();
    let mut field_start = !quoted;
    let mut i = 0;
    while i < bytes.len() {
        let byte = bytes[i];
        if quoted {
            if byte == b'"' {
                if bytes.get(i + 1) == Some(&b'"') {
                    i += 1;
                } else {
                    quoted = false;
                }
            }
            field_start = false;
        } else if byte == b'"' && field_start {
            quoted = true;
        } else {
            field_start = byte == delimiter;
        }
        i += 1;
    }
    quoted
}

/// The delimiter that splits the most lines into the same number of fields.
fn sniff_delimiter(text: &str) -> u8 {
    let lines: Vec<&str> = text.lines().filter(|l| !l.trim().is_empty()).take(60).collect();
    let mut best = (b',', 0usize);
    for candidate in *b",;\t|" {
        let counts: Vec<usize> = lines
            .iter()
            .map(|l| count_outside_quotes(l, candidate as char))
            .collect();
        // Score: the most common non-zero count, weighted by how many lines share it.
        let mut score = 0;
        for &c in &counts {
            if c == 0 {
                continue;
            }
            let same = counts.iter().filter(|&&x| x == c).count();
            score = score.max(same * c.min(50));
        }
        if score > best.1 {
            best = (candidate, score);
        }
    }
    best.0
}

fn count_outside_quotes(line: &str, delimiter: char) -> usize {
    let mut quoted = false;
    let mut count = 0;
    for ch in line.chars() {
        if ch == '"' {
            quoted = !quoted;
        } else if ch == delimiter && !quoted {
            count += 1;
        }
    }
    count
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_csv_is_one_unnamed_sheet() {
        let path = std::env::temp_dir().join(format!("vera-sheets-{}.csv", std::process::id()));
        std::fs::write(&path, "a,b\n1,2\n").unwrap();
        let found = sheets(&path).unwrap();
        std::fs::remove_file(&path).ok();
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].name, None);
        assert_eq!(found[0].filled, 4);
    }

    #[test]
    fn sniffs_semicolons_and_keeps_quoted_commas() {
        let grid = Grid::from_csv_str("name;amount\n\"Smith, J\";1,50\nLee;2,00\n");
        assert_eq!(grid.width(), 2);
        assert_eq!(grid.rows[1][0], Cell::Text("Smith, J".into()));
        assert_eq!(grid.rows[1][1], Cell::Text("1,50".into()));
    }

    #[test]
    fn blank_lines_keep_their_place() {
        let grid = Grid::from_csv_str("Title\n\n\na,b\n1,2\n");
        assert_eq!(grid.rows.len(), 5);
        assert!(grid.rows[1].iter().all(Cell::is_empty));
        assert_eq!(grid.rows[3][0], Cell::Text("a".into()));
    }

    #[test]
    fn a_quoted_field_may_run_over_lines() {
        let grid = Grid::from_csv_str("a,b\n\"one\ntwo\",2\n3,4\n");
        assert_eq!(grid.rows.len(), 4);
        assert_eq!(grid.rows[1][0], Cell::Text("one\ntwo".into()));
        assert_eq!(grid.rows[3][0], Cell::Text("3".into()), "the next record is on file line 4");
    }

    #[test]
    fn ragged_rows_are_squared() {
        let grid = Grid::from_csv_str("Report\n\na,b,c\n1,2,3\n");
        assert_eq!(grid.width(), 3);
        assert!(grid.rows[0][2].is_empty());
    }

    fn saved(name: &str, book: &mut rust_xlsxwriter::Workbook) -> std::path::PathBuf {
        let path = std::env::temp_dir().join(format!("vera-{name}-{}.xlsx", std::process::id()));
        book.save(&path).unwrap();
        path
    }

    #[test]
    fn a_sheet_with_two_far_corners_is_refused_before_it_is_laid_out() {
        let mut book = rust_xlsxwriter::Workbook::new();
        let sheet = book.add_worksheet();
        sheet.write(0, 0, "a").unwrap();
        sheet.write(1_048_575, 16_383, "z").unwrap();
        let path = saved("corners", &mut book);
        let refused = Grid::read(&path, None).unwrap_err();
        let listed = sheets(&path).unwrap();
        std::fs::remove_file(&path).ok();
        assert!(refused.contains("1,048,576 rows by 16,384 columns"), "{refused}");
        assert_eq!(listed[0].filled, 2, "the sheet can still be listed");
    }

    #[test]
    fn a_far_cell_on_one_sheet_does_not_block_the_others() {
        let mut book = rust_xlsxwriter::Workbook::new();
        let good = book.add_worksheet().set_name("Sales").unwrap();
        for r in 0..4 {
            good.write(r, 0, "x").unwrap();
        }
        let bad = book.add_worksheet().set_name("Stray").unwrap();
        bad.write(1_048_575, 16_383, "z").unwrap();
        let path = saved("stray", &mut book);
        let grid = Grid::read(&path, None).unwrap();
        let refused = Grid::read(&path, Some("Stray")).unwrap_err();
        std::fs::remove_file(&path).ok();
        assert_eq!(grid.sheet.as_deref(), Some("Sales"));
        assert!(refused.contains("'Stray'"), "one far cell alone is padded out from A1: {refused}");
    }

    #[test]
    fn a_csv_with_one_very_wide_line_is_refused() {
        let text = format!("{}\n{}", ",".repeat(10_400), "x\n".repeat(2_500));
        let refused = Grid::from_csv_bytes(text.as_bytes()).unwrap_err();
        assert!(refused.contains("rows by 10,401 columns"), "{refused}");
    }

    #[test]
    fn a_quote_that_never_closes_is_refused_quickly() {
        // Read as one endless field, every row after it would vanish without a word.
        let text = format!("a,b\n\"lost,1\n{}", "x,2\n".repeat(200_000));
        let started = std::time::Instant::now();
        let refused = Grid::from_csv_bytes(text.as_bytes()).unwrap_err();
        assert!(refused.contains("line 2"), "{refused}");
        assert!(started.elapsed().as_secs() < 5);
    }

    #[test]
    fn an_inch_mark_inside_a_field_is_not_an_opening_quote() {
        let grid = Grid::from_csv_str("item,qty\n19\" screen,2\nmouse,3\n");
        assert_eq!(grid.rows.len(), 3);
        assert_eq!(grid.rows[1][0], Cell::Text("19\" screen".into()));
        assert_eq!(grid.rows[2][1], Cell::Text("3".into()));
    }

    #[test]
    fn a_doubled_quote_does_not_close_a_field() {
        let grid = Grid::from_csv_str("a,b\n\"one \"\"x\"\"\ntwo\",2\n");
        assert_eq!(grid.rows[1][0], Cell::Text("one \"x\"\ntwo".into()));
        assert_eq!(grid.rows[1][1], Cell::Text("2".into()));
    }

    #[test]
    fn a_csv_has_no_sheet_to_ask_for() {
        let path = std::env::temp_dir().join(format!("vera-nosheet-{}.csv", std::process::id()));
        std::fs::write(&path, "a,b\n1,2\n").unwrap();
        let refused = Grid::read(&path, Some("nosheet")).unwrap_err();
        std::fs::remove_file(&path).ok();
        assert!(refused.contains("nosheet"), "{refused}");
    }

    #[test]
    fn a_workbook_that_unpacks_to_far_more_than_it_weighs_is_refused() {
        let path = std::env::temp_dir().join(format!("vera-bomb-{}.xlsx", std::process::id()));
        let mut zip = zip::ZipWriter::new(std::fs::File::create(&path).unwrap());
        for part in ["one.xml", "two.xml"] {
            zip.start_file(part, zip::write::SimpleFileOptions::default()).unwrap();
            zip.write_all(&vec![b' '; 700_000]).unwrap();
        }
        zip.finish().unwrap();
        assert!(std::fs::metadata(&path).unwrap().len() < 10_000);
        let refused = unpacks_within(&path, 1_000_000).unwrap_err();
        let allowed = unpacks_within(&path, 1_400_000);
        std::fs::remove_file(&path).ok();
        assert!(refused.contains("unpacks to more than"), "{refused}");
        assert_eq!(allowed, Ok(()), "the parts are added up, and the limit itself is allowed");
    }

    #[test]
    fn a_file_that_is_no_zip_is_left_to_the_workbook_reader() {
        let path = std::env::temp_dir().join(format!("vera-nozip-{}.xls", std::process::id()));
        std::fs::write(&path, "not a zip").unwrap();
        let passed = unpacks_within(&path, 10);
        std::fs::remove_file(&path).ok();
        assert_eq!(passed, Ok(()));
    }
}
