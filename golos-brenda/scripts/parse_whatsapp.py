"""WhatsApp: «Экспорт чата» без медиафайлов (.txt) → material.md.

Запуск: python3 parse_whatsapp.py chat.txt --manager "Имя менеджера" -o material.md
Понимает выгрузки Android и iPhone, русские и английские. Один файл - один диалог.
"""
from __future__ import annotations

import re
import sys

from material import build, finish, parser, render, resolve_roles

_START = re.compile(
    r"^\[?(\d{1,2}[./]\d{1,2}[./]\d{2,4}),?\s+"
    r"(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[APap]\.?\s?[Mm]\.?)?)\]?\s+(?:-\s+)?(.*)$"
)
_SKIP = {
    "<без медиафайлов>", "<media omitted>", "image omitted", "video omitted", "audio omitted",
    "sticker omitted", "document omitted", "gif omitted", "изображение отсутствует",
    "видео отсутствует", "аудио отсутствует", "стикер отсутствует", "это сообщение удалено",
    "данное сообщение удалено", "this message was deleted", "вы удалили это сообщение",
    "you deleted this message", "null",
    "gif отсутствует", "документ отсутствует", "contact card omitted", "карточка контакта отсутствует",
}
_SKIP_SUFFIX = ("(файл добавлен)", "(file attached)")  # Android: «IMG-1.jpg (file attached)»
_SKIP_PREFIX = ("сообщения и звонки защищены", "messages and calls are end-to-end encrypted")


_MENTION = re.compile("@[\u2066-\u2068][^\u2069\n]*\u2069")  # упоминание из группы: @, изолят, имя, закрывающий изолят
_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")  # невидимые метки направления


def _skip(text: str) -> bool:
    t = text.strip().casefold().removesuffix(".")  # «Это сообщение удалено.» - с точкой на конце
    return (t in _SKIP or t.startswith(_SKIP_PREFIX) or t.endswith(_SKIP_SUFFIX)
            or (t.startswith("<") and t.endswith(">")))


def parse(text: str) -> list[tuple[str, str]]:
    """Текст выгрузки → [(отправитель, текст)]. Перенос строки внутри сообщения сохраняется."""
    text = _MENTION.sub("[имя]", text)  # до чистки: границы упоминания - сами изоляты
    text = text.replace("\u202f", " ").replace("\xa0", " ")
    msgs, cur = [], None
    for raw in text.splitlines():
        line = _MARKS.sub("", raw)
        m = _START.match(line)
        if m:
            sender, sep, body = m.group(3).partition(": ")
            # iPhone: служебное сообщение и звонок приходят «от отправителя», тело начинается с U+200E;
            # признак берём по строке до чистки меток
            system = raw.partition(": ")[2].startswith("\u200e")
            cur = [sender.strip(), body] if sep and not system else None  # без «Имя: » - системная строка
            if cur:
                msgs.append(cur)
        elif cur is not None:
            cur[1] += "\n" + line
    return [(s, t) for s, t in msgs if not _skip(t)]


def main(argv: list[str] | None = None) -> int:
    a = parser("WhatsApp: экспорт чата .txt → material.md").parse_args(argv)
    raw = []
    for path in a.input:
        with open(path, encoding="utf-8-sig") as f:
            raw.append(("Диалог", "", parse(f.read())))
    roles = resolve_roles(raw, a.manager)
    return finish(render(build(raw, roles), "WhatsApp", a.max), a.output)


if __name__ == "__main__":
    sys.exit(main())
