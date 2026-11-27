"""Joins the recorded scenes into the video: narration, captions, sped-up waits, and the GIF."""

import json
import shutil
import subprocess
import wave
from bisect import bisect_right
from pathlib import Path

import imageio_ffmpeg

from pipeline import captions, voice
from pipeline.config import BUILD, FPS, PICTURE, REPO, REPORTS, SCENES, VIDEO, script
from pipeline.scorecard import Report, narrate
from pipeline.timeline import plan_scene, source_time

GAP = 0.25  # between the sentences of one narration


def edit(draft: bool) -> Path:
    plan = script()
    scenes = []
    for scene in plan["scene"]:
        recorded = SCENES / scene["id"] / "scene.json"
        if not recorded.is_file():
            if draft:
                print(f"  {scene['id']} is not recorded, so the draft leaves it out")
                continue
            raise SystemExit(f"Scene '{scene['id']}' is not recorded. Run with --resume.")
        data = json.loads(recorded.read_text())
        if not draft and (passed := data["notes"].get("passed_over")):
            raise SystemExit(
                f"Scene '{scene['id']}' was recorded for a draft ({passed}) Record it again."
            )
        lines = scene["say"]
        if scene["id"] == "scorecard":
            if name := data["notes"].get("report"):
                page = REPORTS / name
                report = Report(page, json.loads(page.with_suffix(".json").read_text()))
                lines = [[mark, narrate(line, report)] for mark, line in lines]
            elif draft:
                lines = scene["draft_say"]
            else:
                raise SystemExit("The scorecard scene has no real scorecard. Record it again.")
        scenes.append((scene["id"], data, lines))

    spoken = [s for _, _, lines in scenes for _, line in lines for s in _sentences(line)]
    engine, audio = voice.narrator(spoken)
    print(f"Narration voice: {engine}")

    clock, cues, sounds, pictures = 0.0, [], [], []
    spans: dict[str, tuple[float, float]] = {}
    for name, data, lines in scenes:
        said = [_sentences(line) for _, line in lines]
        beats = [
            (mark, sum(_seconds(audio[s]) for s in group) + GAP * (len(group) - 1))
            for (mark, _), group in zip(lines, said, strict=True)
        ]
        fitted = plan_scene(data["duration"], data["marks"], data["waits"], beats)
        for starts, group in zip(fitted.speech, said, strict=True):
            at = clock + starts + 0.1
            for sentence in group:
                length = _seconds(audio[sentence])
                sounds.append((at, audio[sentence]))
                cues += captions.cues(sentence, at, length)
                at += length + GAP
        first, last = round(clock * FPS), round((clock + fitted.duration) * FPS)
        times = [t for t, _ in data["frames"]]
        for number in range(first, last):
            when = source_time(fitted.pieces, (number - first) / FPS)
            index = max(0, bisect_right(times, when) - 1)
            pictures.append(SCENES / name / data["frames"][index][1])
        print(f"  {name:<13}{fitted.duration:6.1f} s")
        spans[name] = (clock, fitted.duration)
        clock += fitted.duration
    print(f"  {'total':<13}{clock:6.1f} s")

    narration = BUILD / "narration.wav"
    _write_audio(narration, sounds, clock)
    (BUILD / "captions.ass").write_text(captions.ass(cues, *VIDEO))
    video = BUILD / ("filinglens-demo-draft.mp4" if draft else "filinglens-demo.mp4")
    _encode(pictures, video)
    gif = video.with_suffix(".gif")
    _gif(video, gif, spans[plan["gif"]["scene"]], plan["gif"]["seconds"])
    if not draft:
        shutil.copyfile(gif, REPO / "docs" / "demo.gif")  # for the README
    return video


def _sentences(line: str) -> list[str]:
    parts = line.replace("? ", "?\n").replace(". ", ".\n").split("\n")
    return [part.strip() for part in parts if part.strip()]


def _seconds(samples: bytes) -> float:
    return len(samples) / 2 / voice.RATE


def _write_audio(path: Path, sounds: list[tuple[float, bytes]], seconds: float) -> None:
    track = bytearray(round(seconds * voice.RATE) * 2)
    for at, samples in sounds:
        start = round(at * voice.RATE) * 2
        end = min(len(track), start + len(samples))
        track[start:end] = samples[: end - start]
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(voice.RATE)
        file.writeframes(track)


def _encode(pictures: list[Path], video: Path) -> None:
    width, height = PICTURE
    filters = (
        f"scale={width}:{height}:in_range=full:out_range=tv,format=yuv420p,"
        f"pad={VIDEO[0]}:{VIDEO[1]}:0:0:color=0x0b1220,ass=captions.ass"
    )
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y",
        "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
        "-i", "narration.wav",
        "-vf", filters, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(voice.RATE),
        "-movflags", "+faststart", "-shortest", video.name,
    ]  # fmt: skip
    # Run inside the build folder, so the filter needs no path (this one has a space in it).
    with subprocess.Popen(command, stdin=subprocess.PIPE, cwd=BUILD) as ffmpeg:
        held, content = None, b""
        for picture in pictures:
            if picture != held:
                held, content = picture, picture.read_bytes()
            ffmpeg.stdin.write(content)
        ffmpeg.stdin.close()
    if ffmpeg.returncode:
        raise SystemExit("ffmpeg could not write the video.")


def _gif(video: Path, gif: Path, span: tuple[float, float], seconds: float) -> None:
    """A short silent loop of the end of one scene, for the README."""
    start = span[0] + max(0.0, span[1] - seconds)
    filters = (
        f"crop={PICTURE[0]}:{PICTURE[1]}:0:0,fps=10,scale=960:-1:flags=lanczos,split[a][b];"
        "[a]palettegen=max_colors=160:stats_mode=diff[p];"
        "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    )
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-ss", str(start),
         "-t", str(seconds), "-i", str(video), "-vf", filters, str(gif)],
        check=True,
    )  # fmt: skip
