import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from parse_instagram import fix, load_thread, main, thread_files  # noqa: E402


def moji(s):
    """Как Instagram портит кириллицу в выгрузке."""
    return s.encode("utf-8").decode("latin-1")


NEW = {"participants": [{"name": moji("Острый ряд")}, {"name": moji("Анна")}], "messages": [
    {"sender_name": moji("Острый ряд"), "timestamp_ms": 3000,
     "content": moji("Добрый день! Есть, модель Хлебный 23 см.")},
    {"sender_name": moji("Анна"), "timestamp_ms": 2500, "content": "Liked a message"},
    {"sender_name": moji("Анна"), "timestamp_ms": 2000, "photos": [{"uri": "x.jpg"}]},
]}
OLD = {"participants": [{"name": moji("Острый ряд")}, {"name": moji("Анна")}], "messages": [
    {"sender_name": moji("Анна"), "timestamp_ms": 1000, "content": moji("Здравствуйте, есть нож для хлеба?")},
]}


def write_export(root):
    t = Path(root, "your_instagram_activity", "messages", "inbox", "anna_123")
    t.mkdir(parents=True)
    (t / "message_1.json").write_text(json.dumps(NEW), encoding="utf-8")
    (t / "message_2.json").write_text(json.dumps(OLD), encoding="utf-8")
    return t


class Load(unittest.TestCase):
    def test_fix(self):
        self.assertEqual(fix(moji("Привет")), "Привет")
        self.assertEqual(fix("Привет"), "Привет")
        self.assertEqual(fix("Hi"), "Hi")

    def test_fix_keeps_latin_text_with_accents(self):
        # «ü» и «é» кодируются в latin-1, но как UTF-8 не читаются: текст остаётся как есть
        self.assertEqual(fix("Müller"), "Müller")
        self.assertEqual(fix("café"), "café")

    def test_threads_sorted_and_filtered(self):
        with tempfile.TemporaryDirectory() as d:
            t = write_export(d)
            threads = thread_files([d])
            self.assertEqual(list(threads), [t])
            self.assertEqual(load_thread(threads[t]), [
                ("Анна", "Здравствуйте, есть нож для хлеба?"),
                ("Острый ряд", "Добрый день! Есть, модель Хлебный 23 см."),
            ])


class Main(unittest.TestCase):
    def test_material(self):
        with tempfile.TemporaryDirectory() as d:
            write_export(d)
            out = Path(d, "material.md")
            with redirect_stderr(io.StringIO()):
                code = main([d, "--manager", "Острый ряд", "-o", str(out)])
            text = out.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertIn("Источник: Instagram Direct.", text)
        self.assertIn("Клиент: Здравствуйте, есть нож для хлеба?\n"
                      "[1] Менеджер: Добрый день! Есть, модель Хлебный 23 см.", text)

    def test_no_json_is_explained(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stderr(err):
            self.assertEqual(main([d, "--manager", "Острый ряд"]), 2)
        self.assertIn("JSON", err.getvalue())


def msg(sender, content=None, ts=1000, **extra):
    m = {"sender_name": moji(sender), "timestamp_ms": ts}
    if content is not None:
        m["content"] = moji(content)
    m.update(extra)
    return m


def load(messages):
    """Сообщения одного message_1.json → то, что load_thread отдаёт в material."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "message_1.json")
        f.write_text(json.dumps({"participants": [], "messages": messages}), encoding="utf-8")
        return load_thread([f])


def material_of(messages, manager="Острый ряд"):
    with tempfile.TemporaryDirectory() as d:
        t = Path(d, "inbox", "anna_1")
        t.mkdir(parents=True)
        (t / "message_1.json").write_text(
            json.dumps({"participants": [], "messages": messages}), encoding="utf-8")
        out = Path(d, "material.md")
        with redirect_stderr(io.StringIO()):
            code = main([d, "--manager", manager, "-o", str(out)])
        assert code == 0, code
        return out.read_text(encoding="utf-8")


# Системный текст выгрузки: «<имя> <действие>.», имя необязательно, регистр не важен.
SYSTEM_BODIES = [
    "sent an attachment",
    "отправил(-а) вложение",
    "отправила вложение",
    "отправил вложение",
    "unsent a message",
    "отменил(-а) отправку сообщения",
    "missed a video chat",
    "missed an audio call",
    "started a video chat",
    "started an audio call",
    "named the group Хлебные ножи",
    "changed the group photo",
    "изменил(-а) фото группы",
]


class SystemMessages(unittest.TestCase):
    def test_every_template_with_and_without_name(self):
        for body in SYSTEM_BODIES:
            for prefix in ("", "Anna Ivanova ", "Анна Иванова "):
                for tail in ("", "."):
                    text = prefix + body + tail
                    with self.subTest(text=text):
                        self.assertEqual(load([msg("Анна Иванова", text)]), [])

    def test_capitalised_and_shouted(self):
        for text in ("Sent an attachment.", "Отправил(-а) вложение", "Unsent a message",
                     "ANNA IVANOVA SENT AN ATTACHMENT.", "АННА ИВАНОВА ОТПРАВИЛА ВЛОЖЕНИЕ."):
            with self.subTest(text=text):
                self.assertEqual(load([msg("Анна Иванова", text)]), [])

    def test_you_forms(self):
        for text in ("You sent an attachment.", "Вы отменили отправку сообщения",
                     "Вы отправили вложение.", "You unsent a message", "You started a video chat."):
            with self.subTest(text=text):
                self.assertEqual(load([msg("Острый ряд", text)]), [])

    def test_russian_verb_endings(self):
        for text in ("Анна Иванова отправила вложение.", "Вы отправили вложение.",
                     "Анна Иванова отменила отправку сообщения", "Вы отменили отправку сообщения",
                     "Анна Иванова изменила фото группы.", "Вы изменили фото группы"):
            with self.subTest(text=text):
                self.assertEqual(load([msg("Анна Иванова", text)]), [])

    def test_manager_system_text_dropped_too(self):
        self.assertEqual(load([msg("Острый ряд", "Острый ряд sent an attachment.")]), [])

    def test_live_replies_stay(self):
        for text in ("Добрый день! Есть, модель Хлебный 23 см.",
                     "Sent an attachment with sizes, look.",
                     "Отправил вложение с размерами",
                     "Мы отправили вам вложение с размерами",
                     "Отправили вам фото в личные сообщения."):
            with self.subTest(text=text):
                self.assertEqual(load([msg("Острый ряд", text)]), [("Острый ряд", text)])

    def test_unsent_flag_drops_message(self):
        self.assertEqual(load([msg("Анна", "Секретный текст", is_unsent=True)]), [])
        self.assertEqual(load([msg("Анна", "Живой текст", is_unsent=False)]), [("Анна", "Живой текст")])

    def test_call_duration_drops_message(self):
        self.assertEqual(load([msg("Анна", "Звонок", call_duration=125)]), [])
        self.assertEqual(load([msg("Анна", "Звонок", call_duration=0)]), [])

    def test_name_from_system_line_not_in_material(self):
        text = material_of([
            msg("Анна Иванова", "Здравствуйте, есть нож для хлеба?", ts=1000),
            msg("Анна Иванова", "Анна Иванова отправил(-а) вложение.", ts=1100),
            msg("Анна Иванова", "Anna Ivanova sent an attachment.", ts=1200),
            msg("Анна Иванова", "Anna Ivanova missed a video chat.", ts=1250, call_duration=0),
            msg("Острый ряд", "Острый ряд sent an attachment.", ts=1300),
            msg("Острый ряд", "Добрый день! Есть, модель Хлебный 23 см.", ts=2000),
        ])
        for leak in ("Ivanova", "Иванова", "attachment", "вложение", "video chat"):
            self.assertNotIn(leak, text)
        self.assertIn("Клиент: Здравствуйте, есть нож для хлеба?\n"
                      "[1] Менеджер: Добрый день! Есть, модель Хлебный 23 см.", text)


REACTIONS = [
    "Liked a message",
    "Anna Ivanova liked a message",
    "Reacted 😂 to a message",
    "Anna Ivanova reacted ❤️ to your message",
    "Reacted 👍 to Anna Ivanova's message",
    "Anna Ivanova reacted 👍 to Острый ряд's message",
    "Reacted ❤️ to your message",
    "Вам понравилось сообщение",
    "Отреагировал(-а) ❤️ на ваше сообщение",
    "Анна Иванова отреагировал(-а) ❤️ на ваше сообщение",
]


class Reactions(unittest.TestCase):
    def test_every_reaction_dropped(self):
        for text in REACTIONS:
            for tail in ("", "."):
                with self.subTest(text=text + tail):
                    self.assertEqual(load([msg("Анна Иванова", text + tail)]), [])

    def test_shouted_reaction_dropped(self):
        for text in ("REACTED 😂 TO A MESSAGE", "ВАМ ПОНРАВИЛОСЬ СООБЩЕНИЕ"):
            with self.subTest(text=text):
                self.assertEqual(load([msg("Анна Иванова", text)]), [])

    def test_live_replies_with_similar_words_stay(self):
        for text in ("Мы отреагировали сразу на ваше сообщение",
                     "Нам понравилось ваше сообщение"):
            with self.subTest(text=text):
                self.assertEqual(load([msg("Острый ряд", text)]), [("Острый ряд", text)])

    def test_reaction_names_not_in_material(self):
        text = material_of([
            msg("Анна Иванова", "Здравствуйте, есть нож для хлеба?", ts=1000),
            msg("Анна Иванова", "Anna Ivanova reacted ❤️ to your message", ts=1100),
            msg("Анна Иванова", "Анна Иванова отреагировал(-а) ❤️ на ваше сообщение", ts=1200),
            msg("Острый ряд", "Мы отреагировали сразу на ваше сообщение", ts=2000),
        ])
        for leak in ("Ivanova", "Иванова", "reacted", "отреагировал(-а)"):
            self.assertNotIn(leak, text)
        self.assertIn("Клиент: Здравствуйте, есть нож для хлеба?\n"
                      "[1] Менеджер: Мы отреагировали сразу на ваше сообщение", text)


if __name__ == "__main__":
    unittest.main()
