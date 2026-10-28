"""Слепая проба голоса: пары «старый ответ / ответ по паспорту» в случайном порядке и ключ.

python3 blind.py make pairs.json -o blind.md --key key.json [--seed N]
python3 blind.py reveal key.json "АБААБ"
pairs.json: [{"request": "обращение", "old": "старый ответ", "new": "ответ по паспорту"}, …]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import sys
from pathlib import Path

LETTERS = ("А", "Б")
NAMES = {"old": "старый ответ", "new": "ответ по паспорту"}


def make(pairs: list[dict], rng: random.Random) -> tuple[str, dict]:
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("нужен непустой список пар")
    lines = ["# Слепая проба", "",
             "В каждой паре выберите ответ, который отправили бы клиенту.",
             "Ответ - одна строка букв по порядку, например «АБААБ».", ""]
    order = []
    for i, p in enumerate(pairs, 1):
        for k in ("request", "old", "new"):
            if not isinstance(p, dict) or not isinstance(p.get(k), str) or not p[k].strip():
                raise ValueError(f"пара {i}: нет поля «{k}»")
        o = ["old", "new"]
        rng.shuffle(o)
        order.append(o)
        lines += [f"## {i}", "", f"Обращение: {p['request'].strip()}", "",
                  f"**А:** {p[o[0]].strip()}", "", f"**Б:** {p[o[1]].strip()}", ""]
    return "\n".join(lines), {"order": order}


def reveal(key: dict, choices: str) -> str:
    picks = [c for c in choices.upper().replace("A", "А").replace("B", "Б") if c in LETTERS]
    order = key["order"]
    if len(picks) != len(order):
        raise ValueError(f"нужно {len(order)} букв, получено {len(picks)}")
    wins, lines = 0, []
    for i, (letter, o) in enumerate(zip(picks, order), 1):
        got = o[LETTERS.index(letter)]
        wins += got == "new"
        lines.append(f"{i}: выбран {letter} - {NAMES[got]}")
    lines.append(f"Паспорт выиграл {wins} из {len(order)}.")
    return "\n".join(lines) + "\n"


def check_paths(pairs: str, output: str, key: str) -> None:
    """До любой записи: три пути разные, бланк и ключ прошлой пробы не затираем."""
    given = [pairs, output, key]
    real = [Path(p).resolve() for p in given]
    for i, j in itertools.combinations(range(3), 2):
        if real[i] == real[j]:
            raise ValueError(f"{given[i]} и {given[j]} - один и тот же файл, укажите разные имена")
    for p in (output, key):
        if os.path.exists(p):
            raise ValueError(f"{p} уже есть - удалите прошлую пробу или укажите другое имя")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Слепая проба голоса бренда")
    sub = p.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make", help="pairs.json → бланк пробы и ключ")
    mk.add_argument("pairs")
    mk.add_argument("-o", "--output", required=True, help="бланк для владельца, например blind.md")
    mk.add_argument("--key", required=True, help="ключ, например key.json - не открывать до ответа")
    mk.add_argument("--seed", type=int, help="для повторяемой пробы")
    rv = sub.add_parser("reveal", help="ключ + выбор владельца → итог")
    rv.add_argument("key")
    rv.add_argument("choices", help="буквы по порядку, например АБААБ")
    a = p.parse_args(argv)
    try:
        if a.cmd == "make":
            check_paths(a.pairs, a.output, a.key)
            with open(a.pairs, encoding="utf-8") as f:
                md, key = make(json.load(f), random.Random(a.seed))
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(md)
            with open(a.key, "w", encoding="utf-8") as f:
                json.dump(key, f)
            print(f"Бланк: {a.output}. Ключ: {a.key} - не открывайте до ответа.", file=sys.stderr)
        else:
            with open(a.key, encoding="utf-8") as f:
                sys.stdout.write(reveal(json.load(f), a.choices))
    except ValueError as e:  # JSONDecodeError - тоже ValueError
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
