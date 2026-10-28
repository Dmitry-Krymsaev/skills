"""Проверка репозитория: тексты на месте, шапка, запреты, лицензии, ссылки README, скрипты без сети."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFS = ("sources", "privacy", "passport", "interview", "situations", "channels", "checks")
TEXTS = [ROOT / "SKILL.md", ROOT / "README.md"] + [ROOT / "references" / f"{r}.md" for r in REFS]
FORBIDDEN = ("tbd", "todo", "—", "–")
LABELS = ("[ссылка]", "[почта]", "[карта]", "[телефон]", "[номер]", "[адрес]", "[имя]")
TRIGGERS = ("собери голос", "паспорт голоса", "ответь клиенту", "ответ на отзыв",
            "я поправил", "проверь голос")
README_HOSTS = {"instagram.com", "www.instagram.com", "github.com", "claude.ai",
                "creativecommons.org", "opensource.org"}
# Скрипты без сети: импорт только из этого списка (по верхнему имени модуля)
ALLOWED_IMPORTS = {"argparse", "csv", "io", "json", "random", "re", "sys", "os", "itertools",
                   "pathlib", "collections", "dataclasses", "__future__", "anonymize", "material",
                   "zipfile", "xml", "datetime"}
BANNED_CALLS = {"eval", "exec", "compile", "__import__"}
BANNED_OS = re.compile(r"system|popen|exec\w*|spawn\w*|startfile")


def read(*parts) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


class Common(unittest.TestCase):
    def test_no_forbidden_words(self):
        for f in TEXTS:
            if f.exists():
                low = f.read_text(encoding="utf-8").casefold()
                for w in FORBIDDEN:
                    self.assertNotIn(w, low, f"{f.relative_to(ROOT)}: «{w}»")

    def test_gitignore_protects_user_files(self):
        # построчно: «# PASSPORT.md» в комментарии - не правило
        lines = {line.strip() for line in read(".gitignore").splitlines()}
        for s in ("PASSPORT.md", "PRODUCTS.md", "material*.md", "pairs.json", "key.json",
                  "blind.md", "result.json", "*.csv", "blind*.md", "key*.json", "pairs*.json",
                  "*WhatsApp*.txt", "*.xlsx", "*.xls", "ChatExport_*/", "inbox/", "message_*.json"):
            self.assertIn(s, lines)


def offline_problems(source: str) -> list[str]:
    """Что в тексте скрипта похоже на сеть или запуск чужого кода: разбор через ast, не по подстрокам."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [f"import {a.name}" for a in node.names
                      if a.name.split(".")[0] not in ALLOWED_IMPORTS]
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]
            if node.level or module not in ALLOWED_IMPORTS:
                found.append(f"from {'.' * node.level}{node.module or ''} import …")
            elif module == "os":
                found += [f"from os import {a.name}" for a in node.names if BANNED_OS.fullmatch(a.name)]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            found.append(f"{node.func.id}()")
        elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
              and node.value.id == "os" and BANNED_OS.fullmatch(node.attr)):
            found.append(f"os.{node.attr}")
    return found


class Safety(unittest.TestCase):
    def test_scripts_offline(self):
        for f in sorted((ROOT / "scripts").glob("*.py")):
            self.assertEqual(offline_problems(f.read_text(encoding="utf-8")), [], f.name)

    def test_checker_catches_bypasses(self):
        for src in ("from socket import socket", "from socket import create_connection",
                    "import os, socket", "import requests",
                    "import os\nos.popen('ls')", "from os import system", "from os import execv",
                    "import os\nos.spawnl(0, 'x')", "import os\nos.startfile('x')",
                    "import importlib\nimportlib.import_module('socket')",
                    "eval('1')", "exec('1')", "compile('1', 'x', 'exec')", "__import__('socket')"):
            self.assertNotEqual(offline_problems(src), [], src)
        for src in ("import re\nre.compile('x')", "import os\nos.path.exists('x')",
                    "from pathlib import Path", "from material import build"):
            self.assertEqual(offline_problems(src), [], src)


class Sources(unittest.TestCase):
    def test_content(self):
        t = read("references", "sources.md")
        for s in ("parse_reviews.py", "parse_telegram.py", "parse_whatsapp.py", "parse_instagram.py",
                  "Машиночитаемый JSON", "30 ответов", "15 пар", "--manager", "--max", "material.md"):
            self.assertIn(s, t)


class Privacy(unittest.TestCase):
    def test_labels_and_warning(self):
        t = read("references", "privacy.md")
        for s in LABELS + ("material.md", "глазами", "--manager"):
            self.assertIn(s, t)


class Passport(unittest.TestCase):
    def test_sections_and_example(self):
        t = read("references", "passport.md")
        for s in ("Острый ряд", "Кто говорит", "Обращение", "Длина", "Словарь", "Негатив", "Обещания",
                  "Эскалация", "По каналам", "Так / не так", "Правки руководителя", "[мало данных]"):
            self.assertIn(s, t)


class Interview(unittest.TestCase):
    def test_questions_and_template(self):
        t = read("references", "interview.md")
        self.assertGreaterEqual(len(re.findall(r"^\d\. ", t, re.M)), 8)
        for s in ("[уточнить]", "PRODUCTS.md", "Острый ряд"):
            self.assertIn(s, t)


class Situations(unittest.TestCase):
    def test_twelve_situations(self):
        t = read("references", "situations.md")
        self.assertGreaterEqual(len(re.findall(r"^### ", t, re.M)), 12)
        for s in ("Цель", "Обязательно", "Нельзя"):
            self.assertIn(s, t)


class Channels(unittest.TestCase):
    def test_channels_and_date(self):
        t = read("references", "channels.md")
        for s in ("28.10.2026", "WB", "Ozon", "Авито", "Telegram", "WhatsApp", "Директ", "почт"):
            self.assertIn(s, t)


class Checks(unittest.TestCase):
    def test_stoplist_and_blind(self):
        t = read("references", "checks.md").casefold()
        for s in ("благодарим за обратную связь", "приносим извинения за доставленные неудобства",
                  "самопроверка", "blind.py", "pairs.json"):
            self.assertIn(s, t)


class Skill(unittest.TestCase):
    def test_header(self):
        t = read("SKILL.md")
        self.assertTrue(t.startswith("---\nname: golos-brenda\ndescription: "))
        desc = re.search(r"^description: (.+)$", t.split("---", 2)[1], re.M).group(1)
        self.assertLessEqual(len(desc), 1024)
        for s in TRIGGERS:
            self.assertIn(s, desc.casefold())
        self.assertLessEqual(len(t.splitlines()), 300)

    def test_flow_and_links(self):
        t = read("SKILL.md")
        for s in ("Начнём", "из 6", "СОХРАНИ: PASSPORT.md",
                  "Что продаёте и где общаетесь с клиентами", "@krymsaev_d"):
            self.assertIn(s, t)
        for r in REFS:
            self.assertIn(f"references/{r}.md", t)


class Readme(unittest.TestCase):
    def test_tail_and_links(self):
        t = read("README.md")
        self.assertIn("@krymsaev_d", t)
        self.assertNotIn("t.me", t)
        hosts = {re.match(r"https?://([^/\s)>\]]+)", u).group(1)
                 for u in re.findall(r"https?://[^\s)>\]]+", t)}
        self.assertLessEqual(hosts, README_HOSTS)
        for s in ("Начнём", "CC BY-NC 4.0", "MIT", "material.md"):
            self.assertIn(s, t)


class Licenses(unittest.TestCase):
    def test_texts_and_scripts(self):
        main, mit = read("LICENSE"), read("scripts", "LICENSE")
        self.assertIn("Attribution-NonCommercial 4.0 International", main)
        self.assertIn("MIT License", mit)
        for t in (main, mit):
            self.assertIn("Крымсаев", t)


if __name__ == "__main__":
    unittest.main()
