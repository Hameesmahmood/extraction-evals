"""The command line: generate the documents, run the models over them, report the scores.

    python -m extraction_evals generate          # write data/dev and data/test from fixed seeds
    python -m extraction_evals run --offline     # extract every document, from cached responses only
    python -m extraction_evals report --offline  # score the runs and write results/

Each command is built during the week; until then it says which day it lands.
"""

import argparse

COMMANDS = {
    "generate": ("Write the synthetic invoices and their true values from fixed seeds.", "Tuesday"),
    "run": (
        "Extract every document with each model and prompt, via the cache and rate limiter.",
        "Wednesday",
    ),
    "report": ("Score the runs against the true values and write the results table.", "Thursday"),
}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="extraction_evals", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True)
    for name, (help_text, _) in COMMANDS.items():
        command = commands.add_parser(name, help=help_text, description=help_text)
        if name in ("run", "report"):
            command.add_argument(
                "--offline", action="store_true", help="cached responses only; fail on a miss"
            )
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    _, day = COMMANDS[args.command]
    print(f"'{args.command}' isn't built yet; it lands on {day} (see docs/IMPLEMENTATION_PLAN.md).")
    return 2
