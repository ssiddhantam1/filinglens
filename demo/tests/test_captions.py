from pipeline.captions import Cue, ass, cues, split


def test_a_short_sentence_is_one_caption():
    assert split("Every run is traced.") == ["Every run is traced."]


def test_a_long_sentence_breaks_at_a_comma_where_it_can():
    text = (
        "The agent works in the open: it picks where to look, searches, grades the evidence, "
        "writes, and checks."
    )

    pieces = split(text, limit=60)

    assert " ".join(pieces) == text
    assert all(len(piece) <= 60 for piece in pieces)
    assert pieces[0].endswith((",", ":"))


def test_caption_time_follows_the_length_of_each_piece():
    made = cues("aaaaaaaaa, bbb", start=1.0, seconds=2.6, limit=10)

    assert [cue.text for cue in made] == ["aaaaaaaaa,", "bbb"]
    assert (made[0].start, made[-1].end) == (1.0, 3.6)
    assert made[0].end == made[1].start == 3.0  # 10 of the 13 characters


def test_the_subtitle_file_times_each_caption():
    written = ass([Cue(61.5, 63.0, "Hello {there}")], width=2560, height=1440)

    assert "Dialogue: 0,0:01:01.50,0:01:03.00," in written
    assert written.rstrip().endswith("Hello (there)")
