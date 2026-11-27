import pytest

from pipeline.timeline import plan_scene, source_time


def test_the_picture_holds_until_the_narration_ends():
    plan = plan_scene(4.0, {}, [], [("start", 6.0)], tail=0.5)

    assert plan.duration == pytest.approx(6.5)
    assert source_time(plan.pieces, 3.0) == pytest.approx(3.0)
    assert source_time(plan.pieces, 6.0) == pytest.approx(4.0)


def test_a_long_wait_for_a_reply_is_sped_up():
    # 2 s of typing, 40 s waiting, 2 s reading the reply.
    plan = plan_scene(44.0, {}, [(2.0, 42.0)], [("start", 1.0)], tail=0.5, wait_floor=3.0)

    assert plan.duration == pytest.approx(7.0)
    assert source_time(plan.pieces, 3.5) == pytest.approx(22.0)  # halfway through the wait


def test_a_wait_lasts_as_long_as_the_narration_over_it_needs():
    plan = plan_scene(44.0, {}, [(2.0, 42.0)], [("start", 14.0)], tail=0.0)

    assert plan.duration == pytest.approx(14.0)


def test_a_short_wait_is_never_slowed_down():
    plan = plan_scene(5.0, {}, [(1.0, 2.0)], [("start", 8.0)], tail=0.0)

    assert source_time(plan.pieces, 5.0) == pytest.approx(5.0)
    assert plan.duration == pytest.approx(8.0)


def test_each_narration_starts_when_its_moment_appears():
    plan = plan_scene(10.0, {"answer": 3.0}, [], [("start", 5.0), ("answer", 2.0)], tail=0.5)

    # The first narration outlasts the first 3 s, so the answer appears after it.
    assert plan.speech == pytest.approx([0.0, 5.5])
    assert source_time(plan.pieces, 5.5) == pytest.approx(3.0)
    assert plan.duration == pytest.approx(5.5 + 7.0)


def test_video_before_the_first_narration_plays_silently():
    plan = plan_scene(6.0, {"asked": 2.0}, [], [("asked", 1.0)])

    assert plan.speech == pytest.approx([2.0])


def test_a_missing_mark_is_named():
    with pytest.raises(ValueError, match="citation"):
        plan_scene(6.0, {}, [], [("citation", 1.0)])


def test_marks_out_of_order_are_refused():
    with pytest.raises(ValueError, match="order"):
        plan_scene(6.0, {"a": 4.0, "b": 2.0}, [], [("a", 1.0), ("b", 1.0)])
