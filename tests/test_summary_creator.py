import pytest

from tgcs.paths import FilePathManager
from tgcs.summary_creator import SummaryCreator
from tgcs.workflows.pipelines import thread_workflow


class FakeWorkflow:
    """Returns a summary built from the messages; records every run."""

    def __init__(self, result="summary"):
        self.result = result
        self.context = {}
        self.runs = []

    def run(self, messages):
        self.runs.append((self.context["date"], [m["id"] for m in messages]))
        return self.result


@pytest.fixture
def chat(store, chat_factory, message_factory):
    chat = chat_factory(username="alpha")
    store.save_messages(
        chat.peer,
        [
            message_factory(1, "2025-01-01T10:00:00+00:00"),
            message_factory(2, "2025-01-02T10:00:00+00:00"),
            message_factory(3, "2025-01-03T10:00:00+00:00"),
        ],
    )
    return chat


def test_each_complete_day_is_summarized_once(store, chat):
    # given
    workflow = FakeWorkflow()

    # when
    SummaryCreator(store, workflow).process_unprocessed_dates(chat)
    SummaryCreator(store, workflow).process_unprocessed_dates(chat)

    # then
    assert workflow.runs == [("2025-01-01", [1]), ("2025-01-02", [2])]
    assert store.summary(chat.peer, "2025-01-02") == "summary"
    assert workflow.context["group_name"] == "alpha"


def test_an_empty_result_keeps_the_day_pending(store, chat):
    # when
    SummaryCreator(store, FakeWorkflow(result=None)).process_unprocessed_dates(chat)

    # then
    assert store.unsummarized_days(chat.peer) == ["2025-01-01", "2025-01-02"]


def test_limit_takes_the_oldest_days(store, chat):
    # given
    workflow = FakeWorkflow()

    # when
    SummaryCreator(store, workflow).process_unprocessed_dates(chat, n=1)

    # then
    assert [day for day, _ in workflow.runs] == ["2025-01-01"]


def test_the_real_workflow_saves_a_summary(
    tmp_path, store, chat_factory, message_factory, llm
):
    # given
    chat = chat_factory(username="alpha")
    store.save_messages(
        chat.peer,
        [
            message_factory(n, f"2025-01-01T10:0{n}:00+00:00", reply_to=n - 1 or None)
            for n in (1, 2, 3, 4)
        ]
        + [message_factory(5, "2025-01-02T10:00:00+00:00")],
    )
    paths = FilePathManager(
        base_path=str(tmp_path / "data"), chats_config_dir=str(tmp_path / "chats")
    )
    (tmp_path / "chats").mkdir()
    (tmp_path / "chats" / "channel1.md").write_text("SPECIAL RULE")
    workflow = thread_workflow(paths, "model", llm, None)

    # when
    SummaryCreator(store, workflow).process_unprocessed_dates(chat)

    # then
    summary = store.summary(chat.peer, "2025-01-01")
    assert "#alpha" in summary
    assert "Greetings ([4](https://t.me/c/1/1/))" in summary
    assert "SPECIAL RULE" in llm.calls[0]
