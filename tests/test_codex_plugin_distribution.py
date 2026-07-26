import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = ROOT / "scripts" / "sync-codex-plugin.py"
CLAUDE_MANIFEST = ROOT / ".claude-plugin" / "plugin.json"
CODEX_PLUGIN = ROOT / "plugins" / "wenren-skills"


class CodexPluginDistributionTests(unittest.TestCase):
    def test_committed_distribution_is_in_sync(self):
        result = subprocess.run(
            [sys.executable, str(SYNC_SCRIPT), "--check"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_distribution_contains_exactly_the_declared_promoted_skills(self):
        manifest = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))
        expected = {
            Path(path).name
            for path in manifest["skills"]
        }
        actual = {
            skill_dir.name
            for skill_dir in (CODEX_PLUGIN / "skills").iterdir()
            if (skill_dir / "SKILL.md").is_file()
        }

        self.assertEqual(actual, expected)
        self.assertFalse(
            {"misc", "personal", "in-progress", "deprecated"} & actual
        )


if __name__ == "__main__":
    unittest.main()
