from typer.testing import CliRunner

import tgcs.cli
from tgcs.cli import create_app


class FakeContainer:
    def __init__(self, store) -> None:
        self.store = store
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1


def test_config_path_is_passed_to_container(tmp_path):
    # given
    config_path = tmp_path / "config.toml"
    config_path.write_text(f'data_dir = "{tmp_path / "data"}"')

    # when
    result = CliRunner().invoke(
        tgcs.cli.app, ["--config", str(config_path), "chats", "ls"]
    )

    # then: the container was built from that file, so its data dir now exists
    assert result.exit_code == 0
    assert (tmp_path / "data").is_dir()


def test_container_is_closed_after_a_command(store):
    # given
    container = FakeContainer(store)

    # when
    result = CliRunner().invoke(create_app(lambda _: container), ["chats", "ls"])

    # then
    assert result.exit_code == 0
    assert container.close_calls == 1


def test_container_is_closed_after_cli_error():
    # given
    class FailingStore:
        def chats(self):
            raise RuntimeError("command failed")

    container = FakeContainer(FailingStore())

    # when
    result = CliRunner().invoke(create_app(lambda _: container), ["chats", "ls"])

    # then
    assert result.exit_code == 1
    assert isinstance(result.exception, RuntimeError)
    assert container.close_calls == 1
