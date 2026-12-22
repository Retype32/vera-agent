//! Vera core: the parts of the agent that must be exact and fast.
//!
//! * `layout`: find the table in any report file, with no knowledge of the report.
//! * `halves`: read a list printed in two or more halves next to each other as one list.
//! * `plan`: check a query plan against a report's columns and compile it to SQL.
//! * `shared_heads`: which columns a heading printed over several of them names.
//! * `solve`: find the rows whose amounts add up to a given figure.

pub mod grid;
pub mod halves;
pub mod layout;
pub mod plan;
mod shared_heads;
pub mod solve;
pub mod values;
