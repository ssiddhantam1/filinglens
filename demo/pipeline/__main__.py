"""The demo video, in one command. From the repository root: `make demo-video`."""

import argparse
import asyncio
import os
import shutil
import subprocess

from pipeline import app
from pipeline.config import REPORTS, SCENES, script
from pipeline.edit import edit
from pipeline.record import record
from pipeline.scenes import SCENES as ACTIONS
from pipeline.scorecard import latest_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenes", nargs="+", choices=list(ACTIONS), help="record only these again"
    )
    parser.add_argument(
        "--resume", action="store_true", help="record only the scenes still missing"
    )
    parser.add_argument("--edit-only", action="store_true", help="record nothing; edit again")
    parser.add_argument(
        "--draft", action="store_true", help="allow a video without a finished Eval scorecard"
    )
    options = parser.parse_args()
    # A Mac that dozes off stretches a recording to hours.
    if shutil.which("caffeinate"):
        subprocess.Popen(["caffeinate", "-dim", "-w", str(os.getpid())])

    if not options.edit_only:
        _record(options)
    video = edit(options.draft)
    print(f"\nVideo: {video}\nGIF:   {video.with_suffix('.gif')}")


def _record(options: argparse.Namespace) -> None:
    app.check_running()
    report = latest_report(REPORTS)
    if report is None and not options.draft:
        raise SystemExit(
            "There is no complete Eval scorecard in backend/evals/reports yet. Finish `make eval`, "
            "or make a draft with ARGS=--draft."
        )
    if subprocess.run(["pgrep", "-f", "evals.run"], capture_output=True).returncode == 0:
        print("Note: an Eval run is using the same free model limit right now.")

    if options.scenes:
        names, account = [n for n in ACTIONS if n in options.scenes], app.saved_account()
    elif options.resume:
        names = [n for n in ACTIONS if not (SCENES / n / "scene.json").is_file()]
        account = app.saved_account()
    else:
        shutil.rmtree(SCENES, ignore_errors=True)  # only this pipeline's recordings
        names, account = list(ACTIONS), app.new_account()
    if "upload" in names:
        app.load_filings(account, script()["upload"]["already"])
    try:
        asyncio.run(record(names, account, report, options.draft))
    except Exception as error:
        raise SystemExit(
            f"Recording stopped: {error}\nFix the cause, then run: make demo-video ARGS=--resume"
        ) from error


if __name__ == "__main__":
    main()
