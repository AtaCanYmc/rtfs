"""Coverage-guided fuzzing: libFuzzer drives the Hypothesis tests of ``test_parser_fuzz``.

Usage: python tests/fuzz/atheris_fuzz.py <format> [libFuzzer options or a crash file]
Atheris publishes Linux x86_64 wheels only, so this runs in ``.github/workflows/fuzz.yml``.
"""

from __future__ import annotations

import sys

import atheris

with atheris.instrument_imports(include=["rtfs"]):
    import test_parser_fuzz


def main() -> None:
    target = getattr(test_parser_fuzz, f"test_{sys.argv.pop(1)}")
    atheris.Setup(sys.argv, target.hypothesis.fuzz_one_input)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
