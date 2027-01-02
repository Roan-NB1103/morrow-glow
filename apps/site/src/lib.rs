//! The public site. It renders the handbook (`docs/handbook`) with a home
//! page for each language. `cargo run` serves it for editing; `site:export`
//! writes every page as a static file, and only those files are published:
//! there is no server to run or to pay for.

mod app;
pub mod book;
pub mod export;
pub mod pages;
pub mod testing;

pub use app::{configure, create};
