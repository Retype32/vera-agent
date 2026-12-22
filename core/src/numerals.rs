//! Figures that a column writes as text, and the custom it writes them by.
//!
//! One cell cannot say whether "1.234" is one and a bit or over a thousand; the rest of its
//! column, or of the sheet, often can. The same goes for "12%" or "3 kg": the unit can be taken
//! off only when every figure in the column has it. So a column is looked at as a whole here,
//! and gets a `Style`. A column that would not be figures even so keeps its text untouched.

use crate::grid::Cell;
use crate::values::{is_no_figure, parse_number, read_cell, Reading};

/// Which mark comes before the decimals.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Decimal {
    Comma,
    Point,
}

/// How one column writes its figures.
#[derive(Debug, Clone, Default)]
pub struct Style {
    /// False for a column that is read cell by cell, with nothing taken off.
    lenient: bool,
    decimal: Option<Decimal>,
    unit: Option<String>,
    /// Cells with a mark or a footnote beside the figure.
    marked: usize,
    /// Brackets hold the error of the estimate above, as where estimates have stars.
    errors: bool,
    /// A figure as written that the custom reads otherwise than it would be read alone.
    example: Option<String>,
}

/// Units that stand after a figure. A word outside this list may be part of a name ("7A", "46th").
const UNITS: [&str; 42] = [
    "%", "kg", "mg", "µg", "km", "cm", "mm", "ml", "ha", "m²", "m2", "km²", "km2", "m³", "m3", "kwh", "mwh", "gwh", "kw",
    "mw", "°c", "gb", "mb", "hrs", "hours", "min", "mins", "minutes", "sec", "seconds", "days", "weeks", "months", "years",
    "pcs", "units", "tonnes", "tons", "litres", "km/h", "g", "h",
];

const CURRENCIES: [&str; 18] = [
    "EUR", "USD", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "TRY", "JPY", "CNY", "INR", "AUD", "CAD",
    "NZD",
];

/// Codes statistics offices print where a figure is withheld or not known, and the errors a
/// spreadsheet leaves. They are words elsewhere, so they count as blanks only in a column that
/// is mostly figures. "low" and "BLQ" (too small to measure) are not here, nor is "<0.001":
/// as blanks they would be missing from "which is lowest?".
fn is_code(text: &str) -> bool {
    let t = text.trim().trim_matches(['[', ']', '(', ')']).trim().to_ascii_lowercase();
    let flagged = t.strip_suffix("..").is_some_and(|f| f.trim().chars().count() == 1);
    flagged
        || matches!(
            t.as_str(),
            "c" | "nsd" | "confidential" | "withheld" | "not known" | "unknown" | "tbc" | "tba"
                | "#div/0!" | "#ref!" | "#value!" | "#name?" | "#num!" | "#null!"
        )
}

/// Take marks and footnotes off the end of a figure: "0.41*", "1,234†", "2.05 [b]", "15 r".
/// Also says whether a bare letter was among them.
fn without_marks(text: &str) -> (&str, bool) {
    let mut rest = text.trim();
    let mut letter = false;
    loop {
        let before = rest;
        rest = rest.trim_end_matches(['*', '†', '‡', '§', '¹', '²', '³']).trim_end();
        for (open, close) in [('[', ']'), ('(', ')')] {
            let Some((head, note)) = rest.strip_suffix(close).and_then(|t| t.rsplit_once(open)) else { continue };
            // "(3)" may be a second figure, as in a count and its share.
            let one_letter = note.chars().count() == 1 && note.chars().all(char::is_alphabetic);
            let numbered = open == '[' && note.len() <= 2 && note.chars().all(|c| c.is_ascii_digit());
            if !head.trim().is_empty() && (one_letter || numbered || note.to_lowercase().starts_with("note ")) {
                rest = head.trim_end();
            }
        }
        // r: revised, p: provisional, e: estimated.
        if let Some(head) = rest.strip_suffix(['r', 'p', 'e']) {
            if head.trim_end().ends_with(|c: char| c.is_ascii_digit()) {
                rest = head.trim_end();
                letter = true;
            }
        }
        if rest == before {
            return (rest, letter);
        }
    }
}

/// The unit beside a figure and the figure without it.
fn split_unit(text: &str) -> Option<(&str, &str)> {
    let t = text.trim();
    if let Some((unit, figure)) = t.split_once(' ').filter(|(u, _)| CURRENCIES.contains(u)) {
        return Some((figure.trim(), unit));
    }
    let end = t.rfind(|c: char| c.is_ascii_digit() || c == ')').map(|i| i + 1)?;
    // The 2 of "m2" belongs to the unit.
    let end = match &t[..end] {
        head if head.ends_with("m2") || head.ends_with("m3") => head.trim_end_matches(['m', 'k', '2', '3']).len(),
        _ => end,
    };
    let (figure, unit) = (t[..end].trim(), t[end..].trim());
    let known = CURRENCIES.contains(&unit) || UNITS.contains(&unit.to_lowercase().as_str());
    // One letter right after a number is more often part of a name.
    let apart = unit.chars().count() > 1 || unit == "%" || t[end..].starts_with(' ');
    (known && apart && !figure.is_empty()).then_some((figure, unit))
}

/// Which decimal mark a figure shows, when it can only be read one way.
fn shown(figure: &str) -> Option<Decimal> {
    parse_number(figure)?;
    let digits = figure.trim_matches(|c: char| !c.is_ascii_digit());
    let (points, commas) = (digits.matches('.').count(), digits.matches(',').count());
    let single = |mark: char| {
        let (whole, part) = digits.split_once(mark)?;
        (part.len() != 3 || whole == "0" || whole.len() > 3).then_some(())
    };
    match (points, commas) {
        (0, 0) => None,
        (1, 0) => single('.').map(|()| Decimal::Point),
        (0, 1) => single(',').map(|()| Decimal::Comma),
        // Marks that repeat group the thousands, so the other one is for decimals.
        (_, 0) => Some(Decimal::Comma),
        (0, _) => Some(Decimal::Point),
        _ if digits.rfind(',') > digits.rfind('.') => Some(Decimal::Comma),
        _ => Some(Decimal::Point),
    }
}

/// The one custom these figures show, or `None` when they show none or both.
fn agreed(shown: impl Iterator<Item = Option<Decimal>>) -> (Option<Decimal>, bool) {
    let (mut found, mut mixed) = (None, false);
    for mark in shown.flatten() {
        mixed |= found.is_some_and(|f| f != mark);
        found = Some(mark);
    }
    (found.filter(|_| !mixed), mixed)
}

fn in_brackets(text: &str) -> bool {
    text.starts_with('(') && text.ends_with(')')
}

fn texts(cells: &[Cell]) -> impl Iterator<Item = &str> {
    cells.iter().filter_map(Cell::as_text)
}

impl Style {
    /// A figure of this column, with its unit and marks taken off.
    fn bare<'a>(&self, text: &'a str) -> (&'a str, bool) {
        let (rest, letter) = without_marks(text);
        match (&self.unit, split_unit(rest)) {
            (Some(unit), Some((figure, own))) if own.eq_ignore_ascii_case(unit) => (figure, letter),
            _ => (rest, letter),
        }
    }

    fn number(&self, figure: &str) -> Option<(f64, bool)> {
        let grouped_by_point = || figure.matches('.').count() == 1 && !figure.contains(',') && shown(figure).is_none();
        match self.decimal {
            Some(Decimal::Comma) if figure.contains(',') && !figure.contains('.') => parse_number(&figure.replace(',', ".")),
            Some(Decimal::Comma) if grouped_by_point() => parse_number(&figure.replace('.', "")),
            _ => parse_number(figure),
        }
    }

    /// What a cell of this column holds.
    pub fn read(&self, cell: &Cell) -> Reading {
        let plain = read_cell(cell);
        let Some(text) = cell.as_text().filter(|_| self.lenient) else { return plain };
        if !matches!(plain, Reading::Num { .. } | Reading::Text(_)) {
            return plain;
        }
        if self.errors && in_brackets(text) {
            return Reading::Text("..".into());
        }
        if let Some((value, integral)) = self.number(self.bare(text).0) {
            return Reading::Num { value, integral };
        }
        if is_code(text) { Reading::Text("..".into()) } else { plain }
    }

    /// The style of one column, given the custom the rest of the sheet shows.
    fn of(cells: &[Cell], sheet: Option<Decimal>) -> Style {
        let filled = cells.iter().filter(|c| !c.is_empty()).count();
        // A unit is taken off only when all figures have the same one.
        let mut units = texts(cells).filter(|t| !is_no_figure(t) && !is_code(t)).map(|t| split_unit(without_marks(t).0));
        let unit = match units.next().flatten() {
            Some((_, first)) if units.all(|u| u.is_some_and(|(_, own)| own.eq_ignore_ascii_case(first))) => {
                Some(first.to_string())
            }
            _ => None,
        };
        // Numbers without the unit beside figures that have it are another kind of figure.
        let unit = unit.filter(|_| !cells.iter().any(|c| matches!(c, Cell::Num(_))));
        // Under starred estimates, brackets hold the error of the one above, not a loss.
        let errors = texts(cells).any(|t| t.contains('*') && !is_no_figure(t)) && texts(cells).any(in_brackets);
        let mut style = Style { lenient: true, unit, errors, ..Style::default() };
        let (own, mixed) = agreed(texts(cells).map(|t| shown(style.bare(t).0)));
        style.decimal = if mixed { None } else { own.or(sheet) };

        let (mut figures, mut blanks, mut codes, mut letters) = (0, 0, 0, 0);
        for cell in cells.iter().filter(|c| !c.is_empty()) {
            let text = cell.as_text().unwrap_or("");
            match style.read(cell) {
                Reading::Num { value, .. } => {
                    figures += 1;
                    letters += usize::from(style.bare(text).1);
                    style.marked += usize::from(without_marks(text).0 != text.trim());
                    if matches!(read_cell(cell), Reading::Num { value: alone, .. } if alone != value) {
                        style.example.get_or_insert_with(|| text.to_string());
                    }
                }
                Reading::Text(t) if is_no_figure(&t) => {
                    blanks += 1;
                    codes += usize::from(!is_no_figure(text));
                }
                _ => {}
            }
        }
        // As many strays as `type_column` allows.
        let all_figures = figures > 0 && figures + blanks + filled / 20 >= filled;
        if all_figures && letters * 2 <= figures && (codes == 0 || blanks <= figures) {
            style
        } else {
            Style::default()
        }
    }

    /// What was taken off or decided, for the person to see.
    pub fn notes(&self, header: &str) -> Vec<String> {
        let mut said = Vec::new();
        if let Some(text) = &self.example {
            let custom = if self.decimal == Some(Decimal::Comma) { "decimal comma" } else { "decimal point" };
            said.push(format!("The numbers in '{header}' are written with a {custom}, so '{text}' is read that way."));
        }
        if let Some(unit) = &self.unit {
            said.push(format!("The figures in '{header}' are in {unit}, which is printed beside each of them."));
        }
        if self.errors {
            said.push(format!(
                "Figures in brackets in '{header}' are taken for the errors of the estimates above them and left out."
            ));
        }
        if self.marked > 0 {
            said.push(format!(
                "{} figure(s) in '{header}' have marks or notes beside them, such as a star; the figure was read without.",
                self.marked
            ));
        }
        said
    }
}

/// The style of each column of a table.
pub fn styles(columns: &[Vec<Cell>]) -> Vec<Style> {
    let alone: Vec<Style> = columns.iter().map(|cells| Style::of(cells, None)).collect();
    // Only columns of figures say how the sheet writes its numbers: "11,21" may be two codes.
    let says = alone.iter().zip(columns).filter(|(s, cells)| s.lenient && texts(cells).count() >= 2);
    let (sheet, _) = agreed(says.map(|(s, _)| s.decimal));
    match sheet {
        Some(_) => columns.iter().map(|cells| Style::of(cells, sheet)).collect(),
        None => alone,
    }
}
