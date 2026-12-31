# Metrics: define them and save charts

- PR: not opened yet; branch `claude/v01-metrics-define`
- Summary: a person says once what a table of theirs means (row key, date, group by, links), defines metrics on it without SQL (sum, count, different values, smallest, largest, average, ratio), and saves one chart under a name. Averages and ratios are marked "In development"; v0.2.0 reviews them. Old tables and changed definitions are said. The backup takes all of it. The missing descriptions in the project's dbt YAML are filled in.
- Found by the tests on real images:
  - the backup left out meanings, metrics and charts without an error, because the copy step had its own list of folders. It now takes every saved file, and one of an unknown kind stops it;
  - deleting a table that a metric uses answered `invalid_sql` instead of the documented `in_use`.
- Independent review (tried to refute seven claims). Support before the fixes: right numbers 60 %, no text becomes code 95 %, nothing broken misleads or stops others 30 %, saving at once 80 %, web forms 75 %, backup 90 %, documents and fit 65 %. Changed because of it, each with a test unless said otherwise:
  - a metric named like a column beside it (`store`, by store) showed the store's ID as its value;
  - at start, one bad metric could take down a good table whose link target was checked after it;
  - a metric of the project that arrives later under a person's name was hidden by the person's;
  - one spoilt chart file, or a label with half a character, stopped all of a person's metrics;
  - a deletion during the check at start could be undone in memory; a check that failed blocked saving until a restart;
  - a table was not said to be behind when the saved table that it reads was;
  - in the forms (type-checked, not yet tried in a browser): the currency is proposed again after a change from count to sum, amounts added up as plain numbers are warned about, a saved link does not claim that all rows match, and what uses a table includes ratios, linked tables and charts;
  - `.` and `..` in an address cannot lead to another route.
- Not changed: editing a model during a run, named by the review, is refused by the Control Plane (`run_active`). If the project changes a column from a number to a text, "largest" compares it as text.
- Known limits: after a restore, own tables say that they are behind until their next run; a deletion carries no version.
- Not run: arm64.
