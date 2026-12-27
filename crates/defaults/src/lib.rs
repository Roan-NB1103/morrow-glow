//! Values shared by several languages (ADR-0022).
//!
//! The constants are rendered at build time from `config/defaults.env` by
//! `build.rs`; each carries the file's description and source as its doc
//! comment. Edit the file, not this crate.

include!(concat!(env!("OUT_DIR"), "/defaults.rs"));
