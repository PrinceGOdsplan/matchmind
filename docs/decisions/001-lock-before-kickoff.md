# Lock before kickoff

Predictions that can be edited after the fact are not a record. I write each one to an append-only log before kickoff, with the time it was saved and a hash of the previous row.

The job runs every 15 minutes. A fixture is locked only inside a 60 to 90 minute window before kickoff; on a regular schedule that shrinks to 60 to 75 minutes, so the lock is late, when line-ups are usually out, and still before the 60-minute cutoff. The first lock wins. The latest input time must be earlier than the lock time, so a row cannot be backdated. Missing values stay null.

After the match, a settlement is written once, from a final score, and only after a wait. Existing lock rows are never updated or deleted. If the chain does not recompute, `verify_chain` points at the first bad row.
