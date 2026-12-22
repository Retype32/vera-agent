//! Vera core: the parts of the agent that must be exact and fast.
//!
//! * `layout`: find the table in any report file, with no knowledge of the report.
//! * `plan`: check a query plan against a report's columns and compile it to SQL.
//! * `solve`: find the rows whose amounts add up to a given figure.

pub mod grid;
pub mod layout;
mod panels;
pub mod plan;
mod reprints;
pub mod solve;
pub mod values;
