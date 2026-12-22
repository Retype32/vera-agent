//! Reading a report file into a grid of raw cells.
//!
//! Nothing is interpreted here: a cell is what the file says it is. Text that looks
//! like a number or a date is recognised later, column by column, in `layout`.

use std::path::Path;

use calamine::{open_workbook_auto, Data, Reader, Sheets};
use chrono::{NaiveDate, NaiveDateTime};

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
    if !matches!(ext.as_str(), "xlsx" | "xlsm" | "xls" | "xlsb" | "ods") {
        let grid = Grid::read(path, None)?;
        let filled = grid.rows.iter().flatten().filter(|c| !c.is_empty()).count();
        return Ok(vec![SheetInfo { name: None, filled }]);
    }
    let mut book = open_workbook_auto(path).map_err(|e| format!("cannot open workbook: {e}"))?;
    let names = book.sheet_names().to_vec();
    Ok(names
        .into_iter()
        .map(|name| {
            let filled = book
                .worksheet_range(&name)
                .map(|r| r.cells().filter(|(_, _, c)| !matches!(c, Data::Empty)).count())
                .unwrap_or(0);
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

    fn square(mut rows: Vec<Vec<Cell>>, sheet: Option<String>, format: &str) -> Grid {
        let width = rows.iter().map(Vec::len).max().unwrap_or(0);
        for row in &mut rows {
            row.resize(width, Cell::Empty);
        }
        Grid { rows, sheet, format: format.to_string(), merges: Vec::new() }
    }

    /// Read a file, choosing the reader from its extension.
    pub fn read(path: &Path, sheet: Option<&str>) -> Result<Grid, String> {
        let ext = path
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        match ext.as_str() {
            "csv" | "tsv" | "txt" => {
                let bytes = std::fs::read(path).map_err(|e| format!("cannot read file: {e}"))?;
                Ok(Grid::from_csv_bytes(&bytes))
            }
            "xlsx" | "xlsm" | "xls" | "xlsb" | "ods" => Grid::read_workbook(path, sheet, &ext),
            other => Err(format!(
                "unsupported file type '.{other}' (supported: xlsx, xls, ods, csv)"
            )),
        }
    }

    fn read_workbook(path: &Path, sheet: Option<&str>, ext: &str) -> Result<Grid, String> {
        let mut book = open_workbook_auto(path).map_err(|e| format!("cannot open workbook: {e}"))?;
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
                    if let Ok(range) = book.worksheet_range(name) {
                        let filled = range.cells().filter(|(_, _, c)| !matches!(c, Data::Empty)).count();
                        if filled > best.1 {
                            best = (name.clone(), filled);
                        }
                    }
                }
                best.0
            }
        };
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
        let mut grid = Grid::square(rows, Some(chosen), ext);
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

    pub fn from_csv_bytes(bytes: &[u8]) -> Grid {
        // Excel writes a byte-order mark; Windows exports are often not UTF-8.
        let bytes = bytes.strip_prefix(b"\xEF\xBB\xBF").unwrap_or(bytes);
        let text = match std::str::from_utf8(bytes) {
            Ok(s) => s.to_string(),
            Err(_) => bytes.iter().map(|&b| b as char).collect(),
        };
        Grid::from_csv_str(&text)
    }

    pub fn from_csv_str(text: &str) -> Grid {
        let delimiter = sniff_delimiter(text);
        // One record per line of the file, so that a row's number is its line. A quoted
        // field may run over several lines: those lines are one record, and the lines it
        // ran over stay as empty rows.
        let mut rows: Vec<Vec<Cell>> = Vec::new();
        let mut pending = String::new();
        let mut extra_lines = 0usize;
        for line in text.split('\n') {
            let line = line.strip_suffix('\r').unwrap_or(line);
            if pending.is_empty() {
                pending.push_str(line);
            } else {
                pending.push('\n');
                pending.push_str(line);
                extra_lines += 1;
            }
            if pending.matches('"').count() % 2 == 1 {
                continue;
            }
            let mut reader = csv::ReaderBuilder::new()
                .has_headers(false)
                .flexible(true)
                .delimiter(delimiter)
                .from_reader(pending.as_bytes());
            let row: Vec<Cell> = match reader.records().next() {
                Some(Ok(record)) => record
                    .iter()
                    .map(|field| {
                        let t = field.trim();
                        if t.is_empty() {
                            Cell::Empty
                        } else {
                            Cell::Text(t.to_string())
                        }
                    })
                    .collect(),
                _ => Vec::new(),
            };
            rows.push(row);
            rows.extend(std::iter::repeat_n(Vec::new(), extra_lines));
            pending.clear();
            extra_lines = 0;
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
}
