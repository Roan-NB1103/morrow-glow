#!/bin/sh
# Rebuild Silver and Gold from Bronze into new namespaces and compare them with
# the live ones (README.md, "Rebuilding from Bronze").
# Usage: demo/dbt/scripts/rebuild.sh SUFFIX        # for example _rb1
#
# 1. As mg_writer, dbt runs every model into silver<SUFFIX> and gold<SUFFIX>
#    from all of Bronze (dbt run --vars mg_schema_suffix). Bronze is only
#    read; silver and gold are not touched. `run`, not `build`: a failing test
#    would make `build` skip the models below it, and the comparison would
#    show tables missing instead of what the rebuild holds.
# 2. As mg_writer, dbt tests the rebuilt tables (dbt test, same variable) and
#    the summary is printed; failing tests are listed, not fatal here.
# 3. As mg_reader, live and rebuilt tables are dumped and compared table by
#    table (scripts/compare_dumps.py): same keys, every column equal.
# Exits 0 when the rebuild equals the live tables, 1 when it differs or the
# run fails.
#
# Replacing the live tables is not done here: mg_writer cannot drop or rename
# tables (ADR-0013, decision 2). The administrator's step is printed at the
# end. The new namespaces stay until an administrator drops them.
# Environment: as scripts/dbt.sh (the stack running).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
# Longest SUFFIX: keeps silver<SUFFIX> and gold<SUFFIX> short namespace names.
SUFFIX_MAX_CHARS=30
# Row limit of dbt show, above every demo table's size (estimated), so that a
# whole table is compared; dbt show's own default is 5.
SHOW_MAX_ROWS=1000000
[ $# -eq 1 ] || { echo "usage: $0 SUFFIX   (an underscore and 1 to $SUFFIX_MAX_CHARS lower-case letters or digits)" >&2; exit 2; }
suffix=$1
case $suffix in
  _*) ;;
  *) echo "error: SUFFIX must start with an underscore" >&2; exit 2 ;;
esac
if ! printf '%s' "$suffix" | grep -Eqx "_[a-z0-9]{1,$SUFFIX_MAX_CHARS}"; then
  echo "error: SUFFIX must be an underscore and 1 to $SUFFIX_MAX_CHARS lower-case letters or digits" >&2
  exit 2
fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

dbt() { "$dir/scripts/dbt.sh" "$@"; }
vars="{mg_schema_suffix: '$suffix'}"
echo "# 1. dbt run into silver$suffix and gold$suffix from Bronze, as mg_writer"
if ! dbt run --vars "$vars" >"$work/run.out" 2>&1; then
  grep -E '^(Summary|Failure|  )' "$work/run.out" | tail -20 # the last failures
  echo "error: the rebuild failed" >&2
  exit 1
fi
grep -E '^Summary:' "$work/run.out" | tail -1

echo "# 2. dbt test on the rebuilt tables, as mg_writer"
dbt test --vars "$vars" >"$work/test.out" 2>&1 || true
grep -E '^Summary:' "$work/test.out" | tail -1
grep -E '^ *(Failed|Warning) ' "$work/test.out" || true

echo "# 3. compare with silver and gold, as mg_reader"
status=0
for layer in silver gold; do
  dbt --reader show --output json --limit "$SHOW_MAX_ROWS" --inline "$(python3 "$dir/tests/check_$layer.py" dump-sql)" >"$work/live-$layer.out" 2>&1
  dbt --reader show --output json --limit "$SHOW_MAX_ROWS" \
    --inline "$(python3 "$dir/tests/check_$layer.py" dump-sql --suffix "$suffix")" >"$work/rebuilt-$layer.out" 2>&1
  python3 "$dir/scripts/compare_dumps.py" "$work/live-$layer.out" "$work/rebuilt-$layer.out" || status=1
done
if [ "$status" = 0 ]; then
  echo "# the rebuild from Bronze equals the live Silver and Gold tables"
else
  echo "# the rebuild from Bronze differs from the live tables (above)"
fi
cat <<PLAN
# To replace the live tables with a rebuild (administrator, not run here):
#   1. stop the loads and dbt runs;
#   2. as root, drop the tables of silver and gold (Polaris management API);
#   3. run demo/dbt/scripts/dbt.sh build: it creates them again from all of
#      Bronze, the same models as step 1 above;
#   4. as root, drop the namespaces silver$suffix and gold$suffix.
PLAN
exit "$status"
