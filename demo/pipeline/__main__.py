"""The demo video, in one command. From the repository root: `make demo-video`."""

import argparse
import asyncio
import os
import shutil
import subprocess

from pipeline import app, voice
from pipeline.config import SCENES, script
from pipeline.edit import edit
from pipeline.record import record
from pipeline.scenes import SCENES as ACTIONS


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
        "--draft", action="store_true", help="allow a missing scene, or a weak Answer"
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
    # Before any Question is asked: slides keep time with the narration, and a voice that
    # cannot be made should stop the run early.
    lines = [line for scene in script()["scene"] for _, line in scene["say"]]
    _, audio = voice.narrator([s for line in lines for s in voice.sentences(line)])
    if "upload" in names:
        app.load_filings(account, script()["upload"]["already"])
    try:
        asyncio.run(record(names, account, audio, options.draft))
    except Exception as error:
        raise SystemExit(
            f"Recording stopped: {error}\nFix the cause, then run: make demo-video ARGS=--resume"
        ) from error


if __name__ == "__main__":
    main()
