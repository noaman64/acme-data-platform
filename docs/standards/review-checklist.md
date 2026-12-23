# Review checklist

For anyone reviewing a change to the dbt project. GitHub already checks the layout, the names and the unit tests, so spend the time on what it can't see.

## Is it right?

- [ ] The description says what one row is, and the SQL matches it.
- [ ] No join can add or lose rows by accident.
- [ ] Dates use the business date or trading day, not the date of a UTC time.
- [ ] Money is `decimal`, and it is clear which currency it is in and whether it includes VAT.
- [ ] Links to a table with history use the version from that time.
- [ ] Late, changed and deleted rows are handled.
- [ ] The totals were compared with the source or the old version, and the pull request says how.

## Is it safe?

- [ ] Personal details are marked and hidden outside prod.
- [ ] Nothing that reports use has been renamed or removed. If it has, whoever uses it knows.
- [ ] The pull request says whether an incremental model must be rebuilt from the start.
- [ ] Nothing drops or rebuilds a snapshot. That history can't be made again.

## Will the next person understand it?

- [ ] There is a test that would fail if this change were wrong.
- [ ] The logic is in one place, not copied from another model.
- [ ] Measures such as RevPAR come from the shared definitions in `models/semantic/`.
- [ ] Any new exception to dbt's advice has a good reason.
