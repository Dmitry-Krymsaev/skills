"""Instagram Direct: «Скачать вашу информацию» в формате JSON → material.md.

Запуск: python3 parse_instagram.py <папка выгрузки или message_1.json> --manager "Имя профиля" -o material.md
Каждая папка переписки (inbox/<имя>/message_N.json) - один диалог.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from material import build, finish, parser, render, resolve_roles

def _service(*templates: str) -> re.Pattern[str]:
    """Текст целиком = необязательное имя + шаблон + необязательная точка, без учёта регистра."""
    return re.compile(r"^(?:.+ )?(?:" + "|".join(templates) + r")\.?$", re.IGNORECASE)


# «Anna Ivanova reacted ❤️ to your message», «Отреагировал(-а) ❤️ на ваше сообщение», «Вам понравилось сообщение».
# Русское - только в форме «(-а)» или «Вам»: «Мы отреагировали сразу на ваше сообщение» - живая реплика.
_REACTION = _service(
    r"liked a message",
    r"reacted .+ to (?:your|a|.+'s) message",
    r"вам понравилось сообщение",
    r"отреагировал\(-а\) .+ на ваше сообщение",
)

# «Анна Иванова отправил(-а) вложение.», «You sent an attachment.», «Вы отменили отправку сообщения»
_SYSTEM = _service(
    r"sent an attachment",
    r"отправил(?:\(-а\)|[аи])? вложение",
    r"unsent a message",
    r"отменил(?:\(-а\)|[аи])? отправку сообщения",
    r"missed a video chat",
    r"missed an audio call",
    r"started a video chat",
    r"started an audio call",
    r"named the group .+",
    r"changed the group photo",
    r"изменил(?:\(-а\)|[аи])? фото группы",
)


def fix(s: str) -> str:
    """Instagram пишет UTF-8 байтами в \\u00XX. Нормальный текст не трогается."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def thread_files(paths: list[str]) -> dict[Path, list[Path]]:
    """Пути из командной строки → {папка переписки: [message_*.json]}."""
    threads: dict[Path, list[Path]] = {}
    for p in map(Path, paths):
        files = sorted(p.rglob("message_*.json")) if p.is_dir() else [p]
        for f in files:
            threads.setdefault(f.parent, []).append(f)
    return threads


def load_thread(files: list[Path]) -> list[tuple[str, str]]:
    """Файлы одной переписки → [(отправитель, текст)] по времени. Фото, реакции, пустые - мимо."""
    rows = []
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        for m in data.get("messages", []):
            if m.get("is_unsent") or "call_duration" in m:
                continue
            text = fix(m.get("content") or "").strip()
            if text and not _REACTION.match(text) and not _SYSTEM.match(text):
                rows.append((m.get("timestamp_ms", 0), fix(m.get("sender_name") or ""), text))
    rows.sort(key=lambda r: r[0])
    return [(s, t) for _, s, t in rows]


def main(argv: list[str] | None = None) -> int:
    a = parser("Instagram Direct: JSON сообщений → material.md").parse_args(argv)
    threads = thread_files(a.input)
    if not threads:
        print("Не нашёл файлов message_*.json. Нужна выгрузка в формате JSON, не HTML.",
              file=sys.stderr)
        return 2
    raw = [("Диалог", "", load_thread(files)) for files in threads.values()]
    roles = resolve_roles(raw, a.manager)
    return finish(render(build(raw, roles), "Instagram Direct", a.max), a.output)


if __name__ == "__main__":
    sys.exit(main())
