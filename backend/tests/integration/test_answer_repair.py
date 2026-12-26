import pytest


@pytest.mark.parametrize("answer", ["-3 + 5 = 2", "Solve x + 2 + 3 = 10, so x = 5."])
async def test_a_correct_stem_answer_is_never_sent_for_repair(chat_app, answer) -> None:
    app = chat_app()
    app.gateway.answers = [[answer], ["A worse answer: 3 + 5 = 8"]]

    events = await app.send("Work it out.", mode="stem")

    assert len(app.gateway.stream_calls) == 1
    assert not any(event["type"] == "replace" for event in events)
    assert events[-1]["data"]["message"] == answer


async def test_a_wrong_calculation_is_replaced_by_a_checked_correction(chat_app) -> None:
    app = chat_app()
    app.gateway.answers = [["W = 6 x 7 = 40 J"], ["W = 6 x 7 = 42 J"]]

    events = await app.send("Compute the work.", mode="stem")

    assert events[-1]["data"]["message"] == "W = 6 x 7 = 42 J"
    request = app.gateway.stream_calls[1][1][-1]["content"]
    assert "computed 42" in request and "code" not in request


@pytest.mark.parametrize(
    ("mode", "broken", "rewrite"),
    [
        ("coding", "```python\ndef f(:\n```", "Sorry, here is a description instead."),
        ("stem", "W = 6 x 7 = 40 J", "The work is some number of joules."),
    ],
)
async def test_a_rewrite_that_drops_the_checked_content_does_not_replace_the_answer(
    chat_app, mode, broken, rewrite
) -> None:
    app = chat_app()
    app.gateway.answers = [[broken], [rewrite]]

    events = await app.send("Please do it.", mode=mode)

    assert not any(event["type"] == "replace" for event in events)
    assert events[-1]["data"]["message"] == broken
    assert events[-1]["data"]["validation"]["status"] == "invalid"
