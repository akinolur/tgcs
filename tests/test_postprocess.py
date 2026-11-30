from tgcs.models import Thread
from tgcs.workflows.steps.postprocess import PostProcessStep


def _thread(thread_id: int) -> Thread:
    thread = Thread(messages=[{"id": thread_id}], thread_starter_id=thread_id)
    thread.id = thread_id
    thread.link_prefix = "https://t.me/g/"
    return thread


def _context():
    return {
        "group_name": "group",
        "peer": "channel1",
        "date": "2025-01-01",
        "threads": [_thread(1), _thread(2)],
    }


def test_short_llm_answer_returns_none_instead_of_raising():
    # when: the llm named only one of the two threads
    result = PostProcessStep().process(
        {"threads": [{"id": 1, "name": "one"}]}, _context()
    )

    # then
    assert result is None


def test_malformed_llm_answer_returns_none():
    # when
    result = PostProcessStep().process({"threads": [{"id": 1}, {"id": 2}]}, _context())

    # then
    assert result is None


def test_non_dict_llm_answer_returns_none():
    # when
    result = PostProcessStep().process("not json at all", _context())

    # then
    assert result is None


def test_complete_llm_answer_renders_the_summary():
    # given
    answer = {"threads": [{"id": 1, "name": "one"}, {"id": 2, "name": "two"}]}

    # when
    result = PostProcessStep().process(answer, _context())

    # then
    assert "one" in result and "two" in result
