#!/usr/bin/env python3
"""Materialize the promoted Claude skill set for the Codex plugin."""

import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CLAUDE_MANIFEST = ROOT / ".claude-plugin" / "plugin.json"
CODEX_SKILLS = ROOT / "plugins" / "wenren-skills" / "skills"
PROMOTED_BUCKETS = ("engineering", "productivity")


def adapt_skill_for_codex(skill_root: Path) -> None:
    skill_md = skill_root / "SKILL.md"
    contents = skill_md.read_text(encoding="utf-8")
    frontmatter_end = contents.find("\n---", 4)
    if not contents.startswith("---\n") or frontmatter_end == -1:
        raise ValueError(f"{skill_md} must contain YAML frontmatter")

    frontmatter = contents[:frontmatter_end]
    adapted = frontmatter.replace(
        "\ndisable-model-invocation: true",
        "\ndisable-model-invocation: false",
    )
    if adapted != frontmatter:
        skill_md.write_text(
            adapted + contents[frontmatter_end:],
            encoding="utf-8",
        )


def load_promoted_skill_paths() -> list[Path]:
    manifest = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))
    entries = manifest.get("skills")
    if not isinstance(entries, list) or not all(
        isinstance(entry, str) for entry in entries
    ):
        raise ValueError(f"{CLAUDE_MANIFEST} must contain a string array at skills")

    paths = [Path(entry.removeprefix("./")) for entry in entries]
    invalid = [
        path
        for path in paths
        if len(path.parts) < 3
        or path.parts[0] != "skills"
        or path.parts[1] not in PROMOTED_BUCKETS
    ]
    if invalid:
        raise ValueError(
            "Claude manifest contains non-promoted skill paths: "
            + ", ".join(path.as_posix() for path in invalid)
        )
    if len(paths) != len(set(paths)):
        raise ValueError("Claude manifest contains duplicate skill paths")

    discovered = {
        skill_md.parent.relative_to(ROOT)
        for bucket in PROMOTED_BUCKETS
        for skill_md in (ROOT / "skills" / bucket).glob("*/SKILL.md")
    }
    declared = set(paths)
    if declared != discovered:
        missing = sorted(discovered - declared)
        extra = sorted(declared - discovered)
        details = []
        if missing:
            details.append(
                "missing from Claude manifest: "
                + ", ".join(path.as_posix() for path in missing)
            )
        if extra:
            details.append(
                "missing from promoted buckets: "
                + ", ".join(path.as_posix() for path in extra)
            )
        raise ValueError("; ".join(details))

    return paths


def snapshot(directory: Path) -> dict[Path, bytes]:
    if not directory.exists():
        return {}
    symlinks = [path for path in directory.rglob("*") if path.is_symlink()]
    if symlinks:
        raise ValueError(
            f"{directory} contains symlinks: "
            + ", ".join(path.relative_to(directory).as_posix() for path in symlinks)
        )
    return {
        path.relative_to(directory): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


def describe_drift(expected: Path, actual: Path) -> list[str]:
    expected_files = snapshot(expected)
    actual_files = snapshot(actual)
    expected_paths = set(expected_files)
    actual_paths = set(actual_files)
    messages = [
        *(f"missing: {path.as_posix()}" for path in sorted(expected_paths - actual_paths)),
        *(f"stale: {path.as_posix()}" for path in sorted(actual_paths - expected_paths)),
        *(
            f"changed: {path.as_posix()}"
            for path in sorted(expected_paths & actual_paths)
            if expected_files[path] != actual_files[path]
        ),
    ]
    return messages


def build_distribution(destination: Path) -> None:
    skill_names: set[str] = set()
    for source_path in load_promoted_skill_paths():
        source = ROOT / source_path
        skill_name = source_path.name
        if skill_name in skill_names:
            raise ValueError(f"promoted skills contain duplicate name: {skill_name}")
        skill_names.add(skill_name)
        target = destination / skill_name
        shutil.copytree(source, target)
        adapt_skill_for_codex(target)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync promoted skills into the Codex plugin distribution."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail when the committed distribution is out of sync",
    )
    args = parser.parse_args()

    CODEX_SKILLS.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(
            prefix=".codex-skills-", dir=CODEX_SKILLS.parent
        ) as temp_dir:
            expected = Path(temp_dir) / "skills"
            build_distribution(expected)
            drift = describe_drift(expected, CODEX_SKILLS)
            if args.check:
                if drift:
                    print("Codex plugin skills are out of sync:", file=sys.stderr)
                    for message in drift:
                        print(f"- {message}", file=sys.stderr)
                    return 1
                print("Codex plugin skills are in sync.")
                return 0

            if CODEX_SKILLS.exists():
                shutil.rmtree(CODEX_SKILLS)
            expected.replace(CODEX_SKILLS)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"Synced {len(load_promoted_skill_paths())} promoted skills.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
