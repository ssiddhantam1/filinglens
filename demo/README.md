# Demo video

One command records the running app, narrates it, and edits a 1440p video of just under two minutes,
with captions, plus a 10-second GIF. Nothing is recorded or edited by hand.

It plays: the problem, the front page, uploading a Filing and its Chunks, a Filing Question, an SEC
Question, a web Question, Traces, an animated "how it works", and a close.

## Run

Needs a Mac with Google Chrome, [uv](https://docs.astral.sh/uv/) and FilingLens running with Provider keys
and the SEC data (`make up`). ffmpeg comes with the Python packages.

```bash
make demo-video
```

The result is `demo/build/filinglens-demo.mp4`; the GIF goes beside it and to `docs/demo.gif`.

A render stops rather than keep a weak take. To make one anyway, which writes
`filinglens-demo-draft.mp4` and leaves out any scene not recorded:

```bash
make demo-video ARGS=--draft
```

| `ARGS`                | What happens                                                           |
| --------------------- | ---------------------------------------------------------------------- |
| none                  | A new demo account, every scene recorded afresh, then edited           |
| `--resume`            | Records only the scenes still missing, after a run that stopped        |
| `--scenes filing web` | Records those scenes again with the same account, then edits           |
| `--edit-only`         | Edits again from the recordings, asking nothing (new voice or wording) |
| `--draft`             | Allows a weak take or a missing scene; combines with the others        |

## Free limits

A full render asks three Questions of the real Providers (a Filing one, an SEC one and a web one),
about as much as a few Eval questions. If the free limit is used up, recording stops and says so;
run `--resume` later. Each Answer is checked before it is kept (the expected figure or name, a
verified figure, the SQL source, the web step), so a weak Answer stops the run.

Recording a Question again on the same account within a day may reuse the saved Answer, which shows
almost no live steps. For fresh ones, do a full render.

## Voice

With `GOOGLE_TTS_API_KEY` in the repository's `.env`, Google's Chirp 3 HD voice narrates. Without
it, Microsoft Edge's online voice is used (the narration text is sent to Microsoft), and the Mac's
`say` if that fails. `DEMO_VOICE=google|edge|say` and `DEMO_VOICE_NAME` choose another. Each
sentence's audio is kept in `demo/build/voice`, so it is made once.

To get a Google key (free for the first million characters a month; the script uses about 1,500):

1. Open <https://console.cloud.google.com/projectcreate> and create a project.
2. Add a billing account to it at <https://console.cloud.google.com/billing>.
3. Enable the API at <https://console.cloud.google.com/apis/library/texttospeech.googleapis.com>.
4. At <https://console.cloud.google.com/apis/credentials>, choose **Create credentials**, **API
   key**, and restrict the key to the Cloud Text-to-Speech API.
5. Add `GOOGLE_TTS_API_KEY=` followed by the key to `.env`. Never commit it or paste it elsewhere.
6. Run `make demo-video ARGS=--edit-only` to hear it on recordings you already have.

## Changing it

- `script.toml`: the Questions, the narration, the mark each line starts at, and the playback
  speed. This is the shot list.
- `pipeline/scenes.py`: what happens on screen, including zooms and highlights.
- `slides/`: the animated problem, how-it-works and closing slides, which keep time with the
  narration. Update `how.html` when the agent or its services change.

The editor speeds up the wait for each Answer, holds the picture when narration runs longer than the
action, and never slows anything down.

The demo uses its own accounts (`demo-…@filinglens.test`, shown as `analyst@filinglens.test`), kept
in the app after the render; nothing is deleted. Tests: `cd demo && uv run pytest`.
