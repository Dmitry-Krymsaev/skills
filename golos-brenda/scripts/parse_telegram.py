"""Telegram: result.json из «Экспорта истории чата» (формат «Машиночитаемый JSON») → material.md.

Запуск: python3 parse_telegram.py result.json --manager "Имя менеджера" -o material.md
Берёт один чат или выгрузку всего аккаунта. Читает только указанные файлы, пишет только -o.
"""
from __future__ import annotations

import json
import sys

from material import build, finish, parser, render, resolve_roles


# Куски с типом, которые несут личное: вместо текста ставим метку (те же метки, что у anonymize).
LABELS = {"mention_name": "[имя]", "phone": "[телефон]", "email": "[почта]",
          "bank_card": "[карта]", "mention": "[ссылка]", "link": "[ссылка]"}


def flatten(text) -> str:
    """Текст сообщения Telegram: строка или список из строк и кусков с разметкой."""
    if isinstance(text, str):
        return text
    return "".join(p if isinstance(p, str) else LABELS.get(p.get("type"), p.get("text", "")) for p in text)


# В выгрузке аккаунта берём только переписки с людьми. «Избранное» (личные заметки), каналы и боты - мимо.
PRIVATE_CHATS = {"personal_chat", "private_group", "private_supergroup"}


def select_chats(data: dict) -> tuple[list[dict], int]:
    """Чаты для разбора и число пропущенных. Одиночный чат берётся всегда, даже без поля type."""
    if "chats" not in data:
        return [data], 0
    chats = data["chats"]["list"]
    kept = [c for c in chats if c.get("type") in PRIVATE_CHATS]
    return kept, len(chats) - len(kept)


def chat_messages(chat: dict) -> list[tuple[str, str]]:
    """Один чат → [(отправитель, текст)]. Служебные и пустые сообщения пропускаются."""
    msgs = []
    for m in chat.get("messages", []):
        if m.get("type") != "message":
            continue
        sender, text = m.get("from") or "", flatten(m.get("text", ""))
        if sender and text.strip():
            msgs.append((sender, text))
    return msgs


def load_chats(data: dict) -> list[list[tuple[str, str]]]:
    """result.json → чаты, в каждом [(отправитель, текст)]. Служебные и пустые сообщения пропускаются."""
    return [chat_messages(c) for c in select_chats(data)[0]]


def main(argv: list[str] | None = None) -> int:
    a = parser("Telegram: result.json → material.md").parse_args(argv)
    raw, read, skipped = [], 0, 0
    for path in a.input:
        with open(path, encoding="utf-8") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                print(f"{path}: это не JSON. При экспорте выберите формат «Машиночитаемый JSON».",
                      file=sys.stderr)
                return 2
        chats, n = select_chats(data)
        read, skipped = read + len(chats), skipped + n
        raw += [("Диалог", "", chat_messages(c)) for c in chats]
    if skipped:
        print(f"Прочитано чатов: {read}, пропущено: {skipped} (каналы, «Избранное», боты).", file=sys.stderr)
    roles = resolve_roles(raw, a.manager)
    return finish(render(build(raw, roles), "Telegram", a.max), a.output)


if __name__ == "__main__":
    sys.exit(main())
