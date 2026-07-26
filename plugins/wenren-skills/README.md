# Wenren Skills Codex Plugin

This directory is the installable Codex plugin package.

`skills/` is generated from the explicit promoted-skill list in
`../../.claude-plugin/plugin.json`. The generator also normalizes
`disable-model-invocation` for the Codex plugin contract; user-only invocation
continues to be enforced by each skill's `agents/openai.yaml`. Do not edit
generated skill files here.
After changing a promoted source skill or the Claude manifest, run:

```bash
python3 scripts/sync-codex-plugin.py
python3 scripts/sync-codex-plugin.py --check
```
