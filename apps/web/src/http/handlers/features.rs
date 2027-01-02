//! The optional features and how far the installation of each is, for the
//! menu and the progress that every page shows (InstallProgress.tsx).

use super::control_plane;
use super::run_logs::answer;
use laravel::prelude::Response;

pub async fn list() -> Response {
    answer(control_plane::fetch("/api/v1/features").await)
}
