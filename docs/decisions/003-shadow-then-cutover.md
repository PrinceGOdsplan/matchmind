# Shadow, then cutover

Before the public site became the only locker, I served a read-only shadow of it through the same tunnel. Reads worked. Writes, including admin jobs and lock writes, returned 403. Locking stayed on the previous machine until the shadow copy had been checked.

Cutover flipped that copy out of shadow, started the lock job on the server, and left the previous machine as a fallback. Existing lock rows were copied first and then left untouched. There is a written rollback path if a later lock pass or data refresh fails.

The public site is one copy. I did not keep a second public edition running beside it.
