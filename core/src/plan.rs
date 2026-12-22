//! Query plans: what the language model is allowed to ask of a report.
//!
//! A plan is a short list of steps. Each step filters rows, groups and measures them
//! or picks columns, may compute a column from two others, sorts and limits. A step
//! reads the report table or the result of an earlier step. That is the whole language:
//! there is no way to write SQL, name a table, call a function or change anything.
//!
//! `check` proves a plan against the report's columns before anything runs: every
//! column exists, every comparison fits the column's type, every named value is one the
//! column holds, every result is bounded. Its messages are written to be handed back to
//! the model that wrote the plan. It also refuses plans that would run but cannot mean what
//! was asked: a share of a thing in itself, conditions no row can meet. `compile` turns a checked plan into one SELECT with
//! all values passed as parameters.

use std::collections::{BTreeMap, HashSet};

use chrono::{NaiveDate, NaiveDateTime};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::values::{format_number, parse_number};

// ---------------------------------------------------------------- schema --

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Ty {
    Int,
    Decimal,
    Date,
    Datetime,
    Bool,
    Text,
}

impl Ty {
    fn numeric(self) -> bool {
        matches!(self, Ty::Int | Ty::Decimal)
    }
    fn name(self) -> &'static str {
        match self {
            Ty::Int => "int",
            Ty::Decimal => "decimal",
            Ty::Date => "date",
            Ty::Datetime => "datetime",
            Ty::Bool => "bool",
            Ty::Text => "text",
        }
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct SchemaColumn {
    pub name: String,
    #[serde(rename = "type")]
    pub ty: Ty,
    /// Every value the column holds, when there are few enough to list.
    #[serde(default)]
    pub values: Option<Vec<String>>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Schema {
    pub table: String,
    pub columns: Vec<SchemaColumn>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Limits {
    #[serde(default = "default_max_rows")]
    pub max_rows: u64,
    #[serde(default = "default_max_steps")]
    pub max_steps: usize,
}

fn default_max_rows() -> u64 {
    500
}
fn default_max_steps() -> usize {
    6
}

impl Default for Limits {
    fn default() -> Self {
        Limits { max_rows: default_max_rows(), max_steps: default_max_steps() }
    }
}

// ------------------------------------------------------------------ plan --

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    pub steps: Vec<Step>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub answer: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct Step {
    pub id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub from: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub filter: Vec<Pred>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub group_by: Vec<GroupKey>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub measures: Vec<Measure>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub select: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub compute: Vec<Compute>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub order_by: Vec<Order>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<u64>,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Op {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    In,
    Between,
    Contains,
    StartsWith,
    IsNull,
    NotNull,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Pred {
    pub col: String,
    pub op: Op,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub value: Option<Value>,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum DatePart {
    Day,
    Week,
    Month,
    Year,
    Weekday,
}

impl DatePart {
    fn name(self) -> &'static str {
        match self {
            DatePart::Day => "day",
            DatePart::Week => "week",
            DatePart::Month => "month",
            DatePart::Year => "year",
            DatePart::Weekday => "weekday",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct DateKey {
    pub col: String,
    pub part: DatePart,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(untagged)]
pub enum GroupKey {
    Column(String),
    Part(DateKey),
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Func {
    Sum,
    Avg,
    Min,
    Max,
    Count,
    CountDistinct,
    Median,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Measure {
    #[serde(rename = "fn")]
    pub func: Func,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub col: Option<String>,
    /// Measure the size of each value, ignoring its sign.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub abs: bool,
    /// Count or add up only the rows that also meet these conditions.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub filter: Vec<Pred>,
    #[serde(rename = "as")]
    pub name: String,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Arith {
    Add,
    Sub,
    Mul,
    Div,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(untagged)]
pub enum Operand {
    Column(String),
    Number(f64),
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Compute {
    #[serde(rename = "as")]
    pub name: String,
    pub op: Arith,
    pub left: Operand,
    pub right: Operand,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "snake_case")]
pub enum Dir {
    #[default]
    Asc,
    Desc,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Order {
    pub by: String,
    #[serde(default)]
    pub dir: Dir,
}

// ----------------------------------------------------------------- check --

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Issue {
    pub code: String,
    /// Where in the plan, e.g. "steps[0].filter[1]".
    pub at: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct OutColumn {
    pub name: String,
    #[serde(rename = "type")]
    pub ty: Ty,
}

#[derive(Debug, Clone, Serialize)]
pub struct StepInfo {
    pub id: String,
    /// "rows" when the step lists rows of the report, "summary" when it groups or measures.
    pub shape: String,
    pub columns: Vec<OutColumn>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Checked {
    pub ok: bool,
    pub errors: Vec<Issue>,
    pub warnings: Vec<Issue>,
    /// The plan as it will run: values in the columns' own spelling, defaults filled in.
    pub plan: Option<Plan>,
    pub steps: Vec<StepInfo>,
}

fn is_ident(s: &str) -> bool {
    let mut chars = s.chars();
    matches!(chars.next(), Some(c) if (c.is_alphabetic() && !c.is_uppercase()) || c == '_')
        && s.chars().count() <= 64
        && chars.all(|c| (c.is_alphanumeric() && !c.is_uppercase()) || c == '_')
}

fn distance(a: &str, b: &str) -> usize {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let mut prev: Vec<usize> = (0..=b.len()).collect();
    for i in 1..=a.len() {
        let mut row = vec![i; b.len() + 1];
        for j in 1..=b.len() {
            let cost = usize::from(a[i - 1] != b[j - 1]);
            row[j] = (prev[j] + 1).min(row[j - 1] + 1).min(prev[j - 1] + cost);
        }
        prev = row;
    }
    prev[b.len()]
}

/// The closest few of `options` to `wanted`, for "did you mean" in messages.
fn closest<'a>(wanted: &str, options: impl Iterator<Item = &'a str>, n: usize) -> Vec<String> {
    let w = wanted.to_lowercase();
    let mut scored: Vec<(usize, &str)> = options
        .map(|o| {
            let l = o.to_lowercase();
            let d = if l.contains(&w) || w.contains(&l) { 0 } else { distance(&w, &l) };
            (d, o)
        })
        .collect();
    scored.sort();
    scored.into_iter().take(n).map(|(_, o)| o.to_string()).collect()
}

type Columns = Vec<(String, Ty)>;

/// What each column of a step's result is made of. Two columns with the same origin hold
/// the same figure whatever they are called.
type Origins = BTreeMap<String, String>;

struct Checker<'a> {
    schema: &'a Schema,
    limits: &'a Limits,
    errors: Vec<Issue>,
    warnings: Vec<Issue>,
}

impl Checker<'_> {
    fn error(&mut self, code: &str, at: &str, message: String) {
        self.errors.push(Issue { code: code.into(), at: at.into(), message });
    }

    fn warn(&mut self, code: &str, at: &str, message: String) {
        self.warnings.push(Issue { code: code.into(), at: at.into(), message });
    }

    fn column(&mut self, cols: &Columns, name: &str, at: &str) -> Option<Ty> {
        if let Some((_, ty)) = cols.iter().find(|(n, _)| n == name) {
            return Some(*ty);
        }
        let near = closest(name, cols.iter().map(|(n, _)| n.as_str()).filter(|n| *n != "_row"), 3);
        self.error(
            "unknown_column",
            at,
            format!("There is no column '{name}' here. Columns: {}. Closest: {}.",
                cols.iter().map(|(n, _)| n.as_str()).filter(|n| *n != "_row").collect::<Vec<_>>().join(", "),
                near.join(", ")),
        );
        None
    }

    /// One literal, made to fit the column's type. `None` after reporting an error.
    fn literal(&mut self, col: &str, ty: Ty, value: &Value, at: &str, known: Option<&Vec<String>>) -> Option<Value> {
        match ty {
            Ty::Int | Ty::Decimal => match value {
                Value::Number(_) => Some(value.clone()),
                Value::String(s) => match parse_number(s) {
                    Some((v, _)) => Some(number(v)),
                    None => {
                        self.error("bad_value", at, format!("'{col}' holds numbers; '{s}' is not a number."));
                        None
                    }
                },
                other => {
                    self.error("bad_value", at, format!("'{col}' holds numbers; {other} is not a number."));
                    None
                }
            },
            Ty::Date | Ty::Datetime => {
                let Some(s) = value.as_str() else {
                    self.error("bad_value", at, format!("'{col}' holds dates; write a date as \"YYYY-MM-DD\"."));
                    return None;
                };
                let s = s.trim().replace('T', " ");
                if NaiveDate::parse_from_str(&s, "%Y-%m-%d").is_ok() {
                    return Some(Value::String(s));
                }
                if ty == Ty::Datetime && NaiveDateTime::parse_from_str(&s, "%Y-%m-%d %H:%M:%S").is_ok() {
                    return Some(Value::String(s));
                }
                self.error("bad_value", at, format!("'{s}' is not a date; write a date as \"YYYY-MM-DD\"."));
                None
            }
            Ty::Bool => match value {
                Value::Bool(_) => Some(value.clone()),
                Value::String(s) if s.eq_ignore_ascii_case("true") => Some(Value::Bool(true)),
                Value::String(s) if s.eq_ignore_ascii_case("false") => Some(Value::Bool(false)),
                other => {
                    self.error("bad_value", at, format!("'{col}' holds true/false; {other} is neither."));
                    None
                }
            },
            Ty::Text => {
                let text = match value {
                    Value::String(s) => s.clone(),
                    Value::Number(n) => n.as_f64().map(format_number).unwrap_or_else(|| n.to_string()),
                    other => {
                        self.error("bad_value", at, format!("'{col}' holds text; {other} is not text."));
                        return None;
                    }
                };
                let Some(known) = known else { return Some(Value::String(text)) };
                // The column's values are all known: the value must be one of them.
                if let Some(exact) = known.iter().find(|k| k.eq_ignore_ascii_case(text.trim())) {
                    return Some(Value::String(exact.clone()));
                }
                let near = closest(&text, known.iter().map(String::as_str), 5);
                self.error(
                    "unknown_value",
                    at,
                    format!("'{text}' is not a value of '{col}'. Closest: {}.", near.join(", ")),
                );
                None
            }
        }
    }

    fn pred(&mut self, cols: &Columns, pred: &Pred, at: &str, base: bool) -> Option<Pred> {
        let ty = self.column(cols, &pred.col, at)?;
        let known = if base {
            self.schema.columns.iter().find(|c| c.name == pred.col).and_then(|c| c.values.clone())
        } else {
            None
        };
        let mut out = pred.clone();
        match pred.op {
            Op::IsNull | Op::NotNull => {
                out.value = None;
            }
            Op::Contains | Op::StartsWith => {
                if ty != Ty::Text {
                    self.error("bad_op", at, format!("'{}' is a {} column; 'contains' and 'starts_with' need text.", pred.col, ty.name()));
                    return None;
                }
                match &pred.value {
                    Some(Value::String(s)) if !s.is_empty() => {}
                    _ => {
                        self.error("bad_value", at, "'contains' and 'starts_with' need a piece of text.".into());
                        return None;
                    }
                }
            }
            Op::In | Op::Between => {
                let Some(Value::Array(items)) = &pred.value else {
                    self.error("bad_value", at, format!("'{}' needs a list of values.", op_name(pred.op)));
                    return None;
                };
                if pred.op == Op::Between && items.len() != 2 {
                    self.error("bad_value", at, "'between' needs exactly two values: [low, high].".into());
                    return None;
                }
                if items.is_empty() || items.len() > 200 {
                    self.error("bad_value", at, "'in' needs between 1 and 200 values.".into());
                    return None;
                }
                if pred.op == Op::Between && ty == Ty::Bool {
                    self.error("bad_op", at, "'between' does not apply to true/false.".into());
                    return None;
                }
                let known = if pred.op == Op::In { known.as_ref() } else { None };
                let mut fitted = Vec::new();
                for item in items {
                    fitted.push(self.literal(&pred.col, ty, item, at, known)?);
                }
                out.value = Some(Value::Array(fitted));
            }
            Op::Eq | Op::Ne | Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                let Some(value) = &pred.value else {
                    self.error("bad_value", at, format!("'{}' needs a value.", op_name(pred.op)));
                    return None;
                };
                if value.is_array() || value.is_object() || value.is_null() {
                    self.error("bad_value", at, format!("'{}' needs a single value; use 'in' for a list, 'is_null' for empty.", op_name(pred.op)));
                    return None;
                }
                let ordering = !matches!(pred.op, Op::Eq | Op::Ne);
                if ordering && ty == Ty::Bool {
                    self.error("bad_op", at, "true/false can only be compared with 'eq' or 'ne'.".into());
                    return None;
                }
                let known = if ordering { None } else { known.as_ref() };
                out.value = Some(self.literal(&pred.col, ty, value, at, known)?);
            }
        }
        Some(out)
    }

    fn name(&mut self, name: &str, taken: &mut HashSet<String>, at: &str) -> bool {
        if !is_ident(name) || name == "_row" {
            self.error("bad_name", at, format!("'{name}' is not a usable name: use lower-case letters, digits and '_', starting with a letter."));
            return false;
        }
        if !taken.insert(name.to_string()) {
            self.error("duplicate_name", at, format!("The name '{name}' is used twice in this step."));
            return false;
        }
        true
    }

    /// Conditions that all have to hold, but ask one column to equal two different values.
    fn contradiction(&mut self, preds: &[&Pred], at: &str) {
        for (i, a) in preds.iter().enumerate() {
            if let Some(b) = preds[i + 1..].iter().find(|b| {
                a.op == Op::Eq && b.op == Op::Eq && a.col == b.col && a.value != b.value
            }) {
                let show = |p: &Pred| p.value.as_ref().map_or(String::new(), |v| v.as_str().map_or(v.to_string(), str::to_string));
                self.error("impossible_filter", at, format!(
                    "No row can have '{}' equal to both '{}' and '{}': conditions in a filter must all hold. \
                     Use op 'in' with a list to accept either value; to compare the two, give each its own measure with its own 'filter'.",
                    a.col, show(a), show(b)));
                return;
            }
        }
    }

    fn step(&mut self, index: usize, step: &Step, source: &Columns, origins: &Origins, base: bool)
        -> Option<(Step, StepInfo, Origins)> {
        let at = format!("steps[{index}]");
        let before = self.errors.len();
        let mut out = step.clone();

        out.filter = step
            .filter
            .iter()
            .enumerate()
            .filter_map(|(i, p)| self.pred(source, p, &format!("{at}.filter[{i}]"), base))
            .collect();
        self.contradiction(&out.filter.iter().collect::<Vec<_>>(), &format!("{at}.filter"));

        let mut made_of: Origins = Origins::new();
        let summary = !step.measures.is_empty() || !step.group_by.is_empty();
        let mut columns: Columns = Vec::new();
        let mut taken: HashSet<String> = HashSet::new();
        if summary {
            if !step.select.is_empty() {
                self.error("select_with_measures", &format!("{at}.select"),
                    "A step either lists rows ('select') or summarises them ('group_by'/'measures'), not both. Remove 'select'.".into());
            }
            for (i, key) in step.group_by.iter().enumerate() {
                let here = format!("{at}.group_by[{i}]");
                match key {
                    GroupKey::Column(name) => {
                        if let Some(ty) = self.column(source, name, &here) {
                            if self.name(name, &mut taken, &here) {
                                columns.push((name.clone(), ty));
                            }
                        }
                    }
                    GroupKey::Part(DateKey { col, part }) => {
                        if let Some(ty) = self.column(source, col, &here) {
                            if !matches!(ty, Ty::Date | Ty::Datetime) {
                                self.error("bad_op", &here, format!("'{col}' is a {} column; only dates can be grouped by {}.", ty.name(), part.name()));
                                continue;
                            }
                            let name = format!("{col}_{}", part.name());
                            let ty = match part {
                                DatePart::Day => Ty::Date,
                                DatePart::Year => Ty::Int,
                                _ => Ty::Text,
                            };
                            if self.name(&name, &mut taken, &here) {
                                columns.push((name, ty));
                            }
                        }
                    }
                }
            }
            for (i, m) in step.measures.iter().enumerate() {
                let here = format!("{at}.measures[{i}]");
                let col_ty = match &m.col {
                    Some(col) => match self.column(source, col, &here) {
                        Some(ty) => Some(ty),
                        None => continue,
                    },
                    None => None,
                };
                let ty = match (m.func, col_ty) {
                    (Func::Count, _) => Ty::Int,
                    (_, None) => {
                        self.error("missing_column", &here, format!("'{}' needs a column ('col').", func_name(m.func)));
                        continue;
                    }
                    (Func::CountDistinct, Some(_)) => Ty::Int,
                    (Func::Sum, Some(t)) if t.numeric() => t,
                    (Func::Avg | Func::Median, Some(t)) if t.numeric() => Ty::Decimal,
                    (Func::Min | Func::Max, Some(t)) if t != Ty::Bool && t != Ty::Text => t,
                    (f, Some(t)) => {
                        self.error("bad_op", &here, format!("'{}' cannot be applied to '{}', a {} column.",
                            func_name(f), m.col.as_deref().unwrap_or(""), t.name()));
                        continue;
                    }
                };
                if m.abs && !col_ty.is_some_and(Ty::numeric) {
                    self.error("bad_op", &here, "'abs' needs a column of numbers.".into());
                    continue;
                }
                let fitted: Vec<Pred> = m
                    .filter
                    .iter()
                    .enumerate()
                    .filter_map(|(j, p)| self.pred(source, p, &format!("{here}.filter[{j}]"), base))
                    .collect();
                if !fitted.is_empty() && self.errors.len() == before {
                    self.contradiction(&out.filter.iter().chain(&fitted).collect::<Vec<_>>(), &format!("{here}.filter"));
                }
                // A condition the step already sets adds nothing to the measure.
                let mut own: Vec<String> =
                    fitted.iter().filter(|p| !out.filter.contains(p)).map(|p| json!(p).to_string()).collect();
                own.sort();
                made_of.insert(m.name.clone(), json!([index, m.func, m.col, m.abs, own]).to_string());
                out.measures[i].filter = fitted;
                if self.name(&m.name, &mut taken, &here) {
                    columns.push((m.name.clone(), ty));
                }
            }
        } else if step.select.is_empty() {
            columns = source.clone();
            taken = columns.iter().map(|(n, _)| n.clone()).collect();
        } else {
            if base && source.iter().any(|(n, _)| n == "_row") && !step.select.iter().any(|n| n == "_row") {
                columns.push(("_row".into(), Ty::Int));
                taken.insert("_row".into());
            }
            for (i, name) in step.select.iter().enumerate() {
                let here = format!("{at}.select[{i}]");
                if let Some(ty) = self.column(source, name, &here) {
                    if taken.insert(name.clone()) {
                        columns.push((name.clone(), ty));
                    }
                }
            }
        }

        if !summary {
            // Listing rows leaves each column as it was.
            made_of = columns.iter().map(|(n, _)| (n.clone(), origins.get(n).unwrap_or(n).clone())).collect();
        }

        for (i, c) in step.compute.iter().enumerate() {
            let here = format!("{at}.compute[{i}]");
            let mut all_int = c.op != Arith::Div;
            let mut fine = true;
            for operand in [&c.left, &c.right] {
                match operand {
                    Operand::Number(n) => all_int &= n.fract() == 0.0,
                    Operand::Column(name) => match self.column(&columns, name, &here) {
                        Some(ty) if ty.numeric() => all_int &= ty == Ty::Int,
                        Some(ty) => {
                            self.error("bad_op", &here, format!("'{name}' is a {} column; arithmetic needs numbers.", ty.name()));
                            fine = false;
                        }
                        None => fine = false,
                    },
                }
            }
            if let (Operand::Column(l), Operand::Column(r), Arith::Div | Arith::Sub) = (&c.left, &c.right, c.op) {
                let same = l == r || made_of.get(l).is_some_and(|o| made_of.get(r) == Some(o));
                if fine && same {
                    self.error("same_operands", &here, format!(
                        "'{l}' and '{r}' are the same figure, so the result is always {}. The step's 'filter' applies to \
                         every measure in it. For a share, leave the condition out of the step's 'filter' and put it in \
                         the measure's own 'filter', on the part only, not on the whole.",
                        if c.op == Arith::Div { "1" } else { "0" }));
                    continue;
                }
            }
            if fine && self.name(&c.name, &mut taken, &here) {
                columns.push((c.name.clone(), if all_int { Ty::Int } else { Ty::Decimal }));
            }
        }

        for (i, order) in step.order_by.iter().enumerate() {
            self.column(&columns, &order.by, &format!("{at}.order_by[{i}]"));
        }
        if let Some(limit) = step.limit {
            if limit == 0 || limit > self.limits.max_rows {
                self.error("bad_limit", &format!("{at}.limit"),
                    format!("'limit' must be between 1 and {}.", self.limits.max_rows));
            }
        }
        if self.errors.len() > before {
            return None;
        }
        let info = StepInfo {
            id: step.id.clone(),
            shape: if summary { "summary" } else { "rows" }.to_string(),
            columns: columns.iter().map(|(n, t)| OutColumn { name: n.clone(), ty: *t }).collect(),
        };
        Some((out, info, made_of))
    }
}

fn op_name(op: Op) -> &'static str {
    match op {
        Op::Eq => "eq",
        Op::Ne => "ne",
        Op::Lt => "lt",
        Op::Le => "le",
        Op::Gt => "gt",
        Op::Ge => "ge",
        Op::In => "in",
        Op::Between => "between",
        Op::Contains => "contains",
        Op::StartsWith => "starts_with",
        Op::IsNull => "is_null",
        Op::NotNull => "not_null",
    }
}

fn func_name(f: Func) -> &'static str {
    match f {
        Func::Sum => "sum",
        Func::Avg => "avg",
        Func::Min => "min",
        Func::Max => "max",
        Func::Count => "count",
        Func::CountDistinct => "count_distinct",
        Func::Median => "median",
    }
}

fn number(v: f64) -> Value {
    if v.fract() == 0.0 && v.abs() < 9e15 {
        json!(v as i64)
    } else {
        json!(v)
    }
}

/// Parse a plan from JSON, reporting an unknown field or a wrong shape as an issue.
pub fn parse(value: &Value) -> Result<Plan, Issue> {
    serde_json::from_value(value.clone()).map_err(|e| Issue {
        code: "bad_shape".into(),
        at: "plan".into(),
        message: format!("The plan is not in the expected form: {e}."),
    })
}

pub fn check(schema: &Schema, limits: &Limits, plan: &Plan) -> Checked {
    let mut checker = Checker { schema, limits, errors: Vec::new(), warnings: Vec::new() };
    let fail = |checker: Checker| Checked {
        ok: false,
        errors: checker.errors,
        warnings: checker.warnings,
        plan: None,
        steps: Vec::new(),
    };

    if !is_ident(&schema.table) {
        checker.error("bad_schema", "schema.table", format!("'{}' is not a usable table name.", schema.table));
    }
    for column in &schema.columns {
        if !is_ident(&column.name) {
            checker.error("bad_schema", "schema.columns", format!("'{}' is not a usable column name.", column.name));
        }
    }
    if plan.steps.is_empty() {
        checker.error("no_steps", "steps", "A plan needs at least one step.".into());
    }
    if plan.steps.len() > limits.max_steps {
        checker.error("too_many_steps", "steps", format!("A plan may have at most {} steps.", limits.max_steps));
    }
    if !checker.errors.is_empty() {
        return fail(checker);
    }

    let base: Columns = schema.columns.iter().map(|c| (c.name.clone(), c.ty)).collect();
    let mut outputs: BTreeMap<String, Columns> = BTreeMap::new();
    let mut origins: BTreeMap<String, Origins> = BTreeMap::new();
    let mut order: Vec<String> = Vec::new();
    let mut used: HashSet<String> = HashSet::new();
    let mut steps = Vec::new();
    let mut infos = Vec::new();
    for (i, step) in plan.steps.iter().enumerate() {
        let at = format!("steps[{i}]");
        if !is_ident(&step.id) {
            checker.error("bad_name", &format!("{at}.id"), format!("'{}' is not a usable step id: use lower-case letters, digits and '_'.", step.id));
            continue;
        }
        if order.contains(&step.id) {
            checker.error("duplicate_name", &format!("{at}.id"), format!("Two steps are called '{}'.", step.id));
            continue;
        }
        order.push(step.id.clone());
        let (source, is_base) = match &step.from {
            None => (base.clone(), true),
            Some(from) if *from == schema.table || from == "report" => (base.clone(), true),
            Some(from) => match outputs.get(from) {
                Some(columns) => {
                    used.insert(from.clone());
                    (columns.clone(), false)
                }
                None => {
                    checker.error("unknown_step", &format!("{at}.from"),
                        format!("'from' names '{from}', which is not an earlier step. Leave 'from' out to read the report."));
                    continue;
                }
            },
        };
        let known = step.from.as_ref().and_then(|from| origins.get(from)).cloned().unwrap_or_default();
        if let Some((mut fitted, info, made_of)) = checker.step(i, step, &source, &known, is_base) {
            origins.insert(step.id.clone(), made_of);
            if is_base {
                fitted.from = None;
            }
            outputs.insert(step.id.clone(), info.columns.iter().map(|c| (c.name.clone(), c.ty)).collect());
            steps.push(fitted);
            infos.push(info);
        }
    }
    let answer = plan.answer.clone().or_else(|| plan.steps.last().map(|s| s.id.clone())).unwrap_or_default();
    if checker.errors.is_empty() && !outputs.contains_key(&answer) {
        checker.error("unknown_step", "answer", format!("'answer' names '{answer}', which is not a step."));
    }
    if !checker.errors.is_empty() {
        return fail(checker);
    }
    for id in &order {
        if *id != answer && !used.contains(id) {
            checker.warn("unused_step", "steps", format!("Step '{id}' is not used by the answer."));
        }
    }
    Checked {
        ok: true,
        errors: Vec::new(),
        warnings: checker.warnings,
        plan: Some(Plan { steps, answer: Some(answer) }),
        steps: infos,
    }
}

// --------------------------------------------------------------- compile --

#[derive(Debug, Clone, Serialize)]
pub struct StepSql {
    pub id: String,
    pub shape: String,
    pub columns: Vec<OutColumn>,
    /// A complete SELECT giving this step's result.
    pub sql: String,
    pub params: Vec<Value>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Compiled {
    pub answer: String,
    /// The most rows a result may have; each query asks for one more so that a cut is seen.
    pub max_rows: u64,
    pub steps: Vec<StepSql>,
}

fn quote(name: &str) -> String {
    format!("\"{}\"", name.replace('"', "\"\""))
}

fn cte(id: &str) -> String {
    quote(&format!("step_{id}"))
}

struct Emitter<'a> {
    types: &'a Columns,
    params: Vec<Value>,
}

impl Emitter<'_> {
    fn ty(&self, col: &str) -> Ty {
        self.types.iter().find(|(n, _)| n == col).map_or(Ty::Text, |(_, t)| *t)
    }

    fn bind(&mut self, ty: Ty, value: &Value, date_only: bool) -> String {
        self.params.push(value.clone());
        match ty {
            Ty::Date => "CAST(? AS DATE)".into(),
            Ty::Datetime if date_only => "CAST(? AS DATE)".into(),
            Ty::Datetime => "CAST(? AS TIMESTAMP)".into(),
            Ty::Text => "lower(?)".into(),
            _ => "?".into(),
        }
    }

    fn pred(&mut self, pred: &Pred) -> String {
        let ty = self.ty(&pred.col);
        let col = quote(&pred.col);
        let dateish = |v: &Value| v.as_str().is_some_and(|s| s.len() == 10);
        // A datetime compared with a plain date is compared by its day.
        let date_only = ty == Ty::Datetime
            && match &pred.value {
                Some(Value::Array(items)) => items.iter().all(dateish),
                Some(v) => dateish(v),
                None => false,
            };
        let left = match ty {
            Ty::Text => format!("lower({col})"),
            Ty::Datetime if date_only => format!("CAST({col} AS DATE)"),
            _ => col.clone(),
        };
        let value = pred.value.clone().unwrap_or(Value::Null);
        match pred.op {
            Op::IsNull => format!("{col} IS NULL"),
            Op::NotNull => format!("{col} IS NOT NULL"),
            Op::Contains => {
                self.params.push(value);
                format!("contains(lower({col}), lower(?))")
            }
            Op::StartsWith => {
                self.params.push(value);
                format!("starts_with(lower({col}), lower(?))")
            }
            Op::In => {
                let items: Vec<String> = value
                    .as_array()
                    .map(|a| a.iter().map(|v| self.bind(ty, v, date_only)).collect())
                    .unwrap_or_default();
                format!("{left} IN ({})", items.join(", "))
            }
            Op::Between => {
                let items = value.as_array().cloned().unwrap_or_default();
                let low = self.bind(ty, &items[0], date_only);
                let high = self.bind(ty, &items[1], date_only);
                format!("{left} BETWEEN {low} AND {high}")
            }
            op => {
                let symbol = match op {
                    Op::Eq => "=",
                    Op::Ne => "<>",
                    Op::Lt => "<",
                    Op::Le => "<=",
                    Op::Gt => ">",
                    _ => ">=",
                };
                let right = self.bind(ty, &value, date_only);
                format!("{left} {symbol} {right}")
            }
        }
    }

    fn conjunction(&mut self, preds: &[Pred]) -> String {
        preds.iter().map(|p| self.pred(p)).collect::<Vec<_>>().join(" AND ")
    }
}

fn group_expr(key: &GroupKey) -> (String, String) {
    match key {
        GroupKey::Column(name) => (quote(name), name.clone()),
        GroupKey::Part(DateKey { col, part }) => {
            let c = quote(col);
            let expr = match part {
                DatePart::Day => format!("CAST({c} AS DATE)"),
                DatePart::Week => format!("strftime({c}, '%G-W%V')"),
                DatePart::Month => format!("strftime({c}, '%Y-%m')"),
                DatePart::Year => format!("CAST(year({c}) AS BIGINT)"),
                DatePart::Weekday => format!("dayname({c})"),
            };
            (expr, format!("{col}_{}", part.name()))
        }
    }
}

fn operand(o: &Operand) -> String {
    match o {
        Operand::Column(name) => quote(name),
        Operand::Number(n) => format_number(*n),
    }
}

/// Compile a plan that `check` has accepted. Call `check` first and pass its `plan`.
pub fn compile(schema: &Schema, limits: &Limits, checked: &Checked) -> Option<Compiled> {
    let plan = checked.plan.as_ref()?;
    let base: Columns = schema.columns.iter().map(|c| (c.name.clone(), c.ty)).collect();
    let mut outputs: BTreeMap<String, Columns> = BTreeMap::new();
    let mut ctes: Vec<String> = Vec::new();
    let mut params: Vec<Value> = Vec::new();
    let mut steps = Vec::new();

    for (step, info) in plan.steps.iter().zip(&checked.steps) {
        let (source_sql, types) = match &step.from {
            None => (quote(&schema.table), base.clone()),
            Some(from) => (cte(from), outputs.get(from)?.clone()),
        };
        let mut emit = Emitter { types: &types, params: Vec::new() };
        let summary = info.shape == "summary";
        let computed: HashSet<&str> = step.compute.iter().map(|c| c.name.as_str()).collect();

        let mut select: Vec<String> = Vec::new();
        let mut group: Vec<String> = Vec::new();
        if summary {
            for key in &step.group_by {
                let (expr, name) = group_expr(key);
                select.push(format!("{expr} AS {}", quote(&name)));
                group.push(expr);
            }
            for m in &step.measures {
                let arg = match &m.col {
                    Some(col) if m.abs => format!("abs({})", quote(col)),
                    Some(col) => quote(col),
                    None => "*".to_string(),
                };
                let call = match m.func {
                    Func::Sum => format!("sum({arg})"),
                    Func::Avg => format!("avg({arg})"),
                    Func::Min => format!("min({arg})"),
                    Func::Max => format!("max({arg})"),
                    Func::Median => format!("median({arg})"),
                    Func::Count => format!("count({arg})"),
                    Func::CountDistinct => format!("count(DISTINCT {arg})"),
                };
                let filtered = if m.filter.is_empty() {
                    call
                } else {
                    format!("{call} FILTER (WHERE {})", emit.conjunction(&m.filter))
                };
                let expr = match m.func {
                    Func::Sum => format!("coalesce({filtered}, 0)"),
                    Func::Avg | Func::Median => format!("round({filtered}, 4)"),
                    _ => filtered,
                };
                select.push(format!("{expr} AS {}", quote(&m.name)));
            }
        } else {
            for column in &info.columns {
                if !computed.contains(column.name.as_str()) {
                    select.push(quote(&column.name));
                }
            }
        }
        let mut sql = format!("SELECT {} FROM {source_sql}", select.join(", "));
        if !step.filter.is_empty() {
            let conditions = emit.conjunction(&step.filter);
            sql.push_str(&format!(" WHERE {conditions}"));
        }
        // Measure filters are bound before the WHERE clause in the text, so the
        // parameters are already in the order the statement reads them.
        if !group.is_empty() {
            sql.push_str(&format!(" GROUP BY {}", group.join(", ")));
        }
        for c in &step.compute {
            let (l, r) = (operand(&c.left), operand(&c.right));
            let expr = match c.op {
                Arith::Add => format!("{l} + {r}"),
                Arith::Sub => format!("{l} - {r}"),
                Arith::Mul => format!("{l} * {r}"),
                Arith::Div => format!("CASE WHEN {r} = 0 THEN NULL ELSE round(CAST({l} AS DOUBLE) / {r}, 6) END"),
            };
            sql = format!("SELECT *, {expr} AS {} FROM ({sql})", quote(&c.name));
        }
        // Sort order, with the remaining columns as tie-breakers so that results repeat.
        let mut order: Vec<String> = step
            .order_by
            .iter()
            .map(|o| format!("{} {}", quote(&o.by), if o.dir == Dir::Desc { "DESC NULLS LAST" } else { "ASC NULLS LAST" }))
            .collect();
        let ordered: HashSet<&str> = step.order_by.iter().map(|o| o.by.as_str()).collect();
        if summary {
            for key in &step.group_by {
                let (_, name) = group_expr(key);
                if !ordered.contains(name.as_str()) {
                    order.push(quote(&name));
                }
            }
        } else if info.columns.iter().any(|c| c.name == "_row") && !ordered.contains("_row") {
            order.push(quote("_row"));
        }
        let order_sql = if order.is_empty() { String::new() } else { format!(" ORDER BY {}", order.join(", ")) };
        let inner = match step.limit {
            Some(limit) => format!("SELECT * FROM ({sql}){order_sql} LIMIT {limit}"),
            None => sql,
        };
        ctes.push(format!("{} AS ({inner})", cte(&step.id)));
        params.extend(emit.params);
        outputs.insert(step.id.clone(), info.columns.iter().map(|c| (c.name.clone(), c.ty)).collect());
        steps.push(StepSql {
            id: step.id.clone(),
            shape: info.shape.clone(),
            columns: info.columns.clone(),
            sql: format!(
                "WITH {} SELECT * FROM {}{order_sql} LIMIT {}",
                ctes.join(", "),
                cte(&step.id),
                limits.max_rows + 1
            ),
            params: params.clone(),
        });
    }
    Some(Compiled { answer: plan.answer.clone()?, max_rows: limits.max_rows, steps })
}

// ---------------------------------------------------------- JSON schema --

/// A JSON Schema for plans over this report, with the report's own column names as
/// the only names allowed. Given to the language model's decoder, it makes a plan that
/// names a missing column impossible to write.
pub fn json_schema(schema: &Schema, limits: &Limits) -> Value {
    let all: Vec<&str> = schema.columns.iter().map(|c| c.name.as_str()).filter(|n| *n != "_row").collect();
    let dates: Vec<&str> = schema
        .columns
        .iter()
        .filter(|c| matches!(c.ty, Ty::Date | Ty::Datetime))
        .map(|c| c.name.as_str())
        .collect();
    let name = json!({"type": "string", "pattern": "^[a-z][a-z0-9_]{0,31}$"});
    // A column of the report, or a name a step made. Those are short, so a long column name that
    // is off by a letter cannot be written.
    let col = json!({"anyOf": [{"enum": all}, name]});
    // A small model wrote "ne" without a value where it meant "not empty", so the decoder asks
    // for the value of every operator that needs one.
    let single = json!({"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}]});
    let condition = |ops: &[&str], value: Option<Value>| {
        let mut properties = json!({"col": col, "op": {"enum": ops}});
        let mut required = vec!["col", "op"];
        if let Some(value) = value {
            properties["value"] = value;
            required.push("value");
        }
        json!({"type": "object", "properties": properties, "required": required, "additionalProperties": false})
    };
    let pred = json!({"anyOf": [
        condition(&["eq", "ne", "lt", "le", "gt", "ge", "contains", "starts_with"], Some(single.clone())),
        condition(&["in", "between"], Some(json!({"type": "array", "items": single, "minItems": 1}))),
        condition(&["is_null", "not_null"], None),
    ]});
    let mut group_options = vec![col.clone()];
    if !dates.is_empty() {
        group_options.push(json!({
            "type": "object",
            "properties": {"col": {"enum": dates}, "part": {"enum": ["day", "week", "month", "year", "weekday"]}},
            "required": ["col", "part"],
            "additionalProperties": false
        }));
    }
    // Only a count can do without a column. A small model left the column out of sums when the
    // schema let it, and left it out again when told, so the decoder does not let it.
    let measure = |functions: &[&str], needs_column: bool| {
        json!({
            "type": "object",
            "properties": {
                "fn": {"enum": functions},
                "col": {"enum": all},
                "abs": {"type": "boolean"},
                "filter": {"type": "array", "items": pred},
                "as": name
            },
            "required": if needs_column { vec!["fn", "col", "as"] } else { vec!["fn", "as"] },
            "additionalProperties": false
        })
    };
    let operand = json!({"anyOf": [{"type": "string"}, {"type": "number"}]});
    json!({
        "type": "object",
        "properties": {
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": limits.max_steps,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": name,
                        "from": {"type": "string"},
                        "filter": {"type": "array", "items": pred},
                        "group_by": {"type": "array", "items": {"anyOf": group_options}},
                        "measures": {"type": "array", "items": {"anyOf": [measure(&["sum", "avg", "min", "max", "count_distinct", "median"], true), measure(&["count"], false)]}},
                        "select": {"type": "array", "items": col},
                        "compute": {"type": "array", "items": {
                            "type": "object",
                            "properties": {
                                "as": name,
                                "op": {"enum": ["add", "sub", "mul", "div"]},
                                "left": operand,
                                "right": operand
                            },
                            "required": ["as", "op", "left", "right"],
                            "additionalProperties": false
                        }},
                        "order_by": {"type": "array", "items": {
                            "type": "object",
                            "properties": {"by": col, "dir": {"enum": ["asc", "desc"]}},
                            "required": ["by"],
                            "additionalProperties": false
                        }},
                        "limit": {"type": "integer", "minimum": 1, "maximum": limits.max_rows}
                    },
                    "required": ["id"],
                    "additionalProperties": false
                }
            },
            "answer": {"type": "string"}
        },
        "required": ["steps"],
        "additionalProperties": false
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn schema() -> Schema {
        serde_json::from_value(json!({
            "table": "r_test",
            "columns": [
                {"name": "_row", "type": "int"},
                {"name": "store", "type": "text", "values": ["Store 1", "Store 2", "Store 3"]},
                {"name": "cashier", "type": "text"},
                {"name": "day", "type": "date"},
                {"name": "counted_at", "type": "datetime"},
                {"name": "declared", "type": "decimal"},
                {"name": "counted", "type": "decimal"},
                {"name": "diff", "type": "decimal"},
                {"name": "notes", "type": "int"},
                {"name": "checked", "type": "bool"}
            ]
        }))
        .unwrap()
    }

    fn run(plan: Value) -> Checked {
        check(&schema(), &Limits::default(), &parse(&plan).unwrap())
    }

    fn codes(c: &Checked) -> Vec<&str> {
        c.errors.iter().map(|e| e.code.as_str()).collect()
    }

    #[test]
    fn a_total_by_group() {
        let c = run(json!({"steps": [{
            "id": "by_store",
            "group_by": ["store"],
            "measures": [{"fn": "sum", "col": "counted", "as": "counted_total"}, {"fn": "count", "as": "deposits"}],
            "order_by": [{"by": "counted_total", "dir": "desc"}],
            "limit": 5
        }]}));
        assert!(c.ok, "{:?}", c.errors);
        assert_eq!(c.steps[0].shape, "summary");
        let names: Vec<&str> = c.steps[0].columns.iter().map(|c| c.name.as_str()).collect();
        assert_eq!(names, ["store", "counted_total", "deposits"]);
        let sql = &compile(&schema(), &Limits::default(), &c).unwrap().steps[0];
        assert_eq!(
            sql.sql,
            "WITH \"step_by_store\" AS (SELECT * FROM (SELECT \"store\" AS \"store\", coalesce(sum(\"counted\"), 0) AS \"counted_total\", count(*) AS \"deposits\" FROM \"r_test\" GROUP BY \"store\") ORDER BY \"counted_total\" DESC NULLS LAST, \"store\" LIMIT 5) SELECT * FROM \"step_by_store\" ORDER BY \"counted_total\" DESC NULLS LAST, \"store\" LIMIT 501"
        );
        assert!(sql.params.is_empty());
    }

    #[test]
    fn values_are_parameters_and_take_the_columns_spelling() {
        let c = run(json!({"steps": [{
            "id": "s",
            "filter": [
                {"col": "store", "op": "eq", "value": "store 2"},
                {"col": "day", "op": "between", "value": ["2026-09-01", "2026-09-30"]},
                {"col": "diff", "op": "lt", "value": "-10.00"},
                {"col": "cashier", "op": "contains", "value": "x'; DROP TABLE r_test; --"}
            ],
            "select": ["store", "diff"]
        }]}));
        assert!(c.ok, "{:?}", c.errors);
        let step = &c.plan.as_ref().unwrap().steps[0];
        assert_eq!(step.filter[0].value, Some(json!("Store 2")));
        assert_eq!(step.filter[2].value, Some(json!(-10)));
        let sql = &compile(&schema(), &Limits::default(), &c).unwrap().steps[0];
        assert!(!sql.sql.contains("DROP"), "values never reach the SQL text");
        assert_eq!(sql.params.len(), 5);
        assert_eq!(sql.params[4], json!("x'; DROP TABLE r_test; --"));
        assert!(sql.sql.contains("SELECT \"_row\", \"store\", \"diff\" FROM \"r_test\""), "{}", sql.sql);
        assert!(sql.sql.contains("ORDER BY \"_row\""));
    }

    #[test]
    fn unknown_columns_and_values_are_named_with_the_closest() {
        let c = run(json!({"steps": [{"id": "s", "filter": [{"col": "shop", "op": "eq", "value": "x"}]}]}));
        assert_eq!(codes(&c), ["unknown_column"]);
        let c = run(json!({"steps": [{"id": "s", "filter": [{"col": "store", "op": "eq", "value": "Store 9"}]}]}));
        assert_eq!(codes(&c), ["unknown_value"]);
        assert!(c.errors[0].message.contains("Store 1"), "{}", c.errors[0].message);
        // A column whose values are not all known accepts any text.
        let c = run(json!({"steps": [{"id": "s", "filter": [{"col": "cashier", "op": "eq", "value": "anyone"}]}]}));
        assert!(c.ok);
    }

    #[test]
    fn types_are_enforced() {
        for (plan, code) in [
            (json!({"steps": [{"id": "s", "measures": [{"fn": "sum", "col": "store", "as": "x"}]}]}), "bad_op"),
            (json!({"steps": [{"id": "s", "filter": [{"col": "day", "op": "eq", "value": "16/09/2026"}]}]}), "bad_value"),
            (json!({"steps": [{"id": "s", "filter": [{"col": "diff", "op": "contains", "value": "1"}]}]}), "bad_op"),
            (json!({"steps": [{"id": "s", "filter": [{"col": "diff", "op": "gt", "value": "lots"}]}]}), "bad_value"),
            (json!({"steps": [{"id": "s", "group_by": [{"col": "store", "part": "month"}]}]}), "bad_op"),
            (json!({"steps": [{"id": "s", "select": ["store"], "measures": [{"fn": "count", "as": "n"}]}]}), "select_with_measures"),
            (json!({"steps": [{"id": "s", "limit": 100000}]}), "bad_limit"),
            (json!({"steps": [{"id": "s", "order_by": [{"by": "nothing"}]}]}), "unknown_column"),
            (json!({"steps": [{"id": "s", "from": "earlier"}]}), "unknown_step"),
            (json!({"steps": [{"id": "S 1"}]}), "bad_name"),
            (json!({"steps": [{"id": "s"}, {"id": "s"}]}), "duplicate_name"),
            (json!({"steps": []}), "no_steps"),
            (json!({"steps": [{"id": "s"}], "answer": "t"}), "unknown_step"),
        ] {
            let c = run(plan.clone());
            assert_eq!(codes(&c), [code], "{plan}");
            assert!(c.plan.is_none());
        }
    }

    #[test]
    fn a_share_of_a_thing_in_itself_is_refused() {
        // The step's filter reaches both counts, so the "share" of closed rows is always 1.
        let c = run(json!({"steps": [{
            "id": "s", "filter": [{"col": "store", "op": "eq", "value": "Store 1"}],
            "measures": [{"fn": "count", "as": "mine"}, {"fn": "count", "as": "all_rows"}],
            "compute": [{"as": "share", "op": "div", "left": "mine", "right": "all_rows"}]
        }]}));
        assert_eq!(codes(&c), ["same_operands"]);
        assert!(c.errors[0].message.contains("measure's own 'filter'"), "{}", c.errors[0].message);
        // Repeating the step's filter on one measure changes nothing.
        let c = run(json!({"steps": [{
            "id": "s", "filter": [{"col": "store", "op": "eq", "value": "store 1"}],
            "measures": [{"fn": "count", "filter": [{"col": "store", "op": "eq", "value": "Store 1"}], "as": "mine"},
                         {"fn": "count", "as": "all_rows"}],
            "compute": [{"as": "share", "op": "div", "left": "mine", "right": "all_rows"}]
        }]}));
        assert_eq!(codes(&c), ["same_operands"]);
    }

    #[test]
    fn a_share_is_checked_across_steps_too() {
        let c = run(json!({"steps": [
            {"id": "a", "measures": [{"fn": "count", "as": "x"}, {"fn": "count", "as": "y"}]},
            {"id": "b", "from": "a", "compute": [{"as": "share", "op": "div", "left": "x", "right": "y"}]}
        ]}));
        assert_eq!(codes(&c), ["same_operands"]);
    }

    #[test]
    fn a_share_of_part_in_whole_passes() {
        let c = run(json!({"steps": [{
            "id": "s",
            "measures": [{"fn": "count", "filter": [{"col": "store", "op": "eq", "value": "Store 1"}], "as": "mine"},
                         {"fn": "count", "as": "all_rows"}],
            "compute": [{"as": "share", "op": "div", "left": "mine", "right": "all_rows"},
                        {"as": "pct", "op": "mul", "left": "share", "right": 100}]
        }]}));
        assert!(c.ok, "{:?}", c.errors);
    }

    #[test]
    fn conditions_that_no_row_can_meet_are_refused() {
        let c = run(json!({"steps": [{"id": "s", "filter": [
            {"col": "store", "op": "eq", "value": "Store 1"}, {"col": "store", "op": "eq", "value": "Store 2"}],
            "measures": [{"fn": "count", "as": "n"}]}]}));
        assert_eq!(codes(&c), ["impossible_filter"]);
        assert!(c.errors[0].message.contains("'in'"), "{}", c.errors[0].message);
        let c = run(json!({"steps": [{"id": "s", "filter": [{"col": "store", "op": "eq", "value": "Store 1"}],
            "measures": [{"fn": "count", "filter": [{"col": "store", "op": "eq", "value": "Store 2"}], "as": "n"}]}]}));
        assert_eq!(codes(&c), ["impossible_filter"]);
    }

    #[test]
    fn nothing_outside_the_language_parses() {
        for plan in [
            json!({"steps": [{"id": "s", "sql": "DROP TABLE x"}]}),
            json!({"steps": [{"id": "s", "filter": [{"col": "store", "op": "like", "value": "%"}]}]}),
            json!({"steps": [{"id": "s", "measures": [{"fn": "exec", "as": "x"}]}]}),
            json!({"steps": "all of them"}),
        ] {
            assert_eq!(parse(&plan).unwrap_err().code, "bad_shape", "{plan}");
        }
    }

    #[test]
    fn steps_build_on_steps() {
        // The stores whose differences are over 5 in size, with their share of deposits.
        let c = run(json!({"steps": [
            {"id": "per_store", "group_by": ["store"], "measures": [
                {"fn": "count", "as": "deposits"},
                {"fn": "count", "filter": [{"col": "diff", "op": "ne", "value": 0}], "as": "off"},
                {"fn": "sum", "col": "diff", "abs": true, "as": "size"}
            ], "compute": [{"as": "rate", "op": "div", "left": "off", "right": "deposits"}]},
            {"id": "worst", "from": "per_store", "filter": [{"col": "size", "op": "gt", "value": 5}],
             "order_by": [{"by": "rate", "dir": "desc"}], "limit": 3}
        ]}));
        assert!(c.ok, "{:?}", c.errors);
        assert_eq!(c.plan.as_ref().unwrap().answer.as_deref(), Some("worst"));
        let compiled = compile(&schema(), &Limits::default(), &c).unwrap();
        assert_eq!(compiled.steps.len(), 2);
        let last = &compiled.steps[1];
        assert!(last.sql.contains("count(*) FILTER (WHERE \"diff\" <> ?) AS \"off\""), "{}", last.sql);
        assert!(last.sql.contains("FROM \"step_per_store\" WHERE \"size\" > ?"), "{}", last.sql);
        assert_eq!(last.params, vec![json!(0), json!(5)]);
        let rate = c.steps[0].columns.iter().find(|c| c.name == "rate").unwrap();
        assert_eq!(rate.ty, Ty::Decimal);
    }

    #[test]
    fn dates_group_by_their_parts_and_datetimes_compare_by_day() {
        let c = run(json!({"steps": [{
            "id": "s",
            "filter": [{"col": "counted_at", "op": "eq", "value": "2026-09-16"}],
            "group_by": [{"col": "day", "part": "month"}],
            "measures": [{"fn": "avg", "col": "notes", "as": "avg_notes"}]
        }]}));
        assert!(c.ok, "{:?}", c.errors);
        let sql = &compile(&schema(), &Limits::default(), &c).unwrap().steps[0].sql;
        assert!(sql.contains("strftime(\"day\", '%Y-%m') AS \"day_month\""), "{sql}");
        assert!(sql.contains("CAST(\"counted_at\" AS DATE) = CAST(? AS DATE)"), "{sql}");
        assert!(sql.contains("round(avg(\"notes\"), 4)"), "{sql}");
    }

    #[test]
    fn unused_steps_are_warned_about() {
        let c = run(json!({"steps": [{"id": "a"}, {"id": "b"}]}));
        assert!(c.ok);
        assert_eq!(c.warnings[0].code, "unused_step");
    }

    #[test]
    fn the_json_schema_lists_the_reports_columns() {
        let s = json_schema(&schema(), &Limits::default());
        let kinds = &s["properties"]["steps"]["items"]["properties"]["measures"]["items"]["anyOf"];
        let cols = &kinds[0]["properties"]["col"]["enum"];
        assert!(cols.as_array().unwrap().contains(&json!("counted")));
        assert!(!cols.as_array().unwrap().contains(&json!("_row")));
        // Only a count may leave its column out.
        assert_eq!(kinds[0]["required"], json!(["fn", "col", "as"]));
        assert!(kinds[0]["properties"]["fn"]["enum"].as_array().unwrap().contains(&json!("sum")));
        assert_eq!(kinds[1]["properties"]["fn"]["enum"], json!(["count"]));
        assert_eq!(kinds[1]["required"], json!(["fn", "as"]));
    }
}
