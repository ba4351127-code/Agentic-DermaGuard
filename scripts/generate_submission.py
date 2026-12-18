"""Generate the independent 200-row competition submission CSV."""

import argparse
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.submission import run_submission
from backend.submission_config import CONFIDENCE_CHOICES, SubmissionConfig


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", required=True, type=Path, help="Official records.csv with image_id column")
    parser.add_argument("--images", required=True, type=Path, help="Directory containing official images")
    parser.add_argument("--output", type=Path, default=Path("health_submission.csv"))
    parser.add_argument("--summary", type=Path, default=Path("health_submission_summary.json"))
    parser.add_argument(
        "--confidence-tau",
        required=True,
        type=float,
        choices=CONFIDENCE_CHOICES,
        help="Explicit team-selected confidence threshold (0.95 is proposed, pending approval)",
    )
    parser.add_argument("--a0-mode", choices=("disabled", "log-only"), default="disabled")
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    args = parser.parse_args()

    logging.basicConfig(level=getattr(logging, args.log_level), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.output.name != "health_submission.csv":
        parser.error("--output must be named health_submission.csv")
    config = SubmissionConfig(confidence_tau=args.confidence_tau, a0_mode=args.a0_mode)
    summary = run_submission(args.records, args.images, args.output, config, summary_json=args.summary)
    print(f"Wrote {args.output} with {summary['row_count']} rows")
    print(f"Summary: {args.summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
