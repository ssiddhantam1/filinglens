# Issue tracker: Local Markdown

Issues and specs for this repo live as markdown files in `.scratch/`.

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`
- Tickets are one file each at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01` in dependency order
- State is a `Status:` line near the top of each ticket (`ready-for-agent`, `ready-for-human`, `claimed`, `resolved`)
- Comments append to the bottom of the file under `## Comments`

"Publish to the issue tracker" means create a file there. "Fetch the relevant ticket" means read it.
