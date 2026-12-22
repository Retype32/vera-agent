//! Vera core: the parts of the agent that must be exact and fast.
//!
//! * `layout`: find the table in any report file, with no knowledge of the report.
//! * `headings`: which rows are the table's heading, and what its columns are called.
//! * `plan`: check a query plan against a report's columns and compile it to SQL.
//! * `solve`: find the rows whose amounts add up to a given figure.

pub mod grid;
pub mod headings;
pub mod layout;
pub mod plan;
pub mod solve;
pub mod values;
