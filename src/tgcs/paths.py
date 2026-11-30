import os
from pathlib import Path

DB_FILENAME = "tgcs.db"


class FilePathManager:
    def __init__(
        self,
        base_path: str = "data",
        prompt_dir: str = "prompts",
        chats_config_dir: str = "chats",
    ):
        self.base_path = base_path
        os.makedirs(base_path, mode=0o700, exist_ok=True)
        self.prompt_dir = prompt_dir
        self.chats_config_dir = chats_config_dir

    def db_path(self) -> str:
        return os.path.join(self.base_path, DB_FILENAME)

    def additional_requirements_path(self, peer: str) -> str:
        return os.path.join(self.chats_config_dir, f"{peer}.md")

    def prompt_path(self, prompt_name: str) -> str:
        user_path = Path(self.prompt_dir) / prompt_name
        if user_path.exists():
            return str(user_path)
        return str(Path(__file__).parent / "prompts" / prompt_name)

    def bot_session_path(self) -> str:
        return os.path.join(self.base_path, "bot")

    def user_session_path(self) -> str:
        return os.path.join(self.base_path, "user")
