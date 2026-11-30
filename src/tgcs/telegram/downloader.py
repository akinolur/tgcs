import logging
import os
from datetime import timedelta
from typing import TYPE_CHECKING, assert_never

from telethon import functions
from telethon.tl import types

from tgcs.dates import today
from tgcs.store import Chat, ChatInfo, PeerKind, message_day, peer_kind

if TYPE_CHECKING:
    from telethon.sync import TelegramClient
    from telethon.tl.custom.message import Message

    from tgcs.paths import FilePathManager
    from tgcs.store import Store

logger = logging.getLogger(__name__)


class FolderNotFoundError(Exception):
    """The configured telegram folder does not exist."""


def _extract_reactions(message: "Message") -> dict[str, int]:
    if message.reactions is None:
        return {}
    result = {}
    for rc in message.reactions.results:
        if isinstance(rc.reaction, types.ReactionEmoji):
            result[rc.reaction.emoticon] = rc.count
    return result


def _format_from_id(message: "Message") -> str | None:
    """Format the sender as the export does: "user123" / "channel123" / "chat123"."""
    peer = message.from_id
    if isinstance(peer, types.PeerUser):
        return f"user{peer.user_id}"
    if isinstance(peer, types.PeerChannel):
        return f"channel{peer.channel_id}"
    if isinstance(peer, types.PeerChat):
        return f"chat{peer.chat_id}"
    # anonymous admins and channel posts have no from_id; sender_id then holds
    # the channel the message was posted as
    if message.sender_id is None:
        return None
    if (
        isinstance(message.peer_id, types.PeerUser)
        and message.peer_id.user_id == message.sender_id
    ):
        return f"user{message.sender_id}"
    return f"channel{message.sender_id}"


def input_peer(chat: Chat):
    if chat.kind is PeerKind.USER:
        return types.InputPeerUser(chat.tg_id, chat.access_hash or 0)
    elif chat.kind is PeerKind.CHAT:
        return types.InputPeerChat(chat.tg_id)
    elif chat.kind is PeerKind.CHANNEL:
        return types.InputPeerChannel(chat.tg_id, chat.access_hash or 0)
    else:
        assert_never(chat.kind)


def _local_reply_id(message: "Message") -> int | None:
    reply_peer = getattr(message.reply_to, "reply_to_peer_id", None)
    if reply_peer is not None and reply_peer != message.peer_id:
        return None
    return message.reply_to_msg_id


def _peer_key(peer) -> tuple[str, int | None]:
    for field in ("user_id", "chat_id", "channel_id"):
        peer_id = getattr(peer, field, None)
        if peer_id is not None:
            return field, peer_id
    return type(peer).__name__, None


class TelegramChatHistoryDownloader:
    def __init__(
        self,
        client: "TelegramClient",
        store: "Store",
        path_manager: "FilePathManager",
        download_limit=1000,
    ):
        self._client = client
        self._store = store
        self._path_manager = path_manager
        self._download_limit = download_limit

    def _prepare_message(self, message):
        # field names follow the telegram desktop export format
        # (core.telegram.org/import-export); "reactions" is our own extension,
        # the export format has no place for it
        return {
            "id": message.id,
            "type": "message",
            "date": message.date.isoformat(),
            # not the export's "from": that holds a display name, this is the
            # @username, so it gets its own name
            "from_username": message.sender.username if message.sender else None,
            "from_id": _format_from_id(message),
            "text": message.message,
            "reply_to_message_id": _local_reply_id(message),
            "reactions": _extract_reactions(message),
        }

    def get_entity_safely(self, id):
        client = self._client
        try:
            # first, try to get it as a channel
            return client(functions.channels.GetChannelsRequest([id])).chats[0]
        except ValueError:
            try:
                # if not a channel, try as a chat
                return client(functions.messages.GetChatsRequest(id=[id])).chats[0]
            except ValueError:
                # except (ValueError, ChatsIdInvalidError):
                try:
                    # if not a chat, try as a user
                    return client(functions.users.GetUsersRequest([id])).users[0]
                except ValueError:
                    # if all fails, try one last time with get_entity
                    return client.get_entity(id)

    def _display_title(self, entity):
        title = getattr(entity, "title", None)
        if title is not None:
            return title
        # types.User has no .title
        return f"{entity.first_name} {entity.last_name or ''}".strip()

    def _get_entity(self, peer):
        entity = self._client.get_entity(peer)
        if getattr(entity, "access_hash", 0) is None:
            entity.access_hash = getattr(peer, "access_hash", None)
        return entity

    def _chat_info(self, entity) -> ChatInfo:
        access_hash = getattr(entity, "access_hash", None)
        return ChatInfo(
            kind=peer_kind(type(entity).__name__),
            tg_id=entity.id,
            access_hash=access_hash,
            title=self._display_title(entity),
            username=getattr(entity, "username", None),
            link_prefix=self.get_message_link_prefix(entity),
        )

    def download_chat_history(
        self, chat: Chat, previous_days=0, start_from_yesterday=True
    ) -> int:
        started_on = today()
        entity = self._get_entity(input_peer(chat))
        info = self._chat_info(entity)
        self._store.save_chat(info, enable_downloading=False)
        peer = info.peer

        offset_date = started_on - timedelta(days=previous_days)
        if start_from_yesterday:
            offset_date = offset_date - timedelta(days=1)
        first_date, last_message_id = self._store.first_date_and_last_id(peer)
        iter_messages_params = {
            "entity": entity,
            "limit": self._download_limit,
            "offset_date": offset_date,
            "reverse": True,
        }
        ignore_min_id = first_date and message_day(first_date) > offset_date.isoformat()
        if last_message_id and not ignore_min_id:
            iter_messages_params["min_id"] = last_message_id

        messages = []
        while True:
            fetched_messages = list(self._client.iter_messages(**iter_messages_params))
            if not fetched_messages:
                break
            messages.extend(self._prepare_message(m) for m in fetched_messages)
            logger.debug(f"accumulated messages: {len(messages)}")
            iter_messages_params["offset_id"] = fetched_messages[-1].id
            if len(fetched_messages) < self._download_limit:
                break

        return self._store.save_messages(peer, messages)

    def download_chat_metadata(self, folder_name: str) -> dict[str, bool]:
        chat_peers = self.get_chat_peers_from_folder(folder_name)
        infos = [self._chat_info(self._get_entity(peer)) for peer in chat_peers]
        if not infos:
            logger.warning(
                f"Telegram folder {folder_name!r} is empty, "
                "leaving downloading flags untouched."
            )
            return {}
        saved = {}
        with self._store.transaction():
            for info in infos:
                saved[info.peer] = self._store.save_chat(info, enable_downloading=True)
            for chat in self._store.chats():
                if chat.peer not in saved:
                    self._store.set_downloading_enabled(chat.peer, False)
        for peer in saved:
            self._create_additional_requirements(peer)
        return saved

    def _create_additional_requirements(self, peer: str) -> None:
        path = self._path_manager.additional_requirements_path(peer)
        if os.path.exists(path):
            return
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path, "w", encoding="utf-8"):
            pass

    # WORK WITH FOLDER
    def get_chat_peers_from_folder(self, folder_name: str):
        folder = self._get_folder_by_name(folder_name)
        chat_peers = {}
        for peer in [*folder.pinned_peers, *folder.include_peers]:
            chat_peers.setdefault(_peer_key(peer), peer)
        return list(chat_peers.values())

    def _get_folder_by_name(self, folder_name: str):
        client = self._client
        dialog_filters = client(functions.messages.GetDialogFiltersRequest())
        folders = [
            f for f in dialog_filters.filters if isinstance(f, types.DialogFilter)
        ]
        # find the folder with the matching name
        for dialog_filter in folders:
            if dialog_filter.title.text == folder_name:
                return dialog_filter
        # a missing folder must not look like an empty one: that would disable
        # downloading for every known chat
        known = ", ".join(repr(f.title.text) for f in folders) or "none"
        raise FolderNotFoundError(
            f"Telegram folder {folder_name!r} not found. Available folders: {known}."
        )

    # OTHER
    def get_message_link_prefix(self, entity):
        if isinstance(entity, types.Channel):
            if entity.username:
                # public channel or supergroup
                return f"https://t.me/{entity.username}/"
            else:
                # private channel or supergroup
                return f"https://t.me/c/{entity.id}/"
        elif isinstance(entity, types.Chat):
            # private group
            return f"https://t.me/c/{entity.id}/"
        elif isinstance(entity, types.User):
            if entity.username:
                # user with username
                return f"https://t.me/{entity.username}/"
            else:
                # user without username
                return f"https://t.me/c/{entity.id}/"
        else:
            return "Unknown entity type"
