"""Bash expands unquoted heredocs, comments included: a `name` in one runs that program on the host."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPENER = re.compile(r"(?<!<)<<-?\s*([A-Za-z_][A-Za-z0-9_]*)\b")  # quoted delimiters do not match
UNESCAPED_BACKTICK = re.compile(r"(?<!\\)`")


def shell_scripts():
    for path in ROOT.rglob("*"):
        if ".git" in path.parts or not path.is_file():
            continue
        if path.suffix == ".sh":
            yield path
            continue
        with path.open("rb") as handle:
            first = handle.readline(128)
        if first.startswith(b"#!") and (b"bash" in first or first.rstrip().endswith(b"sh")):
            yield path


def backticks_in_unquoted_heredocs(text: str) -> list[int]:
    found: list[int] = []
    delimiter = None
    for number, line in enumerate(text.splitlines(), 1):
        if delimiter is not None:
            if line.strip() == delimiter:
                delimiter = None
            elif UNESCAPED_BACKTICK.search(line):
                found.append(number)
        elif not line.lstrip().startswith("#"):
            opener = OPENER.search(line)
            if opener:
                delimiter = opener.group(1)
    return found


class HeredocTest(unittest.TestCase):
    def test_detector_sees_backticks_only_where_bash_expands_them(self) -> None:
        self.assertEqual(backticks_in_unquoted_heredocs("cat <<EOF\n# run `x` later\nEOF\n"), [2])
        self.assertEqual(backticks_in_unquoted_heredocs("cat <<'EOF'\n`x`\nEOF\n"), [])
        self.assertEqual(backticks_in_unquoted_heredocs("cat <<EOF\n\\`x\\`\nEOF\n# `y`\n"), [])

    def test_no_script_runs_a_program_from_inside_a_heredoc(self) -> None:
        offenders = []
        for path in shell_scripts():
            text = path.read_text(encoding="utf-8", errors="replace")
            offenders += [f"{path.relative_to(ROOT)}:{n}" for n in backticks_in_unquoted_heredocs(text)]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
