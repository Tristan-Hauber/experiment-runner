Review the changes between {base} and HEAD.

Identify correctness defects and behavioural regressions.
Report findings only. Do not modify production code or commit changes.

Use applicable existing review skills.

When verification is blocked by sandbox restrictions, request narrowly scoped elevated permissions for the necessary command through the existing approval mechanism. Do not switch the entire session to unrestricted access.

If elevated execution is denied or unavailable, try an equivalent verification method where practical. Otherwise, explicitly report what could not be verified.

Distinguish tests actually executed from tests inferred to pass.
Report any elevated execution and its outcome.

The supplied checkout may contain a temporary snapshot commit. A clean git status does not mean there are no changes to review. Compare the specified base against HEAD to identify the changes under review.
