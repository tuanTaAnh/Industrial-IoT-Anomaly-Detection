"""Run the offline SKAB RAG and LLM explanation benchmark."""

import argparse
import sys
from pathlib import Path

EXPLAINER_SRC = Path(__file__).resolve().parents[2] / "llm-explainer" / "src"
sys.path.insert(0, str(EXPLAINER_SRC))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    rag_run = commands.add_parser("rag-run", help="Run the RAG and LLM benchmark.")
    rag_run.add_argument("--split", default="test", choices=["smoke", "test"])
    rag_run.add_argument("--workbook", type=Path)
    rag_run.add_argument("--inputs", type=Path)
    rag_review = commands.add_parser("rag-review", help="Validate manual review and update the summary.")
    rag_review.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    from rag_evaluation import WORKBOOK, review_run, run_evaluation

    if args.command == "rag-run":
        workbook = args.workbook or WORKBOOK
        run_evaluation(workbook, args.inputs or workbook.with_name("benchmark_inputs.jsonl"), args.split)
    else:
        review_run(args.run_dir)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, ValueError) as error:
        raise SystemExit(f"Benchmark error: {error}") from error
