//! What `up` installs: the edition and the optional features. The choice is
//! made once, on the first run, and kept beside the local data; an option of
//! `up` changes it.

use std::io::{self, BufRead, IsTerminal, Write};
use std::path::Path;

/// An optional feature: its name on the command line and in words.
struct Feature {
    name: &'static str,
    words: &'static str,
}

pub const ONTOLOGY: &str = "ontology";
const METRICS: &str = "metrics";
/// The optional features of Light that exist. MCP (v0.2.0) joins them;
/// Kubernetes belongs to Full (v2.0.0, ADR-0027).
const FEATURES: [Feature; 2] = [
    Feature {
        name: METRICS,
        words: "Metrics: define and chart metrics (MetricFlow)",
    },
    Feature {
        name: ONTOLOGY,
        words: "Ontology (preview): the business meaning of the tables (Open Ontologies)",
    },
];
/// The kept choice, relative to the checkout (git-ignored).
const FILE: &str = "data/local/features";

/// What the command line asks for.
#[derive(Debug, PartialEq, Eq, Clone)]
pub enum Choice {
    /// Nothing: the kept choice, or the questions on the first run.
    Kept,
    /// The questions again.
    Ask,
    With(Vec<String>),
}

/// The features to install and how they were chosen.
#[derive(Debug, PartialEq, Eq)]
pub struct Installation {
    /// Names, in the order of `FEATURES`.
    pub features: Vec<&'static str>,
    /// Chosen in this run, on the terminal.
    pub asked: bool,
}

impl Installation {
    /// For the scripts and the Compose files: `metrics,ontology`.
    pub fn list(&self) -> String {
        self.features.join(",")
    }

    pub fn has(&self, name: &str) -> bool {
        self.features.contains(&name)
    }

    /// Keeps the choice for the next run.
    pub fn keep(&self, root: &Path) -> Result<(), String> {
        let file = root.join(FILE);
        file.parent()
            .map_or(Ok(()), std::fs::create_dir_all)
            .and_then(|()| std::fs::write(&file, format!("{}\n", self.list())))
            .map_err(|e| format!("{}: {e}", file.display()))
    }
}

/// `all`, `none` or a list such as `metrics,ontology`; `Err` names an
/// unknown feature.
pub fn parse(list: &str) -> Result<Choice, String> {
    let names: Vec<String> = match list {
        "all" => FEATURES.iter().map(|f| f.name.to_owned()).collect(),
        "none" => Vec::new(),
        _ => list.split(',').map(|n| n.trim().to_owned()).collect(),
    };
    match names
        .iter()
        .find(|n| !FEATURES.iter().any(|f| f.name == *n))
    {
        Some(unknown) => Err(unknown.clone()),
        None => Ok(Choice::With(names)),
    }
}

/// The features among `names`, in the order of `FEATURES`.
fn known(names: &[String]) -> Vec<&'static str> {
    FEATURES
        .iter()
        .map(|f| f.name)
        .filter(|name| names.iter().any(|n| n == name))
        .collect()
}

/// What to install: the choice of the command line, else the kept one, else
/// the answers on the terminal; with nobody to ask (`may_ask`), everything.
pub fn resolve(choice: &Choice, root: &Path, may_ask: bool) -> Result<Installation, String> {
    let given = |names: &[String]| Installation {
        features: known(names),
        asked: false,
    };
    let terminal = may_ask && io::stdin().is_terminal() && io::stdout().is_terminal();
    let kept = || {
        let text = std::fs::read_to_string(root.join(FILE)).ok()?;
        let text = text.trim();
        match parse(if text.is_empty() { "none" } else { text }) {
            Ok(Choice::With(names)) => Some(names),
            _ => None,
        }
    };
    match choice {
        Choice::With(names) => Ok(given(names)),
        Choice::Kept => match kept() {
            Some(names) => Ok(given(&names)),
            None if terminal => ask(&mut io::stdin().lock(), &mut io::stdout()),
            None => Ok(Installation {
                features: FEATURES.iter().map(|f| f.name).collect(),
                asked: false,
            }),
        },
        Choice::Ask if terminal => ask(&mut io::stdin().lock(), &mut io::stdout()),
        Choice::Ask => Err("--select needs a terminal; use --with instead".to_owned()),
    }
}

/// Asks for the edition and the features.
fn ask(input: &mut dyn BufRead, out: &mut dyn Write) -> Result<Installation, String> {
    let failed = |e: io::Error| e.to_string();
    writeln!(
        out,
        "\nEdition\n\
         \x20 1  Light  Docker Compose on this computer\n\
         \x20 2  Full   Light and Kubernetes (planned for v2.0.0)"
    )
    .map_err(failed)?;
    while question(input, out, "Choose [1]: ", &["1", "2"], "1")? == "2" {
        writeln!(
            out,
            "Full is not available yet. Light can be extended to Full later; the data is kept."
        )
        .map_err(failed)?;
    }
    writeln!(
        out,
        "\nLight\n\
         \x20 1  Full install (suggested): every feature\n\
         \x20 2  Select features"
    )
    .map_err(failed)?;
    let mut features: Vec<&'static str> = FEATURES.iter().map(|f| f.name).collect();
    if question(input, out, "Choose [1]: ", &["1", "2"], "1")? == "2" {
        writeln!(
            out,
            "\nAlways installed: catalog, lineage, Model editor and pipelines"
        )
        .map_err(failed)?;
        features.clear();
        for feature in &FEATURES {
            let asked = format!("  {} [Y/n]: ", feature.words);
            if question(input, out, &asked, &["y", "n"], "y")? == "y" {
                features.push(feature.name);
            }
        }
        writeln!(out, "  MCP for AI agents: planned for v0.2.0").map_err(failed)?;
    }
    Ok(Installation {
        features,
        asked: true,
    })
}

/// Asks until the answer is one of `answers`; an empty one is `default`.
pub fn question<'a>(
    input: &mut dyn BufRead,
    out: &mut dyn Write,
    text: &str,
    answers: &[&'a str],
    default: &'a str,
) -> Result<&'a str, String> {
    loop {
        write!(out, "{text}")
            .and_then(|()| out.flush())
            .map_err(|e| e.to_string())?;
        let mut line = String::new();
        if input.read_line(&mut line).map_err(|e| e.to_string())? == 0 {
            return Err("nothing was chosen".to_owned());
        }
        let line = line.trim().to_lowercase();
        if line.is_empty() {
            return Ok(default);
        }
        if let Some(answer) = answers.iter().find(|a| **a == line) {
            return Ok(answer);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn answered(answers: &str) -> Result<Installation, String> {
        ask(&mut answers.as_bytes(), &mut Vec::new())
    }

    #[test]
    fn the_questions_lead_to_the_features() {
        let features = |answers: &str| answered(answers).expect("answered").features;
        assert_eq!(features("\n\n"), ["metrics", "ontology"]);
        assert_eq!(features("1\n2\nY\nn\n"), ["metrics"]);
        assert_eq!(features("1\n2\nn\nn\n"), [""; 0]);
        // Full is not there yet, and an unclear answer is asked again.
        assert_eq!(features("2\n1\n9\n1\n"), ["metrics", "ontology"]);
        assert!(answered("1\n").is_err(), "the input ended");
    }

    #[test]
    fn a_choice_is_kept_until_another_is_made() {
        let root = std::env::temp_dir().join(format!("mg-cli-features-{}", std::process::id()));
        for list in ["ontology", "none", "all"] {
            let chosen = resolve(&parse(list).expect("known"), &root, false).expect("resolved");
            chosen.keep(&root).expect("kept");
            assert_eq!(
                resolve(&Choice::Kept, &root, false).expect("kept").list(),
                chosen.list(),
                "{list}"
            );
        }
        assert_eq!(parse("ontology,nothing"), Err("nothing".to_owned()));
        assert_eq!(parse(""), Err(String::new()));
        let _ = std::fs::remove_dir_all(&root);
    }
}
