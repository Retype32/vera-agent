//! Working out where the table is in a report, with no knowledge of the report.
//!
//! A report is a grid with things around the table: a title, "Key : Value" lines,
//! blank columns, group labels printed once, subtotal rows, a grand total, footers.
//! `analyse` finds the header row, the columns and their types, sorts every row below
//! the header into data, totals, section labels and notes, and returns the data rows
//! in a plain typed form together with a description of everything it decided.
//!
//! Every decision is a rule that can be read and tested; no model is involved. What is
//! uncertain is said in `warnings` so that a person, or the agent, can confirm it.

use std::collections::{BTreeMap, HashSet};
use std::path::Path;

use serde::Serialize;
use sha2::{Digest, Sha256};

use crate::grid::{Cell, Grid};
use crate::values::{cell_text, day_first_hint, format_number, read_cell, resolve_date, Reading};

#[derive(Debug, Clone, Serialize)]
pub struct Source {
    pub file: String,
    pub format: String,
    pub sheet: Option<String>,
    pub rows: usize,
    pub cols: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct Meta {
    pub key: String,
    pub value: String,
    pub row: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct Column {
    /// Safe name used in the table and in plans.
    pub name: String,
    /// The header as written in the file.
    pub header: String,
    /// Spreadsheet letter of the source column; `None` for a column made from section rows.
    pub source: Option<String>,
    /// "int", "decimal", "date", "datetime", "bool" or "text".
    #[serde(rename = "type")]
    pub kind: String,
    pub non_null: usize,
    pub distinct: usize,
    pub min: Option<String>,
    pub max: Option<String>,
    pub samples: Vec<String>,
    /// Printed once per group and filled down here.
    pub fill_down: bool,
    /// Whole numbers that look like identifiers rather than quantities.
    pub id_like: bool,
    /// For dates written as text: whether the day comes first.
    pub day_first: Option<bool>,
    /// Cells that did not fit the column's type and were left empty.
    pub bad_cells: usize,
}

#[derive(Debug, Clone, Serialize, Default)]
pub struct RowCounts {
    pub data: usize,
    pub subtotal: usize,
    pub total: usize,
    pub section: usize,
    pub note: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct TotalRow {
    pub row: usize,
    /// "grand" or "subtotal".
    pub kind: String,
    pub label: String,
    /// For a subtotal, the group it closes ("Rule A Total" → "Rule A").
    pub group: Option<String>,
    /// File rows of the data rows this subtotal covers (first, last); `None` for a grand total.
    pub covers: Option<(usize, usize)>,
    /// Numbers printed in the row, by column name.
    pub values: BTreeMap<String, String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Layout {
    pub source: Source,
    pub title: Option<String>,
    pub metadata: Vec<Meta>,
    /// 1-based file row of the header; the lower one when the header takes two rows.
    pub header_row: usize,
    pub header_confidence: f64,
    pub columns: Vec<Column>,
    pub row_counts: RowCounts,
    pub totals: Vec<TotalRow>,
    /// Hash of the column names in order: the same for two exports of one report type.
    pub fingerprint: String,
    pub warnings: Vec<String>,
}

#[derive(Debug, Clone)]
pub struct Table {
    pub layout: Layout,
    /// (file row, one value per column).
    pub rows: Vec<(usize, Vec<Option<String>>)>,
}

impl Table {
    /// Write the data rows as CSV: `_row` (the file row) followed by the columns.
    pub fn write_csv(&self, path: &Path) -> Result<(), String> {
        let mut writer = csv::Writer::from_path(path).map_err(|e| format!("cannot write {}: {e}", path.display()))?;
        let mut header = vec!["_row".to_string()];
        header.extend(self.layout.columns.iter().map(|c| c.name.clone()));
        writer.write_record(&header).map_err(|e| e.to_string())?;
        for (row, values) in &self.rows {
            let mut record = vec![row.to_string()];
            record.extend(values.iter().map(|v| v.clone().unwrap_or_default()));
            writer.write_record(&record).map_err(|e| e.to_string())?;
        }
        writer.flush().map_err(|e| e.to_string())
    }
}

pub fn analyse_file(path: &Path, sheet: Option<&str>) -> Result<Table, String> {
    let grid = Grid::read(path, sheet)?;
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("").to_string();
    analyse(&grid, &name)
}

// ---------------------------------------------------------------- header --

const PLACEHOLDERS: [&str; 8] = ["-", "--", "—", "n/a", "na", "null", "none", "nil"];

fn is_placeholder(cell: &Cell) -> bool {
    matches!(cell, Cell::Text(s) if PLACEHOLDERS.contains(&s.to_ascii_lowercase().as_str()))
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
enum Kind {
    Num,
    Date,
    Text,
}

fn kind_of(cell: &Cell) -> Option<Kind> {
    match read_cell(cell) {
        Reading::Empty => None,
        Reading::Num { .. } => Some(Kind::Num),
        Reading::Date(_) | Reading::DateTime(_) | Reading::AmbiguousDate { .. } => Some(Kind::Date),
        Reading::Bool(_) | Reading::Text(_) => Some(Kind::Text),
    }
}

fn filled(row: &[Cell]) -> Vec<usize> {
    row.iter().enumerate().filter(|(_, c)| !c.is_empty()).map(|(i, _)| i).collect()
}

/// The header is the row whose columns the rows below keep filling, consistently.
fn find_header(grid: &Grid) -> Option<(usize, f64)> {
    let mut scored: Vec<(usize, f64, f64)> = Vec::new();
    for (r, row) in grid.rows.iter().enumerate().take(300) {
        let cols = filled(row);
        let c = cols.len();
        if c < 2 {
            continue;
        }
        let texts = cols.iter().filter(|&&i| kind_of(&row[i]) == Some(Kind::Text)).count();
        if texts * 2 < c {
            continue;
        }
        if cols.iter().any(|&i| row[i].as_text().is_some_and(|t| t.chars().count() > 80)) {
            continue;
        }
        let need = if c <= 2 { 1 } else { ((c as f64) * 0.3).ceil().max(2.0) as usize };
        let mut following = 0usize;
        let mut seen = 0usize;
        let mut kinds: Vec<[usize; 3]> = vec![[0; 3]; c];
        for below in grid.rows.iter().skip(r + 1) {
            if below.iter().all(Cell::is_empty) {
                continue;
            }
            seen += 1;
            if seen > 40 {
                break;
            }
            let overlap = cols.iter().filter(|&&i| !below[i].is_empty()).count();
            if overlap < need {
                continue;
            }
            following += 1;
            for (k, &i) in cols.iter().enumerate() {
                match kind_of(&below[i]) {
                    Some(Kind::Num) => kinds[k][0] += 1,
                    Some(Kind::Date) => kinds[k][1] += 1,
                    Some(Kind::Text) => kinds[k][2] += 1,
                    None => {}
                }
            }
        }
        if following == 0 {
            continue;
        }
        let mut typed = 0usize;
        let mut total = 0usize;
        let mut consistency = 0.0;
        let mut counted = 0usize;
        for k in &kinds {
            let n: usize = k.iter().sum();
            if n == 0 {
                continue;
            }
            typed += k[0] + k[1];
            total += n;
            consistency += *k.iter().max().unwrap() as f64 / n as f64;
            counted += 1;
        }
        if counted == 0 {
            continue;
        }
        let consistency = consistency / counted as f64;
        let typed_share = typed as f64 / total as f64;
        let score = c as f64 * following as f64 * (1.0 + typed_share) * consistency * consistency;
        scored.push((r, score, consistency));
    }
    let best = scored.iter().map(|s| s.1).fold(0.0, f64::max);
    if best <= 0.0 {
        return None;
    }
    // The first row that scores about as well as the best: data rows below a header
    // score like the header itself, and the header comes first.
    let (row, score, consistency) = *scored.iter().find(|s| s.1 >= best * 0.9)?;
    let rivals = scored.iter().filter(|s| s.0 < row).map(|s| s.1).fold(0.0, f64::max);
    let margin = 1.0 - (rivals / score).min(1.0);
    Some((row, (consistency * (0.5 + 0.5 * margin) * 100.0).round() / 100.0))
}

// ----------------------------------------------------------------- names --

fn letter(mut index: usize) -> String {
    let mut out = String::new();
    loop {
        out.insert(0, (b'A' + (index % 26) as u8) as char);
        if index < 26 {
            break;
        }
        index = index / 26 - 1;
    }
    out
}

pub fn slug(header: &str) -> String {
    let mut text = String::new();
    for ch in header.chars() {
        match ch {
            '%' => text.push_str(" pct "),
            '#' => text.push_str(" no "),
            '€' => text.push_str(" eur "),
            '$' => text.push_str(" usd "),
            '£' => text.push_str(" gbp "),
            c if c.is_ascii_alphanumeric() => text.push(c.to_ascii_lowercase()),
            _ => text.push(' '),
        }
    }
    let joined = text.split_whitespace().collect::<Vec<_>>().join("_");
    if joined.is_empty() {
        return String::new();
    }
    if joined.as_bytes()[0].is_ascii_digit() {
        format!("n_{joined}")
    } else {
        joined
    }
}

fn unique(name: String, taken: &mut HashSet<String>) -> String {
    let mut candidate = name.clone();
    let mut n = 2;
    while !taken.insert(candidate.clone()) {
        candidate = format!("{name}_{n}");
        n += 1;
    }
    candidate
}

// ------------------------------------------------------------------ rows --

#[derive(Debug, Clone, PartialEq)]
enum RowKind {
    Data,
    Total { label: String, grand: bool, group: Option<String> },
    Section(String),
    Note,
}

/// Is this label a totals label? Returns (grand total?, the group a subtotal closes).
fn total_label(text: &str, lone_text: bool) -> Option<(bool, Option<String>)> {
    let trimmed = text.trim().trim_end_matches(':').trim();
    let lower = trimmed.to_lowercase();
    const GRAND: [&str; 8] = [
        "total", "totals", "grand total", "grand totals", "overall total", "report total", "sum", "all",
    ];
    if GRAND.contains(&lower.as_str()) && lower != "all" {
        return Some((true, None));
    }
    if ["subtotal", "sub total", "sub-total"].contains(&lower.as_str()) {
        return Some((false, None));
    }
    for suffix in [" grand total", " subtotal", " sub total", " sub-total", " totals", " total"] {
        if lower.ends_with(suffix) {
            let group = trimmed[..trimmed.len() - suffix.len()].trim().to_string();
            return Some((false, Some(group)));
        }
    }
    if lone_text {
        for prefix in ["total for ", "subtotal for ", "total ", "subtotal ", "total: ", "subtotal: "] {
            if lower.starts_with(prefix) {
                let group = trimmed[prefix.len()..].trim().to_string();
                return Some((false, Some(group)));
            }
        }
    }
    None
}

fn split_key_value(text: &str) -> Option<(String, String)> {
    let (key, value) = text.split_once(':')?;
    let (key, value) = (key.trim(), value.trim());
    if key.is_empty() || value.is_empty() || key.len() > 40 {
        return None;
    }
    Some((key.to_string(), value.to_string()))
}

// --------------------------------------------------- headers of two rows --

/// The header of the table: one row, or a row of group names with the columns' own
/// names under it ("Q1" over "Sales" and "Cost").
struct Header {
    /// First and last grid rows of the header.
    top: usize,
    bottom: usize,
    /// The header of each grid column, group first ("Q1 Sales"); empty where there is none.
    texts: Vec<String>,
}

fn header_text(cell: &Cell) -> String {
    cell_text(cell).trim().to_string()
}

fn has_repeats(texts: &[String]) -> bool {
    let mut seen = HashSet::new();
    texts.iter().filter(|t| !t.is_empty()).any(|t| !seen.insert(t.to_lowercase()))
}

/// Join a row of group names to the row under it. A group name covers its own column and
/// those to its right until the next name or an empty column. Above an empty cell it is
/// no group but the column's own name ("Store" in a cell merged over both rows).
fn join_rows(upper: &[Cell], lower: &[Cell]) -> Vec<String> {
    let mut group = String::new();
    let mut out = Vec::with_capacity(lower.len());
    for (above, own) in upper.iter().zip(lower) {
        let (above, own) = (header_text(above), header_text(own));
        if own.is_empty() {
            group.clear();
            out.push(above);
            continue;
        }
        if !above.is_empty() {
            group = above;
        }
        out.push(if group.is_empty() || group.eq_ignore_ascii_case(&own) { own } else { format!("{group} {own}") });
    }
    out
}

/// Take in the row above or below the one `find_header` chose when the two are one header.
/// Either can score best: the lower names more columns, the upper comes first.
fn whole_header(grid: &Grid, at: usize) -> Header {
    let row = &grid.rows[at];
    let own: Vec<String> = row.iter().map(header_text).collect();
    let single = Header { top: at, bottom: at, texts: own.clone() };

    // Below: a row of names over columns of numbers or dates, where the chosen row leaves
    // gaps or repeats itself.
    if let Some(next) = grid.rows.get(at + 1) {
        let cols = filled(next);
        let names = cols.len() >= 2 && cols.iter().all(|&c| kind_of(&next[c]) == Some(Kind::Text) && !is_placeholder(&next[c]));
        let grouped = cols.iter().any(|&c| row[c].is_empty()) || has_repeats(&own);
        if names && grouped {
            let below: Vec<&Vec<Cell>> = grid.rows.iter().skip(at + 2).take(40).collect();
            let typed = cols.iter().filter(|&&c| {
                let kinds: Vec<Kind> = below.iter().filter_map(|r| kind_of(&r[c])).collect();
                kinds.iter().filter(|k| **k != Kind::Text).count() * 2 > kinds.len()
            });
            if typed.count() >= 1 {
                return Header { top: at, bottom: at + 1, texts: join_rows(row, next) };
            }
        }
    }

    // Above: group names that tell repeated names apart, or name the columns left blank.
    if at > 0 {
        let above = &grid.rows[at - 1];
        let joined = join_rows(above, row);
        let labels = filled(above).len();
        let blank_used = (0..own.len()).any(|c| {
            own[c].is_empty() && !above[c].is_empty() && grid.rows.iter().skip(at + 1).take(40).any(|r| !r[c].is_empty())
        });
        if labels > 0 && !has_repeats(&joined) && (has_repeats(&own) || (blank_used && labels >= 2)) {
            return Header { top: at - 1, bottom: at, texts: joined };
        }
    }
    single
}

// -------------------------------------------------------- a second table --

/// Does row `at` head a table of its own: a row of names with, in the rows right under it
/// (up to `end`), at least one column of numbers or dates? `min_rows` is asked for because
/// "Printed by / J. Doe" over "Rows / 30" looks like a very small table.
fn heads_a_table(grid: &Grid, at: usize, end: usize, min_cols: usize, min_rows: usize) -> bool {
    let row = &grid.rows[at];
    let cols = filled(row);
    if cols.len() < min_cols
        || !cols.iter().all(|&c| kind_of(&row[c]) == Some(Kind::Text) && !is_placeholder(&row[c]))
        || row[cols[0]].as_text().is_some_and(|t| t.trim_end().ends_with(':') || total_label(t, false).is_some())
    {
        return false;
    }
    let block: Vec<&Vec<Cell>> =
        grid.rows[at + 1..end].iter().take_while(|r| cols.iter().filter(|&&c| !r[c].is_empty()).count() >= 2).collect();
    block.len() >= min_rows
        && cols.iter().any(|&c| {
            let kinds: HashSet<Kind> = block.iter().filter_map(|r| kind_of(&r[c])).collect();
            kinds.len() == 1 && !kinds.contains(&Kind::Text)
        })
}

fn is_reprint(row: &[Cell], header: &[Cell]) -> bool {
    filled(row).len() >= 2
        && row.iter().zip(header).all(|(a, b)| header_text(a).eq_ignore_ascii_case(&header_text(b)))
}

/// The header row of another table above or below the one that was found, if there is one.
fn second_table(grid: &Grid, header: &Header) -> Option<usize> {
    let rows = &grid.rows;
    let above = (0..header.top).find(|&r| heads_a_table(grid, r, header.top, 3, 2));
    above.or_else(|| {
        (header.bottom + 2..rows.len()).find(|&r| {
            // It stands apart: a blank row before it, or before the line that names it.
            let mut before = r - 1;
            while before > header.bottom && filled(&rows[before]).len() == 1 {
                before -= 1;
            }
            let min_rows = if filled(&rows[r]).len() == 2 { 2 } else { 1 };
            filled(&rows[before]).is_empty()
                && !is_reprint(&rows[r], &rows[header.bottom])
                && heads_a_table(grid, r, rows.len(), 2, min_rows)
        })
    })
}

/// Two tables next to each other: across an empty column, one side stops while the other
/// goes on. Returns the first grid column of the right-hand table.
fn beside(cols: &[usize], data: &[&Vec<Cell>]) -> Option<usize> {
    (1..cols.len()).filter(|&k| cols[k] > cols[k - 1] + 1).find_map(|k| {
        let (left, right) = cols.split_at(k);
        let full = |side: &[usize], row: &Vec<Cell>| side.iter().all(|&c| !row[c].is_empty());
        let empty = |side: &[usize], row: &Vec<Cell>| side.iter().all(|&c| row[c].is_empty());
        let stops = |short: &[usize], long: &[usize]| {
            let kept = data.iter().take_while(|r| full(short, r)).count();
            // Labels printed once also leave blanks below them; a column of numbers does not.
            let numbers = short.iter().any(|&c| data[..kept].iter().all(|r| kind_of(&r[c]) == Some(Kind::Num)));
            short.len() >= 2
                && long.len() >= 2
                && kept >= 2
                && kept < data.len()
                && numbers
                && data[kept..].iter().all(|r| empty(short, r))
        };
        (stops(left, right) || stops(right, left)).then_some(right[0])
    })
}

fn refusal(where_: &str, names: &[String]) -> String {
    let shown: Vec<String> = names.iter().filter(|n| !n.is_empty()).take(4).map(|n| format!("'{n}'")).collect();
    format!(
        "this sheet holds more than one table: {where_} ({}). Mixing them would give wrong figures, so it was not read. \
         Put each table on a sheet of its own and load the file again",
        shown.join(", ")
    )
}

// --------------------------------------------------------------- analyse --

pub fn analyse(grid: &Grid, file_name: &str) -> Result<Table, String> {
    let width = grid.width();
    if grid.rows.is_empty() || width == 0 {
        return Err("the file is empty".into());
    }
    let (header_at, header_confidence) =
        find_header(grid).ok_or("no table found: no row looks like a header with rows of data under it")?;
    let header = whole_header(grid, header_at);
    if let Some(row) = second_table(grid, &header) {
        let names: Vec<String> = grid.rows[row].iter().map(header_text).collect();
        return Err(refusal(
            &format!("one with its header on row {} and another with its header on row {}", header.bottom + 1, row + 1),
            &names,
        ));
    }
    let body: Vec<(usize, &Vec<Cell>)> = grid
        .rows
        .iter()
        .enumerate()
        .skip(header.bottom + 1)
        .filter(|(_, row)| !row.iter().all(Cell::is_empty))
        .collect();
    let mut warnings: Vec<String> = Vec::new();
    if header.top < header.bottom {
        warnings.push(format!(
            "The header is on rows {} and {}; the two are read together, as in '{}'.",
            header.top + 1,
            header.bottom + 1,
            header.texts.iter().max_by_key(|t| t.split_whitespace().count()).map_or("", String::as_str)
        ));
    }

    // Columns: every headed column, plus unheaded ones that clearly hold data.
    let wide_rows = body.iter().filter(|(_, row)| filled(row).len() >= 2).count().max(1);
    let mut taken: HashSet<String> = HashSet::from(["_row".to_string()]);
    let mut source_cols: Vec<usize> = Vec::new();
    let mut names: Vec<String> = Vec::new();
    let mut headers: Vec<String> = Vec::new();
    for c in 0..width {
        let text = &header.texts[c];
        if !text.is_empty() {
            let base = slug(text);
            let base = if base.is_empty() { format!("column_{}", letter(c).to_lowercase()) } else { base };
            names.push(unique(base, &mut taken));
            headers.push(text.clone());
            source_cols.push(c);
        } else {
            let fill = body.iter().filter(|(_, row)| !row[c].is_empty()).count();
            if fill * 10 >= wide_rows * 3 && fill >= 2 {
                let name = unique(format!("column_{}", letter(c).to_lowercase()), &mut taken);
                warnings.push(format!(
                    "Column {} has data but no header; it is called '{name}'.",
                    letter(c)
                ));
                names.push(name);
                headers.push(String::new());
                source_cols.push(c);
            }
        }
    }
    let ncols = source_cols.len();
    let min_cells = if ncols <= 2 { 1 } else { 2 };

    // Sort the rows below the header.
    let mut kinds: Vec<RowKind> = Vec::with_capacity(body.len());
    let mut after_grand = false;
    for (_, row) in &body {
        let cells: Vec<usize> = source_cols.iter().copied().filter(|&c| !row[c].is_empty()).collect();
        let all_cells = filled(row);
        let texts: Vec<usize> = all_cells.iter().copied().filter(|&c| kind_of(&row[c]) == Some(Kind::Text)).collect();
        if after_grand || is_reprint(row, &grid.rows[header.bottom]) {
            kinds.push(RowKind::Note);
            continue;
        }
        let first_text = all_cells.first().and_then(|&c| row[c].as_text());
        if let Some(label) = first_text {
            let numbers = all_cells.iter().any(|&c| kind_of(&row[c]) == Some(Kind::Num));
            if texts.len() <= 2 && (numbers || all_cells.len() == 1) {
                if let Some((grand, group)) = total_label(label, texts.len() == 1) {
                    if numbers {
                        after_grand = grand;
                        kinds.push(RowKind::Total { label: label.to_string(), grand, group });
                        continue;
                    }
                }
            }
        }
        if all_cells.len() == 1 && texts.len() == 1 && ncols > 2 {
            kinds.push(RowKind::Section(row[all_cells[0]].as_text().unwrap().to_string()));
        } else if cells.len() >= min_cells {
            kinds.push(RowKind::Data);
        } else {
            kinds.push(RowKind::Note);
        }
    }
    // Section labels count only when they lead the data; otherwise they are notes.
    let first_data = kinds.iter().position(|k| *k == RowKind::Data);
    let first_section = kinds.iter().position(|k| matches!(k, RowKind::Section(_)));
    let last_data = kinds.iter().rposition(|k| *k == RowKind::Data);
    let sections_lead = matches!((first_section, first_data), (Some(s), Some(d)) if s < d);
    for (i, kind) in kinds.iter_mut().enumerate() {
        if matches!(kind, RowKind::Section(_)) && (!sections_lead || last_data.is_none_or(|d| i > d)) {
            *kind = RowKind::Note;
        }
    }
    let data_at: Vec<usize> = (0..body.len()).filter(|&i| kinds[i] == RowKind::Data).collect();
    if data_at.is_empty() {
        return Err("a header was found but no rows of data under it".into());
    }
    let data: Vec<&Vec<Cell>> = data_at.iter().map(|&i| body[i].1).collect();
    if let Some(col) = beside(&source_cols, &data) {
        return Err(refusal(&format!("two stand side by side, the second from column {}", letter(col)), &header.texts[col..]));
    }

    // Raw cells of the data rows, by column.
    let mut cells: Vec<Vec<Cell>> = source_cols
        .iter()
        .map(|&c| {
            data_at
                .iter()
                .map(|&i| if is_placeholder(&body[i].1[c]) { Cell::Empty } else { body[i].1[c].clone() })
                .collect()
        })
        .collect();

    // Group labels printed once: fill them down.
    let subtotal_groups: Vec<String> = kinds
        .iter()
        .filter_map(|k| match k {
            RowKind::Total { group: Some(g), grand: false, .. } => Some(g.to_lowercase()),
            _ => None,
        })
        .collect();
    let mut fill_down = vec![false; ncols];
    for k in 0..ncols.min(3) {
        let column = &cells[k];
        let non_empty = column.iter().filter(|c| !c.is_empty()).count();
        let nulls = column.len() - non_empty;
        if non_empty == 0 || nulls * 100 < column.len() * 15 || column[0].is_empty() {
            continue;
        }
        if !column.iter().all(|c| c.is_empty() || matches!(c, Cell::Text(_))) {
            continue;
        }
        let values: HashSet<String> = column.iter().filter_map(|c| c.as_text().map(str::to_lowercase)).collect();
        let matched = subtotal_groups.iter().filter(|g| values.contains(*g)).count();
        let by_subtotals = !subtotal_groups.is_empty() && matched * 2 >= subtotal_groups.len();
        if by_subtotals || k == 0 {
            fill_down[k] = true;
            let mut last = Cell::Empty;
            for cell in cells[k].iter_mut() {
                if cell.is_empty() {
                    *cell = last.clone();
                } else {
                    last = cell.clone();
                }
            }
            if !by_subtotals {
                warnings.push(format!(
                    "'{}' is filled only on some rows; each value is taken to apply to the rows under it.",
                    headers[k]
                ));
            }
        }
    }

    // Section rows become a column of their own.
    let section_count = kinds.iter().filter(|k| matches!(k, RowKind::Section(_))).count();
    let mut section_column: Option<(String, Vec<Cell>)> = None;
    if section_count > 0 {
        let labels: Vec<&String> = kinds
            .iter()
            .filter_map(|k| if let RowKind::Section(l) = k { Some(l) } else { None })
            .collect();
        let pairs: Vec<Option<(String, String)>> = labels.iter().map(|l| split_key_value(l)).collect();
        let shared_key = match pairs.first() {
            Some(Some((key, _))) if pairs.iter().all(|p| p.as_ref().is_some_and(|(k, _)| k == key)) => Some(key.clone()),
            _ => None,
        };
        let mut current = Cell::Empty;
        let mut column = Vec::with_capacity(data_at.len());
        for kind in &kinds {
            match kind {
                RowKind::Section(label) => {
                    let value = match (&shared_key, split_key_value(label)) {
                        (Some(_), Some((_, value))) => value,
                        _ => label.clone(),
                    };
                    current = Cell::Text(value);
                }
                RowKind::Data => column.push(current.clone()),
                _ => {}
            }
        }
        let header_text = shared_key.unwrap_or_else(|| "Section".to_string());
        section_column = Some((header_text, column));
    }

    // Decide each column's type and write its values.
    let mut columns: Vec<Column> = Vec::new();
    let mut values: Vec<Vec<Option<String>>> = Vec::new();
    if let Some((header_text, column)) = section_column {
        let name = unique(slug(&header_text), &mut taken);
        let (col, vals) = type_column(&name, &header_text, None, &column, &data_rows(&body, &data_at), &mut warnings);
        columns.push(col);
        values.push(vals);
    }
    for k in 0..ncols {
        let (mut col, vals) = type_column(
            &names[k],
            &headers[k],
            Some(letter(source_cols[k])),
            &cells[k],
            &data_rows(&body, &data_at),
            &mut warnings,
        );
        col.fill_down = fill_down[k];
        columns.push(col);
        values.push(vals);
    }
    let offset = columns.len() - ncols;

    // Totals rows, with the numbers they print.
    let mut totals = Vec::new();
    let mut counts = RowCounts { data: data_at.len(), ..RowCounts::default() };
    let mut run_start: Option<usize> = None;
    let mut run_end: Option<usize> = None;
    for (i, kind) in kinds.iter().enumerate() {
        match kind {
            RowKind::Data => {
                run_start.get_or_insert(body[i].0 + 1);
                run_end = Some(body[i].0 + 1);
            }
            RowKind::Total { label, grand, group } => {
                let mut printed = BTreeMap::new();
                for k in 0..ncols {
                    let kind = columns[offset + k].kind.as_str();
                    if kind != "int" && kind != "decimal" {
                        continue;
                    }
                    if let Reading::Num { value, .. } = read_cell(&body[i].1[source_cols[k]]) {
                        printed.insert(names[k].clone(), format_number(value));
                    }
                }
                let covers = if *grand { None } else { run_start.zip(run_end) };
                if *grand {
                    counts.total += 1;
                } else {
                    counts.subtotal += 1;
                    run_start = None;
                    run_end = None;
                }
                totals.push(TotalRow {
                    row: body[i].0 + 1,
                    kind: if *grand { "grand" } else { "subtotal" }.to_string(),
                    label: label.clone(),
                    group: group.clone(),
                    covers,
                    values: printed,
                });
            }
            RowKind::Section(_) => counts.section += 1,
            RowKind::Note => counts.note += 1,
        }
    }

    // Title and "Key : Value" lines above the header.
    let mut title = None;
    let mut metadata = Vec::new();
    for (r, row) in grid.rows.iter().enumerate().take(header.top) {
        let texts: Vec<String> = row.iter().filter(|c| !c.is_empty()).map(cell_text).collect();
        match texts.as_slice() {
            [] => {}
            [one] => match split_key_value(one) {
                Some((key, value)) => metadata.push(Meta { key, value, row: r + 1 }),
                None if title.is_none() => title = Some(one.clone()),
                None => metadata.push(Meta { key: String::new(), value: one.clone(), row: r + 1 }),
            },
            [key, rest @ ..] => metadata.push(Meta {
                key: key.trim_end_matches(':').trim().to_string(),
                value: rest.join(" "),
                row: r + 1,
            }),
        }
    }

    let mut hasher = Sha256::new();
    hasher.update(columns.iter().map(|c| c.name.as_str()).collect::<Vec<_>>().join("|"));
    let fingerprint = hasher.finalize().iter().take(8).map(|b| format!("{b:02x}")).collect::<String>();

    let rows: Vec<(usize, Vec<Option<String>>)> = data_at
        .iter()
        .enumerate()
        .map(|(n, &i)| (body[i].0 + 1, values.iter().map(|column| column[n].clone()).collect()))
        .collect();

    Ok(Table {
        layout: Layout {
            source: Source {
                file: file_name.to_string(),
                format: grid.format.clone(),
                sheet: grid.sheet.clone(),
                rows: grid.rows.len(),
                cols: width,
            },
            title,
            metadata,
            header_row: header.bottom + 1,
            header_confidence,
            columns,
            row_counts: counts,
            totals,
            fingerprint,
            warnings,
        },
        rows,
    })
}

fn data_rows(body: &[(usize, &Vec<Cell>)], data_at: &[usize]) -> Vec<usize> {
    data_at.iter().map(|&i| body[i].0 + 1).collect()
}

/// Decide one column's type from its cells and write each value in plain form.
fn type_column(
    name: &str,
    header: &str,
    source: Option<String>,
    cells: &[Cell],
    file_rows: &[usize],
    warnings: &mut Vec<String>,
) -> (Column, Vec<Option<String>>) {
    let readings: Vec<Reading> = cells.iter().map(read_cell).collect();
    let n = readings.iter().filter(|r| **r != Reading::Empty).count();
    let count = |f: &dyn Fn(&Reading) -> bool| readings.iter().filter(|r| f(r)).count();
    let nums = count(&|r| matches!(r, Reading::Num { .. }));
    let dates = count(&|r| matches!(r, Reading::Date(_) | Reading::DateTime(_) | Reading::AmbiguousDate { .. }));
    let bools = count(&|r| matches!(r, Reading::Bool(_)));
    let allowed_bad = n / 20;

    // Day/month order for dates written as text: any cell that settles it, settles it.
    let mut day_first = None;
    let mut assumed = false;
    if dates > 0 {
        let hints: Vec<bool> = cells.iter().filter_map(|c| c.as_text().and_then(day_first_hint)).collect();
        let ambiguous = readings.iter().any(|r| matches!(r, Reading::AmbiguousDate { .. }));
        if hints.iter().any(|h| !h) && !hints.iter().any(|h| *h) {
            day_first = Some(false);
        } else if !hints.is_empty() || ambiguous {
            day_first = Some(true);
            assumed = hints.is_empty();
        }
    }

    let kind = if n == 0 {
        "text"
    } else if dates + allowed_bad >= n && dates > 0 {
        let timed = readings.iter().any(|r| match r {
            Reading::DateTime(_) => true,
            Reading::AmbiguousDate { time: Some(t), .. } => *t != chrono::NaiveTime::MIN,
            _ => false,
        });
        if timed { "datetime" } else { "date" }
    } else if nums + allowed_bad >= n && nums > 0 {
        let integral = readings.iter().all(|r| !matches!(r, Reading::Num { integral: false, .. }));
        if integral { "int" } else { "decimal" }
    } else if bools + allowed_bad >= n && bools > 0 {
        "bool"
    } else {
        "text"
    };
    if kind == "date" || kind == "datetime" {
        if assumed {
            warnings.push(format!(
                "Dates in '{header}' could be day/month or month/day; day first is assumed."
            ));
        }
    } else {
        day_first = None;
    }

    let mut bad = Vec::new();
    let mut out: Vec<Option<String>> = Vec::with_capacity(cells.len());
    for (i, reading) in readings.iter().enumerate() {
        let value = match (kind, reading) {
            (_, Reading::Empty) => None,
            ("text", _) => Some(cell_text(&cells[i])),
            ("int" | "decimal", Reading::Num { value, .. }) => Some(format_number(*value)),
            ("bool", Reading::Bool(b)) => Some(b.to_string()),
            ("date" | "datetime", r) => {
                let settled = match r {
                    Reading::AmbiguousDate { a, b, year, time } => {
                        resolve_date(*a, *b, *year, *time, day_first.unwrap_or(true))
                    }
                    other => Some(other.clone()),
                };
                match settled {
                    Some(Reading::Date(d)) if kind == "date" => Some(d.format("%Y-%m-%d").to_string()),
                    Some(Reading::Date(d)) => Some(d.format("%Y-%m-%d 00:00:00").to_string()),
                    Some(Reading::DateTime(d)) if kind == "datetime" => Some(d.format("%Y-%m-%d %H:%M:%S").to_string()),
                    Some(Reading::DateTime(d)) => Some(d.format("%Y-%m-%d").to_string()),
                    _ => None,
                }
            }
            _ => None,
        };
        if value.is_none() && *reading != Reading::Empty {
            bad.push(file_rows[i]);
        }
        out.push(value);
    }
    if !bad.is_empty() {
        let shown: Vec<String> = bad.iter().take(3).map(|r| r.to_string()).collect();
        warnings.push(format!(
            "{} cell(s) in '{header}' are not a {kind} and were left empty (row {}{}).",
            bad.len(),
            shown.join(", "),
            if bad.len() > 3 { ", …" } else { "" }
        ));
    }

    let present: Vec<&String> = out.iter().flatten().collect();
    let distinct: HashSet<&String> = present.iter().copied().collect();
    let mut samples: Vec<String> = Vec::new();
    for v in &present {
        if !samples.contains(v) {
            samples.push((*v).clone());
            if samples.len() == 5 {
                break;
            }
        }
    }
    let numeric = kind == "int" || kind == "decimal";
    let (min, max) = if numeric {
        let numbers: Vec<f64> = present.iter().filter_map(|v| v.parse().ok()).collect();
        let lo = numbers.iter().copied().fold(f64::INFINITY, f64::min);
        let hi = numbers.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        if numbers.is_empty() { (None, None) } else { (Some(format_number(lo)), Some(format_number(hi))) }
    } else if kind == "date" || kind == "datetime" {
        (present.iter().min().map(|s| s.to_string()), present.iter().max().map(|s| s.to_string()))
    } else {
        (None, None)
    };
    // Large whole numbers that hardly repeat name things; nobody adds them up.
    let id_like = kind == "int"
        && present.len() >= 3
        && distinct.len() * 10 >= present.len() * 9
        && present.iter().all(|v| v.trim_start_matches('-').len() >= 5);

    (
        Column {
            name: name.to_string(),
            header: header.to_string(),
            source,
            kind: kind.to_string(),
            non_null: present.len(),
            distinct: distinct.len(),
            min,
            max,
            samples,
            fill_down: false,
            id_like,
            day_first,
            bad_cells: bad.len(),
        },
        out,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn table(csv: &str) -> Table {
        analyse(&Grid::from_csv_str(csv), "t.csv").unwrap()
    }

    fn column<'a>(t: &'a Table, name: &str) -> &'a Column {
        t.layout.columns.iter().find(|c| c.name == name).unwrap_or_else(|| panic!("no column {name}"))
    }

    #[test]
    fn plain_table() {
        let t = table("Store,Date,Amount\nA,16/09/2026,10.50\nB,17/09/2026,20\nA,18/09/2026,5.25\n");
        assert_eq!(t.layout.header_row, 1);
        assert_eq!(t.rows.len(), 3);
        assert_eq!(column(&t, "store").kind, "text");
        assert_eq!(column(&t, "date").kind, "date");
        assert_eq!(column(&t, "date").day_first, Some(true));
        assert_eq!(column(&t, "amount").kind, "decimal");
        assert_eq!(t.rows[0].1, vec![Some("A".into()), Some("2026-09-16".into()), Some("10.5".into())]);
        assert!(t.layout.warnings.is_empty(), "{:?}", t.layout.warnings);
    }

    #[test]
    fn preamble_blank_column_groups_and_totals() {
        // The shape of a grouped export: title, key lines, a blank column, a group
        // label printed once, subtotal rows, a grand total and a footer.
        let csv = "\
,Deposit Report,,,,
,,,,,
Centre : North,,,,,
Requested at : 16/09/2026 08:00:00,,,,,
,,,,,
Rule,Location,,Declared,Counted,Diff.
Rule A,Store 1,,100.00,100.00,0.00
,Store 2,,200.00,190.00,-10.00
Rule A Total,,,300.00,290.00,-10.00
Rule B,Store 3,,50.00,55.00,5.00
,Store 4,,70.00,70.00,0.00
,Store 5,,80.00,80.00,0.00
Rule B Total,,,200.00,205.00,5.00
Total,,,500.00,495.00,-5.00
Printed by the system,,,,,
";
        let t = table(csv);
        let l = &t.layout;
        assert_eq!(l.header_row, 6);
        assert_eq!(l.title.as_deref(), Some("Deposit Report"));
        assert_eq!(l.metadata[0].key, "Centre");
        assert_eq!(l.metadata[0].value, "North");
        let names: Vec<&str> = l.columns.iter().map(|c| c.name.as_str()).collect();
        assert_eq!(names, ["rule", "location", "declared", "counted", "diff"]);
        assert_eq!(l.row_counts.data, 5);
        assert_eq!(l.row_counts.subtotal, 2);
        assert_eq!(l.row_counts.total, 1);
        assert_eq!(l.row_counts.note, 1);
        assert!(column(&t, "rule").fill_down);
        let rules: Vec<&str> = t.rows.iter().map(|r| r.1[0].as_deref().unwrap()).collect();
        assert_eq!(rules, ["Rule A", "Rule A", "Rule B", "Rule B", "Rule B"]);
        assert_eq!(t.rows[1].0, 8, "file row of the second data row");
        let grand = l.totals.iter().find(|t| t.kind == "grand").unwrap();
        assert_eq!(grand.values["counted"], "495");
        assert_eq!(grand.values["diff"], "-5");
        let sub = &l.totals[0];
        assert_eq!(sub.group.as_deref(), Some("Rule A"));
        assert_eq!(sub.covers, Some((7, 8)));
    }

    #[test]
    fn section_rows_become_a_column() {
        let csv = "\
Sales by store,,
Item,Qty,Value
Store: North,,
Apples,3,4.50
Pears,1,2.00
Store: South,,
Apples,2,3.00
";
        let t = table(csv);
        let names: Vec<&str> = t.layout.columns.iter().map(|c| c.name.as_str()).collect();
        assert_eq!(names, ["store", "item", "qty", "value"]);
        assert_eq!(t.layout.row_counts.section, 2);
        let stores: Vec<&str> = t.rows.iter().map(|r| r.1[0].as_deref().unwrap()).collect();
        assert_eq!(stores, ["North", "North", "South"]);
        assert_eq!(column(&t, "qty").kind, "int");
        assert!(!column(&t, "item").fill_down);
    }

    #[test]
    fn identifiers_stay_text_and_placeholders_are_empty() {
        let t = table("Seal,Ref,Amount\n000123,700000000001,10\n000124,700000000002,-\n000125,700000000003,30\n");
        assert_eq!(column(&t, "seal").kind, "text");
        assert_eq!(column(&t, "ref").kind, "text");
        assert_eq!(column(&t, "amount").kind, "int");
        assert_eq!(t.rows[1].1[2], None);
        assert_eq!(t.rows[0].1[0].as_deref(), Some("000123"));
    }

    #[test]
    fn month_first_dates_are_recognised_from_the_cells() {
        let t = table("When,N\n09/16/2026,1\n09/03/2026,2\n10/01/2026,3\n");
        assert_eq!(column(&t, "when").day_first, Some(false));
        assert_eq!(t.rows[1].1[0].as_deref(), Some("2026-09-03"));
    }

    #[test]
    fn ambiguous_dates_are_assumed_day_first_and_said() {
        let t = table("When,N\n03/04/2026,1\n05/06/2026,2\n");
        assert_eq!(t.rows[0].1[0].as_deref(), Some("2026-04-03"));
        assert!(t.layout.warnings.iter().any(|w| w.contains("day first is assumed")));
    }

    #[test]
    fn header_names_are_made_safe_and_unique() {
        assert_eq!(slug("Diff."), "diff");
        assert_eq!(slug("Overall Declared"), "overall_declared");
        assert_eq!(slug("€50"), "eur_50");
        assert_eq!(slug("50"), "n_50");
        assert_eq!(slug("% of total"), "pct_of_total");
        let t = table("Seal,Seal,Amount\na,b,1\nc,d,2\n");
        let names: Vec<&str> = t.layout.columns.iter().map(|c| c.name.as_str()).collect();
        assert_eq!(names, ["seal", "seal_2", "amount"]);
    }

    #[test]
    fn a_customer_called_total_something_is_data() {
        let t = table("Customer,Region,Amount\nTotal Produce Ltd,East,10\nAcme,West,20\nTotal,,30\n");
        assert_eq!(t.layout.row_counts.data, 2);
        assert_eq!(t.layout.row_counts.total, 1);
    }

    fn refusal(csv: &str) -> String {
        analyse(&Grid::from_csv_str(csv), "t.csv").expect_err("the sheet should be refused")
    }

    fn names(t: &Table) -> Vec<&str> {
        t.layout.columns.iter().map(|c| c.name.as_str()).collect()
    }

    #[test]
    fn a_group_row_above_repeated_names_is_part_of_the_header() {
        let t = table("Store,Q1,,Q2,\n,Sales,Cost,Sales,Cost\nA,1,2,3,4\nB,5,6,7,8\nC,9,10,11,12\n");
        assert_eq!(names(&t), ["store", "q1_sales", "q1_cost", "q2_sales", "q2_cost"]);
        assert_eq!(t.layout.columns[1].header, "Q1 Sales");
        assert_eq!(t.layout.header_row, 2);
        assert_eq!(t.rows.len(), 3);
        assert!(t.layout.metadata.is_empty(), "{:?}", t.layout.metadata);
        assert!(t.layout.warnings.iter().any(|w| w.contains("rows 1 and 2")), "{:?}", t.layout.warnings);
    }

    #[test]
    fn the_second_header_row_is_not_taken_for_data() {
        // With enough rows the upper line scores as well as the lower one and comes first.
        let mut csv = "Report\n\nRegion,Store,Opened,2025,,2026,\n,,,Sales,Cost,Sales,Cost\n".to_string();
        for i in 0..40 {
            csv += &format!("North,S{i},2026-01-02,{i},2,3,4\n");
        }
        let t = table(&csv);
        assert_eq!(names(&t), ["region", "store", "opened", "n_2025_sales", "n_2025_cost", "n_2026_sales", "n_2026_cost"]);
        assert_eq!(t.rows.len(), 40);
        assert_eq!(column(&t, "n_2025_sales").kind, "int");
        assert_eq!(t.layout.title.as_deref(), Some("Report"));
    }

    #[test]
    fn a_title_or_key_line_above_a_header_is_not_a_group_row() {
        let t = table("Sales report,,\nItem,Qty,Value\nA,1,2\nB,3,4\n");
        assert_eq!(names(&t), ["item", "qty", "value"]);
        assert_eq!(t.layout.title.as_deref(), Some("Sales report"));
        let t = table("Printed by,J. Doe,\nItem,Qty,Value\nA,1,2\nB,3,4\n");
        assert_eq!(names(&t), ["item", "qty", "value"]);
        assert_eq!(t.layout.metadata[0].value, "J. Doe");
    }

    #[test]
    fn a_second_table_below_the_first_is_refused() {
        let e = refusal("Region,Sales\nNorth,1\nSouth,2\nEast,3\n,\n,\nEmployee,Hours,Rate\nAnn,5,6\nBob,7,8\n");
        assert!(e.contains("more than one table") && e.contains("row 7") && e.contains("Employee"), "{e}");
        // A line naming the second table does not hide it.
        let e = refusal("Region,Sales\nNorth,1\nSouth,2\n\nStaff\nEmployee,Hours\nAnn,5\nBob,7\n");
        assert!(e.contains("more than one table"), "{e}");
    }

    #[test]
    fn a_smaller_table_above_the_main_one_is_refused() {
        let mut csv = "Region,Sales,Cost\nNorth,1,2\nSouth,2,3\n\nEmployee,Hours,Rate,Pay\n".to_string();
        for i in 0..30 {
            csv += &format!("P{i},5,6,30\n");
        }
        assert!(refusal(&csv).contains("more than one table"));
    }

    #[test]
    fn a_second_table_after_a_grand_total_is_refused() {
        let e = refusal("Region,Sales\nNorth,1\nSouth,2\nTotal,3\n\nEmployee,Hours\nAnn,5\nBob,7\n");
        assert!(e.contains("more than one table"), "{e}");
    }

    #[test]
    fn tables_side_by_side_are_refused() {
        let e = refusal("Region,Sales,,Employee,Hours\nNorth,1,,Ann,5\nSouth,2,,Bob,6\n,,,Cy,7\n,,,Di,8\n");
        assert!(e.contains("more than one table") && e.contains("side by side"), "{e}");
    }

    #[test]
    fn footers_key_lines_and_gaps_are_not_second_tables() {
        let t = table("Item,Qty,Value\nA,1,2\nB,3,4\n,,\nPrepared by,J. Doe,\nPrinted on,2026-07-01,\nRows,2,\n");
        assert_eq!(t.rows.iter().filter(|r| r.1[0].as_deref() == Some("A")).count(), 1);
        let t = table("Item,Qty,Value\nA,1,2\nB,3,4\n,,\nC,5,6\nD,7,8\n");
        assert_eq!(t.rows.len(), 4);
        // Labels printed once on the left of a blank column are one table.
        let t = table("Rule,Store,,Amount,Fee\nR1,S1,,1,2\nR2,S2,,3,4\n,,,5,6\n,,,7,8\n");
        assert_eq!(t.rows.len(), 4);
    }

    #[test]
    fn a_header_printed_again_on_a_new_page_is_not_data() {
        let t = table("Item,Qty,Value\nA,1,2\nB,3,4\n,,\nItem,Qty,Value\nC,5,6\n");
        assert_eq!(t.rows.len(), 3);
        assert_eq!(column(&t, "qty").kind, "int");
    }

    #[test]
    fn no_table_is_an_error() {
        assert!(analyse(&Grid::from_csv_str("just a line\nanother\n"), "x.csv").is_err());
    }

    #[test]
    fn same_columns_same_fingerprint() {
        let a = table("A,B\n1,2\n3,4\n");
        let b = table("Report\n\nA,B\n9,8\n7,6\n5,4\n");
        assert_eq!(a.layout.fingerprint, b.layout.fingerprint);
    }

    #[test]
    fn spreadsheet_letters() {
        assert_eq!(letter(0), "A");
        assert_eq!(letter(25), "Z");
        assert_eq!(letter(26), "AA");
        assert_eq!(letter(27), "AB");
    }
}
