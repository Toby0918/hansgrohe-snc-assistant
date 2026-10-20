# Issue tracker: GitHub

Issues and specs live in GitHub Issues. Use the gh CLI.

## Repository

Repository: `Toby0918/hansgrohe-snc-assistant` (private).
URL: https://github.com/Toby0918/hansgrohe-snc-assistant
The `origin` remote uses HTTPS.

Run tracker commands from this repository, or supply
`--repo Toby0918/hansgrohe-snc-assistant` explicitly.
Confirm `git remote -v` before operating on a different checkout.

## Operations

- Create: gh issue create --title "..." --body-file <file>
- Read: gh issue view <number> --comments
- List: gh issue list --state open --json number,title,body,labels,comments
- Comment: gh issue comment <number> --body-file <file>
- Labels: gh issue edit <number> --add-label "..." or --remove-label "..."
- Close: gh issue close <number> --comment "..."

Use a UTF-8 file for multiline bodies and pass it with --body-file.
Use docs/agents/triage-labels.md for label names.

## Pull requests as a triage surface

PRs as a request surface: no.

## Skill instructions

"Publish to the issue tracker" means create a GitHub issue.
"Fetch the relevant ticket" means read the issue and its comments.

## Wayfinding

- Map: one issue labelled wayfinder:map.
- Children: GitHub sub-issues labelled wayfinder:<type>,
  where type is research, prototype, grilling, or task.
- Fallback: link child issues in the map's task list and place
  "Part of #<map>" at the top of each child's body.
- Blocking: use native issue dependencies; if unavailable,
  record "Blocked by: #<number>" in the issue body.
- Frontier: select the first open, unblocked, unassigned child
  in map order.
- Claim: assign the issue to the driving developer before work.
- Resolve: comment with the answer, close the child, and append
  a summary and link to Decisions-so-far in the map.
