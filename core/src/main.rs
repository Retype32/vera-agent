//! `vera-core`: the command-line face of the core. JSON in, JSON out.
//!
//!   vera-core layout FILE [--sheet NAME] [--out DATA.csv]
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

fn run(args: &[String]) -> Result<Value, String> {
    let command = args.first().map(String::as_str).unwrap_or("");
    match command {
        "layout" => {
            let mut file: Option<PathBuf> = None;
            let mut sheet: Option<String> = None;
            let mut out: Option<PathBuf> = None;
            let mut rest = args[1..].iter();
            while let Some(arg) = rest.next() {
                match arg.as_str() {
                    "--sheet" => sheet = Some(rest.next().ok_or("--sheet needs a name")?.clone()),
                    "--out" => out = Some(PathBuf::from(rest.next().ok_or("--out needs a path")?)),
                    other if file.is_none() => file = Some(PathBuf::from(other)),
                    other => return Err(format!("unexpected argument '{other}'")),
                }
            }
            let file = file.ok_or("layout needs a file")?;
            let table = layout::analyse_file(&file, sheet.as_deref())?;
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
        _ => Err("usage: vera-core layout FILE [--sheet NAME] [--out DATA.csv] | sheets FILE | check | compile | plan-schema | solve | version".into()),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(value) => {
            println!("{value}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            println!("{}", json!({"ok": false, "error": error}));
            ExitCode::from(2)
        }
    }
}
