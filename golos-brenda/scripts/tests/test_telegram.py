import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from parse_telegram import flatten, load_chats, main  # noqa: E402

CHAT = {
    "name": "Анна Клиентова", "type": "personal_chat", "id": 1,
    "messages": [
        {"id": 1, "type": "service", "actor": "Анна Клиентова", "action": "phone_call", "text": ""},
        {"id": 2, "type": "message", "from": "Анна Клиентова",
         "text": "Здравствуйте! Нож пришёл тупой, заказ 123456789"},
        {"id": 3, "type": "message", "from": "Острый ряд",
         "text": ["Добрый день, Анна! ", {"type": "bold", "text": "Заменим"}, " за наш счёт."]},
        {"id": 4, "type": "message", "from": "Анна Клиентова", "photo": "photos/1.jpg", "text": ""},
        {"id": 5, "type": "message", "from": "Острый ряд", "text": "Отправим завтра."},
    ],
}
SILENT = {"name": "Борис", "type": "personal_chat", "id": 2, "messages": [
    {"id": 1, "type": "message", "from": "Борис", "text": "Привет"},
    {"id": 2, "type": "message", "from": "Острый ряд", "text": "+7 916 123-45-67"},
]}


def run(content, *args):
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d, "result.json"), Path(d, "material.md")
        src.write_text(content, encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            code = main([str(src), *args, "-o", str(out)])
        text = out.read_text(encoding="utf-8") if out.exists() else None
    return code, text, err.getvalue()


class Load(unittest.TestCase):
    def test_flatten(self):
        self.assertEqual(flatten(["a ", {"type": "bold", "text": "b"}]), "a b")
        self.assertEqual(flatten("x"), "x")

    def test_skips_service_and_empty(self):
        self.assertEqual(load_chats(CHAT), [[
            ("Анна Клиентова", "Здравствуйте! Нож пришёл тупой, заказ 123456789"),
            ("Острый ряд", "Добрый день, Анна! Заменим за наш счёт."),
            ("Острый ряд", "Отправим завтра."),
        ]])

    def test_account_export(self):
        self.assertEqual(len(load_chats({"about": "", "chats": {"list": [CHAT, SILENT]}})), 2)

    def test_service_with_sender_and_text_is_skipped(self):
        # добавлено в задаче 3 против мутанта «убрать пропуск type != message»:
        # служебное сообщение с from и текстом без проверки type попало бы в диалог
        chat = {"messages": [
            {"id": 1, "type": "service", "from": "Острый ряд", "text": "Острый ряд закрепил сообщение"},
            {"id": 2, "type": "message", "from": "Борис", "text": "Привет"},
        ]}
        self.assertEqual(load_chats(chat), [[("Борис", "Привет")]])


class Main(unittest.TestCase):
    def test_material(self):
        code, text, _ = run(json.dumps(CHAT, ensure_ascii=False), "--manager", "Острый ряд")
        self.assertEqual(code, 0)
        self.assertIn("Источник: Telegram.", text)
        self.assertIn("Клиент: Здравствуйте! Нож пришёл тупой, заказ [номер]", text)
        self.assertIn("[1] Менеджер: Добрый день, [имя]! Заменим за наш счёт.\nОтправим завтра.", text)
        self.assertNotIn("Анна", text)
        self.assertNotIn("Клиентова", text)

    def test_without_manager_lists_senders(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stderr(err):
            src = Path(d, "result.json")
            src.write_text(json.dumps(CHAT, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(SystemExit) as cm:
                main([str(src)])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("Острый ряд - 2", err.getvalue())

    def test_no_replies_no_file(self):
        code, text, err = run(json.dumps(SILENT, ensure_ascii=False), "--manager", "Острый ряд")
        self.assertEqual(code, 1)
        self.assertIsNone(text)
        self.assertIn("Материала для голоса нет", err)

    def test_html_export_is_explained(self):
        code, text, err = run("<html></html>", "--manager", "Острый ряд")
        self.assertEqual(code, 2)
        self.assertIn("Машиночитаемый JSON", err)


# --- Раунд правок 1 (ревью задачи 3) ---

def chat_with(kind, text="Привет"):
    c = {"name": "Чат", "id": 7, "messages": [{"id": 1, "type": "message", "from": "Борис", "text": text}]}
    if kind is not None:
        c["type"] = kind
    return c


ACCOUNT = {"about": "", "chats": {"list": [
    {"name": "Анна Клиентова", "type": "personal_chat", "id": 1, "messages": [
        {"id": 1, "type": "message", "from": "Анна Клиентова", "text": "Добрый день, нож тупой"},
        {"id": 2, "type": "message", "from": "Острый ряд", "text": "Заменим, напишите номер заказа."},
    ]},
    {"name": "Saved Messages", "type": "saved_messages", "id": 2, "messages": [
        {"id": 1, "type": "message", "from": "Острый ряд", "text": "заметка себе: пароль 4817"},
    ]},
    {"name": "Новости ряда", "type": "public_channel", "id": 3, "messages": [
        {"id": 1, "type": "message", "from": "Новости ряда", "text": "Скидки на ножи"},
    ]},
]}}
SKIP_LINE = "Прочитано чатов: 1, пропущено: 2 (каналы, «Избранное», боты)."


class AccountChatTypes(unittest.TestCase):
    def test_private_types_are_kept(self):
        for kind in ("personal_chat", "private_group", "private_supergroup"):
            with self.subTest(kind=kind):
                data = {"chats": {"list": [chat_with(kind)]}}
                self.assertEqual(load_chats(data), [[("Борис", "Привет")]])

    def test_other_types_are_skipped_in_account_export(self):
        for kind in ("saved_messages", "bot_chat", "public_channel", "private_channel",
                     "public_supergroup", "some_new_type", None):
            with self.subTest(kind=kind):
                data = {"chats": {"list": [chat_with(kind)]}}
                self.assertEqual(load_chats(data), [])

    def test_single_chat_is_taken_whatever_its_type(self):
        for kind in (None, "personal_chat", "saved_messages", "public_channel"):
            with self.subTest(kind=kind):
                self.assertEqual(load_chats(chat_with(kind)), [[("Борис", "Привет")]])

    def test_account_export_keeps_only_private_chats(self):
        loaded = load_chats(ACCOUNT)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0][0], ("Анна Клиентова", "Добрый день, нож тупой"))

    def test_material_has_no_saved_messages_or_channels(self):
        code, text, err = run(json.dumps(ACCOUNT, ensure_ascii=False), "--manager", "Острый ряд")
        self.assertEqual(code, 0)
        self.assertNotIn("4817", text)
        self.assertNotIn("Скидки", text)
        self.assertIn("[1] Менеджер: Заменим, напишите номер заказа.", text)
        self.assertEqual(err.count("Прочитано чатов"), 1)
        self.assertIn(SKIP_LINE, err.splitlines())

    def test_no_skip_line_when_nothing_skipped(self):
        _, _, err = run(json.dumps(CHAT, ensure_ascii=False), "--manager", "Острый ряд")
        self.assertNotIn("Прочитано чатов", err)
        both = {"chats": {"list": [chat_with("personal_chat"), chat_with("private_group")]}}
        _, _, err = run(json.dumps(both, ensure_ascii=False), "--manager", "Борис")
        self.assertNotIn("Прочитано чатов", err)

    def test_skip_line_is_one_for_several_files(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stderr(err):
            first, second, out = Path(d, "a.json"), Path(d, "b.json"), Path(d, "material.md")
            first.write_text(json.dumps(ACCOUNT, ensure_ascii=False), encoding="utf-8")
            second.write_text(json.dumps(CHAT, ensure_ascii=False), encoding="utf-8")
            code = main([str(first), str(second), "--manager", "Острый ряд", "-o", str(out)])
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue().count("Прочитано чатов"), 1)
        self.assertIn("Прочитано чатов: 2, пропущено: 2 (каналы, «Избранное», боты).", err.getvalue())


class Entities(unittest.TestCase):
    def test_typed_parts_become_labels(self):
        cases = [
            ("mention_name", "Ивану Петрову", "[имя]"),
            ("phone", "+7 916 123-45-67", "[телефон]"),
            ("email", "anna@example.com", "[почта]"),
            ("bank_card", "2200 1234 5678 9010", "[карта]"),
            ("mention", "@anna_k", "[ссылка]"),
            ("link", "https://example.com/x", "[ссылка]"),
        ]
        for kind, text, label in cases:
            with self.subTest(kind=kind):
                self.assertEqual(flatten(["до ", {"type": kind, "text": text}, " после"]),
                                 f"до {label} после")

    def test_mention_name_example(self):
        self.assertEqual(
            flatten(["Передам ", {"type": "mention_name", "text": "Ивану Петрову", "user_id": 5}, " заявку"]),
            "Передам [имя] заявку")

    def test_other_types_keep_their_text(self):
        for kind in ("bold", "italic", "underline", "strikethrough", "code", "pre", "hashtag", "new_type"):
            with self.subTest(kind=kind):
                self.assertEqual(flatten(["a ", {"type": kind, "text": "слово"}, " b"]), "a слово b")

    def test_text_link_keeps_text_and_drops_href(self):
        out = flatten(["смотрите ", {"type": "text_link", "text": "наш сайт",
                                      "href": "https://ostryi-ryad.example/knife"}])
        self.assertEqual(out, "смотрите наш сайт")
        self.assertNotIn("ostryi-ryad", out)

    def test_part_without_type_keeps_its_text(self):
        self.assertEqual(flatten(["a", {"text": "b"}]), "ab")

    def test_material_hides_mentioned_name(self):
        chat = {"messages": [
            {"id": 1, "type": "message", "from": "Борис", "text": "Здравствуйте, нужна замена"},
            {"id": 2, "type": "message", "from": "Острый ряд",
             "text": ["Передам ", {"type": "mention_name", "text": "Ивану Петрову", "user_id": 5},
                      " заявку, детали на ",
                      {"type": "text_link", "text": "странице", "href": "https://ostryi-ryad.example/secret-token"}]},
        ]}
        code, text, _ = run(json.dumps(chat, ensure_ascii=False), "--manager", "Острый ряд")
        self.assertEqual(code, 0)
        self.assertIn("[1] Менеджер: Передам [имя] заявку, детали на странице", text)
        self.assertNotIn("Ивану", text)
        self.assertNotIn("Петрову", text)
        self.assertNotIn("secret-token", text)


if __name__ == "__main__":
    unittest.main()
