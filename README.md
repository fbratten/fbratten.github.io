# fbratten.github.io

Personal landing page for Fredrik Brattén.

**Live Site:** https://fbratten.github.io/

## Tech Stack

- Pure HTML + [Tailwind CSS](https://tailwindcss.com/) (CDN)
- [Chart.js](https://www.chartjs.org/) and native Canvas 2D for selected interactive evidence profiles
- [Shields.io](https://shields.io/) badges
- [readme-typing-svg](https://github.com/DenverCoder1/readme-typing-svg) animation
- Hosted on GitHub Pages

## Features

- Dark theme with card-based project grid
- Hover effects and gradient accents
- Responsive mobile layout
- Links to project showcases and demos
- Public-safe recruiter proof packages for selected private-source projects
- Interactive, source-pinned method profiles for methods, protocols and prompt systems

## Projects Showcased

- [Methods, Protocols & Prompt Systems](https://fbratten.github.io/methods/) - Interactive, source-pinned method profiles beginning with 5PP
- [Broker Lane Sandbox evidence card](https://fbratten.github.io/broker-lane-sandbox/) - Source-first orientation for a public default-deny execution boundary with explicit security non-claims
- [AgentRadar multi-agent activity](https://fbratten.github.io/agentradar/) - Follow lead agents, subagents and collaborations in a recorded demo available in English and Swedish
- [Worktrace provenance proof](https://fbratten.github.io/worktrace/) - Synthetic local-first evidence ledger demonstrating temporal honesty, privacy receipts and derived reports
- [Vertex visual systems proof](https://fbratten.github.io/vertex/) - Synthetic Three.js scene demonstrating the canonical node, edge, event, provenance, focus and replay model
- [Gate Monitor runtime-governance proof](https://fbratten.github.io/gate-monitor/) - Synthetic decision demonstrator for cost, progress, quality and memory thresholds
- [Adaptivearts.ai architecture case study](https://fbratten.github.io/adaptivearts-ai/) - Astro, React, Supabase Auth and a server-side Gemini provider boundary
- [MADS - Multi-Agent Developer Sandbox](https://fbratten.github.io/mads/) - Human-in-the-loop agentic development environment with typed actions, reviewable ChangeSets and durable audit evidence
- [8me](https://fbratten.github.io/8me-showcase/) - Autonomous loop toolkit
- [SPINE](https://fbratten.github.io/spine-showcase/) - Context engineering backbone
- [Intelligence Engine](https://fbratten.github.io/intelligence-engine-showcase/) - Schema-driven knowledge graphs and hybrid retrieval
- [From Blueprint to Application](https://adaptivearts.ai/book/) - Enterprise Prompt Engineering book
- And more...

---

*Part of the [Adaptivearts.ai®](https://adaptivearts.ai) initiative*


## Portfolio navigation

- [Projects](https://fbratten.github.io/projects/)
- [Methods](https://fbratten.github.io/methods/)
- [Labs](https://fbratten.github.io/labs/)
- [Articles with original hero images](https://fbratten.github.io/articles/)
- [Blueprint AI Studio: book, LMS and progress](https://fbratten.github.io/blueprint-ai-studio/)
- [From Blueprint to Application on Adaptivearts.ai](https://adaptivearts.ai/book/)
- [All pages](https://fbratten.github.io/all-pages/)

Shared navigation and breadcrumbs are rendered into the HTML, so they work without
JavaScript. After changing `articles/entries.json`, `blueprint-ai-studio/progress.json`
or adding a page, run `python scripts/build_navigation.py`. Use `--check` in CI.
See [navigation review](docs/navigation-review.md) for scope, evidence and the
public progress update procedure.

## Publishing the tested site

The Pages interaction workflow builds the Jekyll site from the tracked commit
and seals the result with `scripts/pages_release.py`. Every `.html` file in the
built tree gets exactly one browser policy with per-page script hashes, pages
rendered from Markdown included. The theme ends those pages with an anchor
script from cdnjs; the policy admits no third-party script, so sealing removes
it. Their heading ids and direct links are unchanged, and only the hover link
beside each heading is gone. `pages-release.json` then records the release SHA
and the SHA-256 of every other built file. `check` fails with the exact path if
a page has no policy, has more than one, loads a third-party script or uses
another HTML suffix, or if the tree, the manifest and the digest that sealing
printed disagree. It runs after sealing and again before the tree is packaged.
The browser checks run on that output. Only a successful verification of `main` can
upload the artifact used by the deployment job.

Live acceptance fetches the published receipt, compares its SHA-256 with the
digest the build job produced, then fetches every file the manifest lists and
compares the bytes. It reports how many of the listed files match and, when
they do not all match, names each one that differs or is missing. The receipt is not in its own list; the
build digest is what vouches for it. A file that is published but not listed
cannot be detected, because a static host offers no directory listing.

A page that needs a stricter policy than the common one declares it in
`PAGE_TIGHTENING` in the same script. A page must not carry its own
`Content-Security-Policy` meta; sealing stops if one does.

For the one-time cutover, select **GitHub Actions** as the Pages source and
require the **verify** PR check on `main`. Preserve the existing review and
signature rules. After the workflow is on `main`, run it on `main` to deploy
and verify the first release. A failed pretest must leave the deploy job skipped.

Chart.js and Three.js are served locally. Run `npm ci --ignore-scripts` and
`npm run vendor` to reproduce the checked-in modules and license files.
Treat additions under `archived/` as public at first commit. Review the original
content and its publication classification before adding it to a public branch.
