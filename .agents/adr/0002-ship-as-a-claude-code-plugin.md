# Ship native Claude Code and Codex plugins from one promoted-skill list

These skills have always been installable via [skills.sh](https://skills.sh/mattpocock/skills) (`npx skills add mattpocock/skills`), which copies editable skill files into a user's project across Claude Code, Codex, and other Agent-Skills-standard harnesses. A recurring request is a **plug-and-play** distribution: subscribe to the set as a read-only, always-current bundle you don't edit, rather than a fork you own. That is exactly what native plugin systems provide.

We ship native **Claude Code** and **Codex** plugins while keeping the existing bucketed source layout. The two plugin formats select skills differently, so they use different distribution adapters backed by one explicit promoted-skill list.

## The constraint: bucketed skills vs. single-path selection

Skills live in bucket folders under `skills/` — `engineering/` and `productivity/` are **promoted** (shipped); `misc/`, `personal/`, `in-progress/`, and `deprecated/` are **not**. A plugin must expose only the promoted set, which spans two of those bucket folders.

- **Claude Code** — `.claude-plugin/plugin.json` accepts `skills` as an **array of explicit skill-directory paths**. We list the promoted skills one by one, exclude everything else with zero ambiguity, and add `.claude-plugin/marketplace.json` so the repo is its own single-plugin marketplace. Verified end to end: `claude plugin validate . --strict` passes, and `marketplace add` → `install` resolves all promoted skills.

- **Codex** — `.codex-plugin/plugin.json` accepts `skills` only as a **single path string** (arrays are rejected with `missing or invalid plugin.json`), and Codex discovers `SKILL.md` files recursively under it. There is no way to name two bucket folders, or to curate a subset, from one path. Two escape hatches were tested and rejected:
  - Pointing at `./skills/` would also ship `deprecated/`, `in-progress/`, `personal/`, and `misc/` — retired, draft, and personal skills we deliberately don't promote.
  - A curated flat directory of **symlinks** into the buckets does not survive install: Codex copies the plugin tree into its cache and **drops symlinks**, so the skills arrive empty.

The robust choices are to restructure all source buckets or to materialize a promoted-only Codex package. Moving the source buckets would disrupt local development and every existing installation path. A manually maintained copy would create a second source of truth.

## Decision

- Keep `.claude-plugin/plugin.json`'s explicit `skills` array as the single promoted-skill list.
- Keep the bucketed `skills/` tree as the editable source.
- Materialize the listed directories as direct children of `plugins/wenren-skills/skills/` with `scripts/sync-codex-plugin.py`. Codex requires each direct child to be a skill directory, so the generated package is flat and contains no bucket directories.
- Normalize `disable-model-invocation: true` to `false` only in generated `SKILL.md` files because the Codex plugin validator rejects `true`. Preserve `agents/openai.yaml` unchanged; its `policy.allow_implicit_invocation: false` remains the Codex control for user-only skills.
- Commit the generated distribution so Codex's cache copy contains regular files rather than symlinks.
- Publish that package through `.agents/plugins/marketplace.json`.
- Keep the Claude Code plugin and skills.sh installation paths unchanged.

## Invariants this creates

- Every promoted skill has exactly one entry in `.claude-plugin/plugin.json`'s `skills` array.
- Every Claude manifest entry points into `skills/engineering/` or `skills/productivity/` and contains a `SKILL.md`.
- Promoted skill names must be globally unique because the Codex distribution is flat.
- `plugins/wenren-skills/skills/` deterministically matches the files reachable through that list, apart from the documented Codex frontmatter normalization. It is generated output and is never edited directly.
- `python3 scripts/sync-codex-plugin.py --check` fails on a missing promoted entry, a non-promoted entry, a stale generated file, or changed generated content.
- `.claude-plugin/plugin.json`'s `version` tracks `package.json`'s version — bump both together on release. Claude uses the plugin `version` to decide when installed users see an update.

## Update, 2026-08-05

`mattpocock-skills` was accepted into **Claude Code's official marketplace** — configured name `claude-plugins-official`, source repo `anthropics/claude-plugins-official` — which every Claude Code install has by default. `claude plugins install mattpocock-skills` is now the documented route, and the `marketplace add` → `install` path above is superseded. The install wording lives in [.agents/install-block.md](../install-block.md).

The official listing points at this repo's git URL and reads `.claude-plugin/plugin.json` directly, so it does not depend on `.claude-plugin/marketplace.json`. That file is retained only as a fallback for installing the repo directly (an unreleased commit, or a fork).

Verified 2026-08-05, on Claude Code 2.1.222, against the live listing:

- `claude plugins install mattpocock-skills` resolves with no marketplace added first, and reports `mattpocock-skills@claude-plugins-official`.
- `claude plugin details mattpocock-skills` then reports version 1.2.0 and loads the promoted skills.
- The listing's `source` is `{"source": "url", "url": "https://github.com/mattpocock/skills.git", "sha": …}` — the **sha is pinned**, so a release reaches installed users when that pin moves, not the moment we tag. At the time of writing the pin sits two commits behind `main`, which is why it lists 22 skills rather than the 24 in `plugin.json`.
- The in-session `/plugin install mattpocock-skills` was **not** exercised — `/plugin` is unavailable in headless (`claude -p`) sessions. It runs the same resolver as the CLI, and the documented example form is `/plugin install <name>@claude-plugins-official`.
