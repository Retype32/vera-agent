//! `vera-core`: the command-line face of the core. JSON in, JSON out.
//!
//!   vera-core layout FILE [--sheet NAME] [--table N] [--out DATA.csv]
//!   vera-core sheets FILE
//!   vera-core check        < {"schema": …, "plan": …, "limits": …}
//!   vera-core compile      < the same
//!   vera-core plan-schema  < {"schema": …, "limits": …}
//!   vera-core solve        < {"items": […], "target": "350.00", …}
//!
//! Every command prints one JSON object. A request that cannot be served at all (a
//! missing file, input that is not JSON) prints {"ok": false, "error": …} and exits 2.

use std::io::Read;
use std::path::PathBuf;
use std::process::ExitCode;

use serde::Deserialize;
use serde_json::{json, Value};
use vera_core::{layout, plan, solve};

#[derive(Deserialize)]
struct PlanRequest {
    schema: plan::Schema,
    #[serde(default)]
    limits: plan::Limits,
    #[serde(default)]
    plan: Value,
}

fn stdin_json<T: for<'de> Deserialize<'de>>() -> Result<T, String> {
    let mut text = String::new();
    std::io::stdin().read_to_string(&mut text).map_err(|e| format!("cannot read input: {e}"))?;
    serde_json::from_str(&text).map_err(|e| format!("the input is not the expected JSON: {e}"))
}

fn checked(request: &PlanRequest) -> plan::Checked {
    match plan::parse(&request.plan) {
        Ok(parsed) => plan::check(&request.schema, &request.limits, &parsed),
        Err(issue) => plan::Checked { ok: false, errors: vec![issue], warnings: vec![], plan: None, steps: vec![] },
    }
}

/// What each table on a sheet is, in enough words to choose one.
fn summaries(found: &[layout::Table]) -> Vec<Value> {
    found
        .iter()
        .enumerate()
        .map(|(i, t)| {
            json!({
                "table": i + 1,
                "title": t.layout.title,
                "header_row": t.layout.header_row,
                "rows": t.rows.len(),
                "columns": t.layout.columns.iter().map(|c| if c.header.is_empty() { &c.name } else { &c.header }).collect::<Vec<_>>(),
            })
        })
        .collect()
}

fn run(args: &[String]) -> Result<Value, String> {
    let command = args.first().map(String::as_str).unwrap_or("");
    match command {
        "layout" => {
            let mut file: Option<PathBuf> = None;
            let mut sheet: Option<String> = None;
            let mut out: Option<PathBuf> = None;
            let mut number: Option<usize> = None;
            let mut rest = args[1..].iter();
            while let Some(arg) = rest.next() {
                match arg.as_str() {
                    "--sheet" => sheet = Some(rest.next().ok_or("--sheet needs a name")?.clone()),
                    "--out" => out = Some(PathBuf::from(rest.next().ok_or("--out needs a path")?)),
                    "--table" => {
                        let text = rest.next().ok_or("--table needs a number")?;
                        number = Some(text.parse().map_err(|_| format!("'{text}' is not a table number"))?);
                    }
                    other if file.is_none() => file = Some(PathBuf::from(other)),
                    other => return Err(format!("unexpected argument '{other}'")),
                }
            }
            let file = file.ok_or("layout needs a file")?;
            let grid = vera_core::grid::Grid::read(&file, sheet.as_deref())?;
            let name = file.file_name().and_then(|n| n.to_str()).unwrap_or("");
            let table = match (number, layout::analyse(&grid, name)) {
                (None, Ok(table)) => table,
                (Some(1), Ok(table)) => table,
                (Some(n), Ok(_)) => return Err(format!("there is no table {n}: this sheet holds one table")),
                // Which table is meant is for the person to say, so the choice is listed.
                (None, Err(error)) => {
                    let found = layout::tables(&grid, name).unwrap_or_default();
                    if found.is_empty() {
                        return Err(error);
                    }
                    return Ok(json!({"ok": false, "error": error, "tables": summaries(&found)}));
                }
                (Some(n), Err(_)) => {
                    let mut found = layout::tables(&grid, name)?;
                    if n == 0 || n > found.len() {
                        return Err(format!("there is no table {n}: this sheet holds {} tables", found.len()));
                    }
                    found.swap_remove(n - 1)
                }
            };
            if let Some(out) = out {
                table.write_csv(&out)?;
            }
            let mut value = serde_json::to_value(&table.layout).map_err(|e| e.to_string())?;
            value["ok"] = json!(true);
            Ok(value)
        }
        "sheets" => {
            let file = args.get(1).ok_or("sheets needs a file")?;
            let found = vera_core::grid::sheets(std::path::Path::new(file))?;
            Ok(json!({"ok": true, "sheets": found}))
        }
        "check" => {
            let request: PlanRequest = stdin_json()?;
            serde_json::to_value(checked(&request)).map_err(|e| e.to_string())
        }
        "compile" => {
            let request: PlanRequest = stdin_json()?;
            let result = checked(&request);
            let compiled = plan::compile(&request.schema, &request.limits, &result);
            let mut value = serde_json::to_value(&result).map_err(|e| e.to_string())?;
            value["compiled"] = serde_json::to_value(compiled).map_err(|e| e.to_string())?;
            Ok(value)
        }
        "plan-schema" => {
            let request: PlanRequest = stdin_json()?;
            Ok(json!({"ok": true, "schema": plan::json_schema(&request.schema, &request.limits)}))
        }
        "solve" => {
            let request: solve::Request = stdin_json()?;
            let mut value = serde_json::to_value(solve::solve(&request)?).map_err(|e| e.to_string())?;
            value["ok"] = json!(true);
            Ok(value)
        }
        "version" | "--version" => Ok(json!({"ok": true, "version": env!("CARGO_PKG_VERSION")})),
        _ => Err("usage: vera-core layout FILE [--sheet NAME] [--table N] [--out DATA.csv] | sheets FILE | check | compile | plan-schema | solve | version".into()),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(value) => {
            println!("{value}");
            // A refusal that lists the tables to choose from is still a refusal.
            if value["ok"] == json!(false) && value.get("tables").is_some() {
                return ExitCode::from(2);
            }
            ExitCode::SUCCESS
        }
        Err(error) => {
            println!("{}", json!({"ok": false, "error": error}));
            ExitCode::from(2)
        }
    }
}
