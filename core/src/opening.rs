//! What a file really is, whatever its name ends in.
//!
//! Programs save an old workbook under .xlsx, and plain text or a web page under .xls, and
//! Excel opens them all the same. Judged by its name alone such a file "cannot be opened". The
//! first bytes say what it is.

use std::fs::File;
use std::io::Read;
use std::path::Path;

const OLD_WORKBOOK: [u8; 8] = [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1];

/// The ending that fits the file's content: `named`, unless the content is of another kind.
pub fn true_ending(path: &Path, named: &str) -> Result<String, String> {
    let mut start = Vec::new();
    let file = File::open(path).map_err(|e| format!("cannot read file: {e}"))?;
    file.take(512).read_to_end(&mut start).map_err(|e| format!("cannot read file: {e}"))?;
    let workbook = matches!(named, "xlsx" | "xlsm" | "xls" | "xlsb" | "ods");
    if !workbook && !matches!(named, "csv" | "tsv" | "txt") {
        return Ok(named.to_string());
    }
    if start.starts_with(&OLD_WORKBOOK) {
        return Ok("xls".into());
    }
    if start.starts_with(b"PK\x03\x04") {
        // The other kinds are zip archives too, and there the name is right.
        return Ok(if matches!(named, "xlsm" | "xlsb" | "ods") { named } else { "xlsx" }.into());
    }
    if !workbook {
        return Ok(named.to_string());
    }
    let text = decoded(&start);
    let head = text.trim_start_matches('\u{feff}').trim_start();
    if head.starts_with('<') {
        return Err(format!(
            "this .{named} file is a web page or XML inside, not a workbook. Open it in Excel, save it as .xlsx and load it again"
        ));
    }
    // Old formats and damaged files have control characters; text has none but tabs and line ends.
    let is_text = !head.is_empty() && !head.chars().any(|c| c < ' ' && !matches!(c, '\t' | '\r' | '\n'));
    Ok(if is_text && head.contains(['\t', ',', ';']) { "csv" } else { named }.into())
}

/// The bytes of a text file as text. Excel's "Unicode text" is UTF-16 and says so in its first
/// two bytes; other Windows exports are often not UTF-8.
pub fn decoded(bytes: &[u8]) -> String {
    let wide = |rest: &[u8], unit: fn([u8; 2]) -> u16| {
        let units: Vec<u16> = rest.chunks_exact(2).map(|b| unit([b[0], b[1]])).collect();
        String::from_utf16_lossy(&units)
    };
    match bytes {
        [0xFF, 0xFE, rest @ ..] => return wide(rest, u16::from_le_bytes),
        [0xFE, 0xFF, rest @ ..] => return wide(rest, u16::from_be_bytes),
        _ => {}
    }
    let bytes = bytes.strip_prefix(b"\xEF\xBB\xBF").unwrap_or(bytes);
    match std::str::from_utf8(bytes) {
        Ok(text) => text.to_string(),
        Err(_) => bytes.iter().map(|&b| b as char).collect(),
    }
}
