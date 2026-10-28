"""Общий формат material.md для всех разборщиков golos-brenda.

material.md - обезличенный материал для паспорта голоса: диалоги, где каждый
ответ менеджера пронумерован, чтобы владелец назвал плохие номерами.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass, field

from anonymize import CLIENT, MANAGER, anonymize_text, only_labels, sender_roles

__all__ = ["CLIENT", "MANAGER", "RawDialog", "Msg", "Dialog", "parser",
           "resolve_roles", "build", "render", "finish"]

RawDialog = tuple[str, str, list[tuple[str, str]]]  # (вид, пометка, [(отправитель, текст)])

SENDERS_SHOWN = 10  # сколько отправителей печатать, когда --manager не указан: имена клиентов не на экран


@dataclass
class Msg:
    role: str
    text: str


@dataclass
class Dialog:
    kind: str
    note: str
    msgs: list[Msg] = field(default_factory=list)


def count(value: str) -> int:
    """--max: целое число от 0; отрицательное и не число argparse отклоняет с кодом 2."""
    message = f"нужно целое число от 0 и больше, получено «{value}»"
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(message) from None
    if n < 0:
        raise argparse.ArgumentTypeError(message)
    return n


def parser(description: str, managers: bool = True) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("input", nargs="+", help="файл выгрузки (можно несколько)")
    if managers:
        p.add_argument("--manager", action="append", default=[],
                       help="имя отправителя-менеджера, можно несколько раз")
    p.add_argument("-o", "--output", help="куда записать material.md; без него - на экран")
    p.add_argument("--max", type=count, default=60,
                   help="сколько ответов менеджера взять (0 - все); у отзывов с колонкой даты - самые свежие")
    return p


def resolve_roles(raw: list[RawDialog], managers: list[str]) -> dict[str, str]:
    """Роли по --manager. Без него скрипт не угадывает: печатает до 10 самых частых отправителей
    (остальные - строкой «…и ещё N») и выходит с кодом 2."""
    counts = Counter(s for _, _, msgs in raw for s, _ in msgs)
    known = {s.strip().casefold() for s in counts}
    missing = [m for m in managers if m.strip().casefold() not in known]
    if not managers or missing:
        if missing:
            print("Не нашёл отправителя: " + ", ".join(missing), file=sys.stderr)
        print("Отправители в файле (сообщений):", file=sys.stderr)
        top = counts.most_common(SENDERS_SHOWN)
        for sender, n in top:
            print(f"  {sender} - {n}", file=sys.stderr)
        if len(counts) > len(top):
            print(f"  …и ещё {len(counts) - len(top)}", file=sys.stderr)
        print('Укажите менеджеров: --manager "Имя" (можно несколько раз).', file=sys.stderr)
        raise SystemExit(2)
    return sender_roles(counts, managers)


def build(raw: list[RawDialog], roles: dict[str, str]) -> list[Dialog]:
    out = []
    for kind, note, msgs in raw:
        d = Dialog(kind, anonymize_text(note))
        for sender, text in msgs:
            clean = anonymize_text(text.strip())
            if only_labels(clean):
                continue
            role = roles[sender]
            if d.msgs and d.msgs[-1].role == role:
                d.msgs[-1].text += "\n" + clean
            else:
                d.msgs.append(Msg(role, clean))
        if any(m.role == MANAGER for m in d.msgs):
            out.append(d)
    return out


def _replies(d: Dialog) -> int:
    return sum(1 for m in d.msgs if m.role == MANAGER)


def _tail(dialogs: list[Dialog], limit: int) -> list[Dialog]:
    """Берёт `limit` ответов менеджера с конца списка - разборщик подаёт диалоги в порядке выгрузки;
    диалог на границе режется с начала."""
    out, left = [], limit
    for d in reversed(dialogs):
        if left == 0:
            break
        if _replies(d) <= left:
            out.append(d)
            left -= _replies(d)
            continue
        keep, seen = [], 0
        for m in reversed(d.msgs):
            if m.role == MANAGER:
                if seen == left:
                    break
                seen += 1
            keep.append(m)
        out.append(Dialog(d.kind, d.note, list(reversed(keep))))
        left = 0
    return list(reversed(out))


def render(dialogs: list[Dialog], source: str, max_replies: int = 60,
           taken: str | None = None) -> str | None:
    """material.md из диалогов; None, если ответов менеджера нет.

    source и kind - константы разборщика, в них не кладут данные из выгрузки.
    max_replies берёт ответы с конца списка: разборщик подаёт диалоги в порядке выгрузки.
    taken - готовая запись для шапки (разборщик сам отобрал ответы): идёт как есть, обрезки нет.
    """
    total = sum(_replies(d) for d in dialogs)
    if total == 0:
        return None
    if taken is None:
        taken = str(total)
        if max_replies and total > max_replies:
            dialogs = _tail(dialogs, max_replies)
            taken = f"{max_replies} (с конца выгрузки, всего {total})"
    lines = [
        "# Материал для паспорта голоса",
        "",
        f"Источник: {source}. Диалогов: {len(dialogs)}. Ответов менеджера: {taken}.",
        "Обезличено скриптом golos-brenda. Скрипт ловит не всё: просмотрите файл глазами перед загрузкой.",
        "Плохие ответы назовите номерами, например «плохие: 3, 7, 12».",
    ]
    n = 0
    for i, d in enumerate(dialogs, 1):
        lines += ["", f"## {d.kind} {i}" + (f" · {d.note}" if d.note else ""), ""]
        for m in d.msgs:
            if m.role == MANAGER:
                n += 1
                lines.append(f"[{n}] {m.role}: {m.text}")
            else:
                lines.append(f"{m.role}: {m.text}")
    return "\n".join(lines) + "\n"


def finish(text: str | None, output: str | None) -> int:
    if text is None:
        print("Материала для голоса нет: в файле не нашлось ни одного ответа менеджера. "
              "Файл не создан.", file=sys.stderr)
        return 1
    if output:
        with open(output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Готово: {output}. Просмотрите его глазами перед загрузкой.", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0
