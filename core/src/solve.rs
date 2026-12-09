//! Which rows add up to this figure?
//!
//! Given amounts and a target, find every combination of up to four rows whose amounts
//! sum to the target, within a tolerance. An auditor's question: a till is 350.00
//! short; which deposits, taken together, come to exactly that?
//!
//! Amounts are whole cents, so sums are exact. The search is exhaustive within its
//! limits and says when a limit cut it short.

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Deserialize)]
pub struct Item {
    pub id: i64,
    /// A plain decimal number, e.g. "120.50".
    pub amount: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Request {
    pub items: Vec<Item>,
    pub target: String,
    #[serde(default)]
    pub tolerance: Option<String>,
    #[serde(default = "default_max_items")]
    pub max_items: usize,
    #[serde(default = "default_max_solutions")]
    pub max_solutions: usize,
}

fn default_max_items() -> usize {
    3
}
fn default_max_solutions() -> usize {
    50
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Solution {
    pub ids: Vec<i64>,
    pub sum: String,
    /// sum − target.
    pub off_by: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct Response {
    pub solutions: Vec<Solution>,
    /// True when more combinations exist than were returned, or the search was limited.
    pub truncated: bool,
    pub notes: Vec<String>,
}

/// "120.50" → 12050. Rejects anything that is not a plain decimal with at most two places.
pub fn to_cents(text: &str) -> Result<i64, String> {
    let t = text.trim();
    let (negative, body) = match t.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, t),
    };
    let (whole, frac) = body.split_once('.').unwrap_or((body, ""));
    let frac = frac.trim_end_matches('0');
    if whole.is_empty() || !whole.chars().all(|c| c.is_ascii_digit()) || !frac.chars().all(|c| c.is_ascii_digit()) {
        return Err(format!("'{text}' is not a plain number"));
    }
    if frac.len() > 2 {
        return Err(format!("'{text}' has more than two decimal places"));
    }
    let whole: i64 = whole.parse().map_err(|_| format!("'{text}' is too large"))?;
    let frac: i64 = format!("{frac:0<2}").parse().unwrap_or(0);
    let cents = whole.checked_mul(100).and_then(|w| w.checked_add(frac)).ok_or(format!("'{text}' is too large"))?;
    Ok(if negative { -cents } else { cents })
}

pub fn from_cents(cents: i64) -> String {
    let sign = if cents < 0 { "-" } else { "" };
    let abs = cents.abs();
    format!("{sign}{}.{:02}", abs / 100, abs % 100)
}

/// The most rows searched for each combination size; beyond these the search is cut.
const CAPS: [usize; 5] = [0, usize::MAX, 20_000, 1_500, 250];

pub fn solve(request: &Request) -> Result<Response, String> {
    let target = to_cents(&request.target)?;
    let tolerance = match &request.tolerance {
        Some(t) => to_cents(t)?.abs(),
        None => 0,
    };
    if request.max_items == 0 || request.max_items > 4 {
        return Err("max_items must be between 1 and 4".into());
    }
    let mut items: Vec<(i64, i64)> = Vec::with_capacity(request.items.len());
    for item in &request.items {
        items.push((to_cents(&item.amount)?, item.id));
    }
    items.sort();
    let mut notes = Vec::new();
    let mut truncated = false;
    let mut found: Vec<(Vec<i64>, i64)> = Vec::new();
    let limit = request.max_solutions.max(1);

    for size in 1..=request.max_items {
        let pool: &[(i64, i64)] = if items.len() > CAPS[size] {
            truncated = true;
            notes.push(format!(
                "Combinations of {size} were searched among the first {} of {} rows by amount.",
                CAPS[size],
                items.len()
            ));
            &items[..CAPS[size]]
        } else {
            &items
        };
        let mut chosen: Vec<usize> = Vec::with_capacity(size);
        search(pool, size, 0, 0, target, tolerance, &mut chosen, &mut found, limit + 1);
        if found.len() > limit {
            break;
        }
    }
    if found.len() > limit {
        found.truncate(limit);
        truncated = true;
        notes.push(format!("More than {limit} combinations fit; the first {limit} are shown."));
    }
    // Fewest rows first, then the closest.
    found.sort_by_key(|(ids, sum)| (ids.len(), (sum - target).abs(), ids.clone()));
    Ok(Response {
        solutions: found
            .into_iter()
            .map(|(mut ids, sum)| {
                ids.sort_unstable();
                Solution { ids, sum: from_cents(sum), off_by: from_cents(sum - target) }
            })
            .collect(),
        truncated,
        notes,
    })
}

/// Depth-first over the sorted pool; the last row of each combination is found by
/// binary search, so a size-k search costs n^(k-1) · log n.
#[allow(clippy::too_many_arguments)]
fn search(
    pool: &[(i64, i64)],
    size: usize,
    start: usize,
    sum: i64,
    target: i64,
    tolerance: i64,
    chosen: &mut Vec<usize>,
    found: &mut Vec<(Vec<i64>, i64)>,
    limit: usize,
) {
    if found.len() >= limit {
        return;
    }
    if chosen.len() + 1 == size {
        let low = target - tolerance - sum;
        let high = target + tolerance - sum;
        let from = start + pool[start..].partition_point(|(amount, _)| *amount < low);
        for (amount, id) in pool.iter().skip(from) {
            if *amount > high || found.len() >= limit {
                break;
            }
            let mut ids: Vec<i64> = chosen.iter().map(|&c| pool[c].1).collect();
            ids.push(*id);
            found.push((ids, sum + amount));
        }
        return;
    }
    for i in start..pool.len() {
        chosen.push(i);
        search(pool, size, i + 1, sum + pool[i].0, target, tolerance, chosen, found, limit);
        chosen.pop();
        if found.len() >= limit {
            return;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request(amounts: &[&str], target: &str, max_items: usize) -> Request {
        Request {
            items: amounts.iter().enumerate().map(|(i, a)| Item { id: i as i64 + 1, amount: a.to_string() }).collect(),
            target: target.to_string(),
            tolerance: None,
            max_items,
            max_solutions: 50,
        }
    }

    #[test]
    fn cents_are_exact() {
        assert_eq!(to_cents("120.50"), Ok(12050));
        assert_eq!(to_cents("-0.01"), Ok(-1));
        assert_eq!(to_cents("7"), Ok(700));
        assert_eq!(to_cents("7.5"), Ok(750));
        assert_eq!(to_cents("7.500"), Ok(750));
        assert!(to_cents("7.505").is_err());
        assert!(to_cents("abc").is_err());
        assert_eq!(from_cents(-5), "-0.05");
        assert_eq!(from_cents(12050), "120.50");
    }

    #[test]
    fn finds_singles_pairs_and_triples() {
        let r = solve(&request(&["100.00", "250.00", "50.00", "200.00", "350.00"], "350.00", 3)).unwrap();
        let ids: Vec<Vec<i64>> = r.solutions.iter().map(|s| s.ids.clone()).collect();
        assert_eq!(ids, vec![vec![5], vec![1, 2], vec![1, 3, 4]]);
        assert!(!r.truncated);
        assert!(r.solutions.iter().all(|s| s.off_by == "0.00"));
    }

    #[test]
    fn tolerance_and_negatives() {
        let mut q = request(&["100.10", "-20.00", "270.00"], "350.00", 3);
        q.tolerance = Some("0.10".into());
        let r = solve(&q).unwrap();
        assert_eq!(r.solutions.len(), 1);
        assert_eq!(r.solutions[0].ids, vec![1, 2, 3]);
        assert_eq!(r.solutions[0].off_by, "0.10");
    }

    #[test]
    fn nothing_fits() {
        let r = solve(&request(&["1.00", "2.00"], "10.00", 2)).unwrap();
        assert!(r.solutions.is_empty());
    }

    #[test]
    fn many_answers_are_cut_and_said() {
        let amounts = vec!["1.00"; 40];
        let r = solve(&request(&amounts, "2.00", 2)).unwrap();
        assert_eq!(r.solutions.len(), 50);
        assert!(r.truncated);
    }

    #[test]
    fn agrees_with_brute_force() {
        // A fixed pseudo-random set; every pair and triple checked the slow way.
        let mut x: u64 = 12345;
        let amounts: Vec<i64> = (0..60)
            .map(|_| {
                x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                ((x >> 33) % 20000) as i64 + 1
            })
            .collect();
        let target = amounts[3] + amounts[17] + amounts[42];
        let texts: Vec<String> = amounts.iter().map(|a| from_cents(*a)).collect();
        let mut q = request(&texts.iter().map(String::as_str).collect::<Vec<_>>(), &from_cents(target), 3);
        q.max_solutions = 10_000;
        let got = solve(&q).unwrap().solutions.len();
        let mut want = 0;
        for i in 0..60 {
            if amounts[i] == target {
                want += 1;
            }
            for j in i + 1..60 {
                if amounts[i] + amounts[j] == target {
                    want += 1;
                }
                for k in j + 1..60 {
                    if amounts[i] + amounts[j] + amounts[k] == target {
                        want += 1;
                    }
                }
            }
        }
        assert_eq!(got, want);
        assert!(want >= 1);
    }
}
