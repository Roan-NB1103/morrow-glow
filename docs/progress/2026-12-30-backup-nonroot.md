# 2026-12-30: the backup works for users other than root

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/169
- Summary: `scripts/backup.sh` and `restore.sh` run with `umask 077`, so the age binaries that `ensure_age` copied into its local image were mode 0700 and owned by root. The image runs as the invoking user, so for anyone but root `keygen`, `create` and `restore.sh` stopped ("age-keygen failed"). The binaries are now readable and executable by everyone in the image; the keys, the staging directory and the archive keep `umask 077`.
- An image built before this change is rebuilt when it does not run as the current user.
- `keygen` now prints why age-keygen failed; it used to hide the message.
- Found by the first run of `backup-restore.yml` on GitHub (#168), where the user is not root. The earlier local runs, including the one for #164, ran as root, which hid it.
- Evidence: see the PR.
- Waits on the founder: review; then update the branch of #168, whose check should pass.
