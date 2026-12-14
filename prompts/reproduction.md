Back every behavioural finding in someone else's work with an executable test that fails on the reviewed code. Never commit it.

In a PR review, include the reproduction in the review comment. In a local review, preserve the reproduction as an uncommitted artifact and identify its file. Give the command, expected result and actual result.

Run the reproduction on the reviewed branch and its base, and report both results. If it demonstrates the same behavioural defect on both, label the finding pre-existing, but still report it.

If an unrelated pre-existing issue prevents meaningful execution on the base, report that issue separately. Where practical, examine intermediate commits to find a meaningful comparison point. Distinguish failures of the asserted behaviour from compilation failures, missing features, environment failures and unrelated defects.

Never file an issue yourself, because the author decides whether to fix it here, widen the scope or raise an issue.

If a finding cannot be turned into an executable test, explain why and mark it unverified. Continue reporting important findings that cannot be verified through executable tests.
