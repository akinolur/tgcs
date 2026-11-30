from types import SimpleNamespace

import pytest
from typer.testing import CliRunner, Result

from tgcs.cli import create_app
from tgcs.paths import FilePathManager
from tgcs.store import Store


class FakeContainer:
    def __init__(
        self, store: Store, tmp_path, llm_client=None, bot_client=None
    ) -> None:
        self.store = store
        self.path_manager = FilePathManager(
            base_path=str(tmp_path / "data"),
            prompt_dir=str(tmp_path / "prompts"),
            chats_config_dir=str(tmp_path / "chats"),
        )
        self.cfg = SimpleNamespace(
            llm_model="model",
            summary_template_path=None,
            tg_users=["111"],
            previous_days=0,
            group_folder="tgcs",
        )
        self.config_path = "config.toml"
        self.user_client = None
        self._llm_client = llm_client
        self._bot_client = bot_client
        self.requested = []

    @property
    def llm_client(self):
        self.requested.append("llm")
        return self._llm_client

    @property
    def bot_client(self):
        self.requested.append("bot")
        return self._bot_client

    def close(self) -> None:
        pass


class Cli:
    def __init__(self, container: FakeContainer) -> None:
        self.container = container

    def __call__(self, args: list[str]) -> Result:
        return CliRunner().invoke(create_app(self._container), args)

    def _container(self, _config_path) -> FakeContainer:
        return self.container


@pytest.fixture
def container(store: Store, tmp_path, llm, tg_client) -> FakeContainer:
    """Container with `store` and fake LLM and Telegram bot clients."""
    return FakeContainer(store, tmp_path, llm, tg_client)


@pytest.fixture
def cli(container: FakeContainer) -> Cli:
    """Runs a tgcs command with `container`."""
    return Cli(container)
