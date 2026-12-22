//! Recognising numbers and dates written as text, and writing values in one plain form.

use chrono::{NaiveDate, NaiveDateTime, NaiveTime};

use crate::grid::Cell;

/// What a single cell could be, before its column's type is decided.
#[derive(Debug, Clone, PartialEq)]
pub enum Reading {
    Empty,
    /// A number; `integral` is false as soon as the text or value shows decimals.
    Num { value: f64, integral: bool },
    Date(NaiveDate),
    DateTime(NaiveDateTime),
    /// A day/month pair whose order the cell alone cannot settle (03/04/2026).
    AmbiguousDate { a: u32, b: u32, year: i32, time: Option<NaiveTime> },
    Bool(bool),
    Text(String),
}

pub fn read_cell(cell: &Cell) -> Reading {
    match cell {
        Cell::Empty => Reading::Empty,
        Cell::Num(v) => Reading::Num { value: *v, integral: v.fract() == 0.0 },
        Cell::Date(d) => Reading::Date(*d),
        Cell::DateTime(d) => Reading::DateTime(*d),
        Cell::Bool(b) => Reading::Bool(*b),
        Cell::Text(s) => read_text(s),
    }
}

pub fn read_text(raw: &str) -> Reading {
    let s = raw.trim();
    if s.is_empty() {
        return Reading::Empty;
    }
    if let Some(reading) = parse_date(s) {
        return reading;
    }
    if let Some((value, integral)) = parse_number(s) {
        return Reading::Num { value, integral };
    }
    match s.to_ascii_lowercase().as_str() {
        "true" | "yes" => Reading::Bool(true),
        "false" | "no" => Reading::Bool(false),
        _ => Reading::Text(s.to_string()),
    }
}

/// Digits that name something rather than count it: leading zeros or very long runs.
pub fn looks_like_identifier(s: &str) -> bool {
    let t = s.trim();
    let digits = t.chars().all(|c| c.is_ascii_digit());
    digits && ((t.len() > 1 && t.starts_with('0')) || t.len() >= 12)
}

/// Parse "1,234.50", "€ 79,000", "(12.00)", "12,50", "1.234,56", "15-", "12%".
/// Returns the value and whether it was written without decimals.
pub fn parse_number(raw: &str) -> Option<(f64, bool)> {
    let mut s = raw.trim().to_string();
    if s.is_empty() || looks_like_identifier(&s) {
        return None;
    }
    let mut negative = false;
    if s.starts_with('(') && s.ends_with(')') && s.len() > 2 {
        negative = true;
        s = s[1..s.len() - 1].to_string();
    }
    // Spaces may group thousands ("1 204 300"). "152 37" is two numbers, not 15237.
    let words: Vec<&str> = s.split_whitespace().collect();
    let digits_first = |w: &str| w.chars().take_while(char::is_ascii_digit).count();
    if words.windows(2).any(|w| w[0].ends_with(|c: char| c.is_ascii_digit()) && !matches!(digits_first(w[1]), 0 | 3)) {
        return None;
    }
    // A minus sign as it is printed; a dash serves for one right before a digit.
    let printed = s.strip_prefix(['\u{2212}', '\u{2013}']).filter(|t| t.starts_with(|c: char| c.is_ascii_digit()));
    if let Some(rest) = printed {
        s = format!("-{rest}");
    }
    s = s
        .chars()
        .filter(|c| !matches!(c, '€' | '$' | '£' | ' ' | '\u{a0}' | '\u{202f}'))
        .collect();
    if let Some(rest) = s.strip_suffix('-') {
        negative = !negative;
        s = rest.to_string();
    }
    if let Some(rest) = s.strip_prefix('-') {
        negative = !negative;
        s = rest.to_string();
    } else if let Some(rest) = s.strip_prefix('+') {
        s = rest.to_string();
    }
    if s.is_empty() || !s.chars().all(|c| c.is_ascii_digit() || c == '.' || c == ',') {
        return None;
    }
    if !s.chars().any(|c| c.is_ascii_digit()) {
        return None;
    }
    let dots = s.matches('.').count();
    let commas = s.matches(',').count();
    let normal = match (dots, commas) {
        (0, 0) => s.clone(),
        (1, 0) => s.clone(),
        (0, 1) => {
            // "12,50" is a decimal comma; "1,234" is a thousands separator.
            let after = s.len() - s.find(',').unwrap() - 1;
            let before = s.find(',').unwrap();
            // "0,127" too is a decimal: no thousands begin with a nought.
            if after == 3 && (1..=3).contains(&before) && !s.starts_with('0') {
                s.replace(',', "")
            } else {
                s.replace(',', ".")
            }
        }
        (_, 0) => {
            if !grouped(&s, '.') {
                return None;
            }
            s.replace('.', "")
        }
        (0, _) => {
            if !grouped(&s, ',') {
                return None;
            }
            s.replace(',', "")
        }
        _ => {
            // Both present: the one that comes last is the decimal mark.
            let last_dot = s.rfind('.').unwrap();
            let last_comma = s.rfind(',').unwrap();
            if last_dot > last_comma {
                if dots != 1 {
                    return None;
                }
                s.replace(',', "")
            } else {
                if commas != 1 {
                    return None;
                }
                s.replace('.', "").replace(',', ".")
            }
        }
    };
    let value: f64 = normal.parse().ok()?;
    let integral = !normal.contains('.');
    Some((if negative { -value } else { value }, integral))
}

/// True when every group after the first separator has exactly three digits.
fn grouped(s: &str, sep: char) -> bool {
    let mut parts = s.split(sep);
    let first = parts.next().unwrap_or("");
    !first.is_empty() && first.len() <= 3 && parts.all(|p| p.len() == 3)
}

const MONTHS: [&str; 12] = [
    "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
];

fn parse_time(s: &str) -> Option<NaiveTime> {
    let parts: Vec<&str> = s.split(':').collect();
    if parts.len() < 2 || parts.len() > 3 {
        return None;
    }
    let h: u32 = parts[0].parse().ok()?;
    let m: u32 = parts[1].parse().ok()?;
    let sec: u32 = match parts.get(2) {
        Some(p) => p.split('.').next()?.parse().ok()?,
        None => 0,
    };
    NaiveTime::from_hms_opt(h, m, sec)
}

fn with_time(date: NaiveDate, time: Option<NaiveTime>) -> Reading {
    match time {
        Some(t) if t != NaiveTime::MIN => Reading::DateTime(date.and_time(t)),
        _ => Reading::Date(date),
    }
}

pub fn parse_date(raw: &str) -> Option<Reading> {
    let s = raw.trim();
    if s.len() < 6 || s.len() > 30 || !s.as_bytes()[0].is_ascii_digit() {
        return None;
    }
    // "16 Sep 2026" has spaces of its own.
    let words: Vec<&str> = s.split_whitespace().collect();
    if words.len() >= 3 {
        if let (Ok(day), Some(month), Ok(year)) = (
            words[0].parse::<u32>(),
            MONTHS.iter().position(|m| words[1].to_ascii_lowercase().starts_with(m)),
            words[2].trim_end_matches(',').parse::<i32>(),
        ) {
            let time = match words.get(3) {
                Some(t) => Some(parse_time(t)?),
                None => None,
            };
            if words.len() <= 4 {
                return NaiveDate::from_ymd_opt(year, month as u32 + 1, day).map(|d| with_time(d, time));
            }
        }
    }
    // Split an optional time off: "16/09/2026 14:05:00" or "2026-09-16T14:05:00".
    let (date_part, time) = match s.find([' ', 'T']) {
        Some(i) if s[i + 1..].contains(':') => (&s[..i], Some(parse_time(s[i + 1..].trim())?)),
        _ => (s, None),
    };
    let sep = date_part.chars().find(|c| matches!(c, '/' | '-' | '.'))?;
    let parts: Vec<&str> = date_part.split(sep).collect();
    if parts.len() != 3 || parts.iter().any(|p| p.is_empty() || !p.chars().all(|c| c.is_ascii_digit())) {
        return None;
    }
    if parts[0].len() == 4 {
        let date = NaiveDate::from_ymd_opt(parts[0].parse().ok()?, parts[1].parse().ok()?, parts[2].parse().ok()?)?;
        return Some(with_time(date, time));
    }
    if parts[2].len() != 4 || parts[0].len() > 2 || parts[1].len() > 2 {
        return None;
    }
    let a: u32 = parts[0].parse().ok()?;
    let b: u32 = parts[1].parse().ok()?;
    let year: i32 = parts[2].parse().ok()?;
    if !(1900..=2200).contains(&year) || a == 0 || b == 0 {
        return None;
    }
    match (a > 12, b > 12) {
        (true, true) => None,
        (true, false) => NaiveDate::from_ymd_opt(year, b, a).map(|d| with_time(d, time)),
        (false, true) => NaiveDate::from_ymd_opt(year, a, b).map(|d| with_time(d, time)),
        (false, false) => Some(Reading::AmbiguousDate { a, b, year, time }),
    }
}

/// For a d/m/yyyy text, whether the cell itself shows the day comes first.
pub fn day_first_hint(raw: &str) -> Option<bool> {
    let s = raw.trim();
    let date = s.split([' ', 'T']).next()?;
    let sep = date.chars().find(|c| matches!(c, '/' | '-' | '.'))?;
    let parts: Vec<&str> = date.split(sep).collect();
    if parts.len() != 3 || parts[0].len() > 2 || parts[2].len() != 4 {
        return None;
    }
    let a: u32 = parts[0].parse().ok()?;
    let b: u32 = parts[1].parse().ok()?;
    match (a > 12, b > 12) {
        (true, false) => Some(true),
        (false, true) => Some(false),
        _ => None,
    }
}

/// Settle an ambiguous day/month pair once the column's order is known.
pub fn resolve_date(a: u32, b: u32, year: i32, time: Option<NaiveTime>, day_first: bool) -> Option<Reading> {
    let (day, month) = if day_first { (a, b) } else { (b, a) };
    NaiveDate::from_ymd_opt(year, month, day).map(|d| with_time(d, time))
}

/// A number in plain form: no exponent, no thousands separators, at most six decimals.
pub fn format_number(value: f64) -> String {
    if value.fract() == 0.0 && value.abs() < 1e15 {
        return format!("{}", value as i64);
    }
    let text = format!("{value:.6}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text == "-0" {
        "0".to_string()
    } else {
        text.to_string()
    }
}

/// Is this text a way to print "no figure here"? Published tables fill such cells with a dash,
/// two dots or a note. In a column of figures they are blanks, not words.
pub fn is_no_figure(s: &str) -> bool {
    let t = s.trim().trim_matches(['[', ']', '(', ')']).trim().to_ascii_lowercase();
    matches!(
        t.as_str(),
        "-" | "--" | "~" | "–" | "—" | "−" | "." | ".." | "..." | "…" | ":" | "*" | "**" | "n/a" | "na" | "n.a." | "n.a"
            | "#n/a" | "nd" | "n.d." | "nr" | "x" | "z" | "null" | "none" | "no data" | "not available"
            | "not applicable" | "not reported" | "missing" | "suppressed"
    )
}

/// Text for showing any raw cell (headers, labels, samples). A line break inside a cell is
/// how it was made to fit, so it reads as a space.
pub fn cell_text(cell: &Cell) -> String {
    match cell {
        Cell::Empty => String::new(),
        Cell::Text(s) => s.split_whitespace().collect::<Vec<_>>().join(" "),
        Cell::Num(v) => format_number(*v),
        Cell::Date(d) => d.format("%Y-%m-%d").to_string(),
        Cell::DateTime(d) => d.format("%Y-%m-%d %H:%M:%S").to_string(),
        Cell::Bool(b) => b.to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn num(s: &str) -> Option<f64> {
        parse_number(s).map(|(v, _)| v)
    }

    #[test]
    fn numbers_in_the_forms_reports_use() {
        assert_eq!(num("1,234.50"), Some(1234.5));
        assert_eq!(num("€ 79,000"), Some(79000.0));
        assert_eq!(num("(12.00)"), Some(-12.0));
        assert_eq!(num("12,50"), Some(12.5));
        assert_eq!(num("1.234,56"), Some(1234.56));
        assert_eq!(num("15-"), Some(-15.0));
        assert_eq!(num("-0.5"), Some(-0.5));
        assert_eq!(num("1,234,567"), Some(1234567.0));
        assert_eq!(num("1.234.567"), Some(1234567.0));
    }

    #[test]
    fn things_that_are_not_numbers() {
        assert_eq!(num("Store 003"), None);
        assert_eq!(num("00123"), None, "leading zeros name something");
        assert_eq!(num("123456789012"), None, "twelve digits name something");
        assert_eq!(num("1.2.3"), None);
        assert_eq!(num("-"), None);
        assert_eq!(num("12%"), None);
    }

    #[test]
    fn integral_follows_the_writing() {
        assert_eq!(parse_number("12"), Some((12.0, true)));
        assert_eq!(parse_number("12.00"), Some((12.0, false)));
    }

    #[test]
    fn dates() {
        let d = |y, m, dd| Reading::Date(NaiveDate::from_ymd_opt(y, m, dd).unwrap());
        assert_eq!(parse_date("2026-09-16"), Some(d(2026, 9, 16)));
        assert_eq!(parse_date("16/09/2026"), Some(d(2026, 9, 16)));
        assert_eq!(parse_date("09/16/2026"), Some(d(2026, 9, 16)));
        assert_eq!(parse_date("16.09.2026"), Some(d(2026, 9, 16)));
        assert_eq!(parse_date("16 Sep 2026"), Some(d(2026, 9, 16)));
        assert_eq!(parse_date("16/09/2026 00:00:00"), Some(d(2026, 9, 16)));
        assert!(matches!(parse_date("16/09/2026 14:05"), Some(Reading::DateTime(_))));
        assert!(matches!(parse_date("03/04/2026"), Some(Reading::AmbiguousDate { a: 3, b: 4, .. })));
        assert!(matches!(parse_date("16 Sep 2026 14:05"), Some(Reading::DateTime(_))));
        assert_eq!(day_first_hint("16/09/2026"), Some(true));
        assert_eq!(day_first_hint("09/16/2026 10:00"), Some(false));
        assert_eq!(day_first_hint("03/04/2026"), None);
        assert_eq!(parse_date("12.50"), None);
        assert_eq!(parse_date("1,234.50"), None);
        assert_eq!(parse_date("32/13/2026"), None);
    }

    #[test]
    fn plain_numbers() {
        assert_eq!(format_number(79000.0), "79000");
        assert_eq!(format_number(12.5), "12.5");
        assert_eq!(format_number(0.1 + 0.2), "0.3");
        assert_eq!(format_number(-1234.56), "-1234.56");
    }
}
