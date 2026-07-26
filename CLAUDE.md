Skills are organized into bucket folders under `skills/`:

- `engineering/` — daily code work
- `productivity/` — daily non-code workflow tools
- `misc/` — kept around but rarely used, not promoted
- `personal/` — tied to my own setup, not promoted
- `in-progress/` — drafts not yet ready to ship
- `deprecated/` — no longer used

Every skill in `engineering/` or `productivity/` (the **promoted** buckets) must have a reference in the top-level `README.md` and an entry in `.claude-plugin/plugin.json`'s `skills` array. That explicit array is the single source of truth for both native plugins. Skills in `misc/`, `personal/`, `in-progress/`, and `deprecated/` must not appear in it.

The repo is its own single-plugin marketplace for both Claude Code and Codex:

- `.claude-plugin/marketplace.json` lists `mattpocock-skills`.
- `.agents/plugins/marketplace.json` lists `wenren-skills`, whose installable package lives at `plugins/wenren-skills/`.

The Codex plugin requires a single promoted-only `skills` path, so `plugins/wenren-skills/skills/` is a committed generated distribution. Never edit it directly. Run `python3 scripts/sync-codex-plugin.py` after changing a promoted skill or `.claude-plugin/plugin.json`, and run `python3 scripts/sync-codex-plugin.py --check` before committing. The sync command validates that the Claude manifest names every skill in the promoted buckets and no skill outside them. It also normalizes `disable-model-invocation` to `false` in the generated `SKILL.md` files because the Codex plugin contract rejects `true`; `agents/openai.yaml` remains copied unchanged and continues to control implicit invocation.

When bumping the Claude release version, keep `.claude-plugin/plugin.json`'s `version` in sync with `package.json`'s — Claude uses the plugin `version` to decide when installed users see an update. Codex uses its own semver in `plugins/wenren-skills/.codex-plugin/plugin.json`; during local iteration, update its cachebuster with the `plugin-creator` helper instead of manually editing Marketplace configuration.

Run `claude plugin validate . --strict` after touching either Claude manifest. Run the `plugin-creator` validator after touching the Codex manifest:

```bash
python3 /Users/one/.codex/skills/.system/plugin-creator/scripts/validate_plugin.py plugins/wenren-skills
```

The distribution decision and invariants are recorded in [.agents/adr/0002-ship-as-a-claude-code-plugin.md](./.agents/adr/0002-ship-as-a-claude-code-plugin.md).

Each skill entry in the top-level `README.md` must link the skill name to its `SKILL.md`.

Each bucket folder has a `README.md` that lists every skill in the bucket with a one-line description, with the skill name linked to its `SKILL.md`. The promoted buckets' `README.md`s and the top-level `README.md` group entries into **User-invoked** and **Model-invoked**; non-promoted bucket `README.md`s (`misc/`, `personal/`) use a flat list.

Skills in `engineering/` and `productivity/` also have a human-facing docs page at `docs/<bucket>/<skill-name>.md` (the docs tree mirrors those two bucket folders under `skills/`). The published URL is `https://aihero.dev/skills-<skill-name>` regardless of bucket — the docs path is repo organisation only. When you add, rename, or change the behaviour of a skill in `engineering/` or `productivity/`, create or re-sync its docs page following [.agents/writing-docs.md](./.agents/writing-docs.md). Skills in the non-promoted buckets (`misc/`, `personal/`, `in-progress/`, `deprecated/`) get **no** docs page.

Every `SKILL.md` is either user-invoked (`disable-model-invocation: true` plus `policy.allow_implicit_invocation: false` in `agents/openai.yaml`, reachable only by the human) or model-invoked (model- or user-reachable). See [.agents/invocation.md](./.agents/invocation.md).

[`ask-matt`](./skills/engineering/ask-matt/SKILL.md) is the router that maps every user-reachable skill and how they relate. The same trigger that re-syncs a docs page applies to it: whenever you add, rename, remove, or change how a user-reachable skill fits the flows, re-read `ask-matt`'s `SKILL.md` and update it so the map stays accurate — a new skill it never mentions, or a stale one it still routes to, is a router that lies.

To (re)link every skill into the local harness skill directories (`~/.claude/skills`, `~/.agents/skills`), run `scripts/link-skills.sh`. Each entry is a symlink into this repo, so a `git pull` keeps installed skills current; re-run the script after adding, removing, or renaming a skill.
