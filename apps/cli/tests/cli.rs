//! End-to-end tests: run the built binary as a user would.

use std::process::{Command, Output};

fn run(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_morrow-glow"))
        .args(args)
        .output()
        .expect("the binary built by cargo can be started")
}

fn text(bytes: &[u8]) -> String {
    String::from_utf8(bytes.to_vec()).expect("output is UTF-8")
}

#[test]
fn version_prints_name_and_version() {
    let out = run(&["--version"]);
    assert!(out.status.success());
    assert_eq!(
        text(&out.stdout),
        format!("morrow-glow {}\n", env!("CARGO_PKG_VERSION"))
    );
    assert!(out.stderr.is_empty());
}

#[test]
fn help_succeeds_and_lists_doctor() {
    for args in [&["--help"][..], &[][..]] {
        let out = run(args);
        assert!(out.status.success(), "{args:?}");
        let stdout = text(&out.stdout);
        assert!(stdout.contains("Usage: morrow-glow"), "{stdout}");
        assert!(stdout.contains("doctor [--project NAME]"), "{stdout}");
        assert!(stdout.contains("Planned"), "{stdout}");
    }
}

#[test]
fn planned_command_is_a_usage_error() {
    let out = run(&["init"]);
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
    let stderr = text(&out.stderr);
    assert!(
        stderr.contains("unknown command or option \"init\""),
        "{stderr}"
    );
    assert!(stderr.contains("--help"), "{stderr}");
}

#[test]
fn extra_argument_is_a_usage_error() {
    let out = run(&["--version", "now"]);
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
}

#[test]
fn terminal_escape_sequences_are_not_echoed() {
    let out = run(&["\u{1b}]0;title\u{7}"]);
    assert_eq!(out.status.code(), Some(2));
    assert!(
        !out.stderr.contains(&0x1b) && !out.stderr.contains(&0x07),
        "raw control bytes reached the terminal: {:?}",
        text(&out.stderr)
    );
}

#[test]
fn doctor_usage_error_exits_2() {
    let out = run(&["doctor", "--project"]);
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
    assert!(text(&out.stderr).contains("--project needs a value"));
}

#[test]
fn stack_commands_outside_a_checkout_fail_without_starting_anything() {
    let dir = std::env::temp_dir();
    for command in ["up", "status", "down", "token"] {
        let out = std::process::Command::new(env!("CARGO_BIN_EXE_morrow-glow"))
            .arg(command)
            .current_dir(&dir)
            .output()
            .expect("run");
        assert_eq!(out.status.code(), Some(1), "{command}");
        assert!(out.stdout.is_empty(), "{command}");
        assert!(
            text(&out.stderr).contains("not inside a morrow-glow checkout"),
            "{command}"
        );
    }
}
