import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from parse_whatsapp import main, parse  # noqa: E402

ANDROID = (
    "28.10.2026, 10:00 - Сообщения и звонки защищены сквозным шифрованием. Подробнее.\n"
    "28.10.2026, 10:01 - Анна: Здравствуйте, нож затупился через неделю\n"
    "это нормально?\n"
    "28.10.2026, 10:05 - Острый ряд: Добрый день, Анна! Нет, так быть не должно.\n"
    "28.10.2026, 10:06 - Острый ряд: <Без медиафайлов>\n"
    "28.10.2026, 10:07 - Анна: +7 916 123-45-67\n"
)
IOS = (
    "[28.10.26, 10:01:15] Острый ряд: ‎Сообщения и звонки защищены сквозным шифрованием.\n"
    "[28.10.26, 10:02:00] Анна: Добрый вечер\n"
    "[28.10.26, 10:03:10] Острый ряд: Добрый вечер! Чем помочь?\n"
    "[28.10.26, 10:04:00] Анна: ‎image omitted\n"
)
ENGLISH = (
    "10/28/26, 2:05 PM - Anna: Hi, is it sharp?\n"
    "10/28/26, 2:06 PM - Ostryi: Yes, very.\n"
)


class Parse(unittest.TestCase):
    def test_android(self):
        self.assertEqual(parse(ANDROID), [
            ("Анна", "Здравствуйте, нож затупился через неделю\nэто нормально?"),
            ("Острый ряд", "Добрый день, Анна! Нет, так быть не должно."),
            ("Анна", "+7 916 123-45-67"),
        ])

    def test_ios(self):
        self.assertEqual(parse(IOS), [
            ("Анна", "Добрый вечер"),
            ("Острый ряд", "Добрый вечер! Чем помочь?"),
        ])

    def test_english(self):
        self.assertEqual(parse(ENGLISH), [("Anna", "Hi, is it sharp?"), ("Ostryi", "Yes, very.")])


class Main(unittest.TestCase):
    def test_material(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "chat.txt"), Path(d, "material.md")
            src.write_text(ANDROID, encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                code = main([str(src), "--manager", "Острый ряд", "-o", str(out)])
            text = out.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertIn("Источник: WhatsApp.", text)
        self.assertIn("Клиент: Здравствуйте, нож затупился через неделю\nэто нормально?\n"
                      "[1] Менеджер: Добрый день, [имя]! Нет, так быть не должно.", text)
        self.assertNotIn("Анна", text)
        self.assertNotIn("[телефон]", text)


class Extra(unittest.TestCase):
    """Добавлено к плану: закрывает мутантов, выживших на ровном плане (см. отчёт)."""

    def test_narrow_and_nbsp_spaces_in_body_become_plain(self):
        text = "10/28/26, 2:05 PM - Anna: Price 500 $ or 7\xa0pcs\n"
        self.assertEqual(parse(text), [("Anna", "Price 500 $ or 7 pcs")])

    def test_angle_bracket_placeholder_is_skipped(self):
        text = (
            "28.10.2026, 10:01 - Анна: <прикреплено: 0001-PHOTO-2026-10-28.jpg>\n"
            "28.10.2026, 10:02 - Анна: Привет\n"
        )
        self.assertEqual(parse(text), [("Анна", "Привет")])


class Round1(unittest.TestCase):
    """Раунд правок 1 по ревью задачи 4: упоминания, невидимые метки, системные строки iPhone, заглушки."""

    def _material(self, chat):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "chat.txt"), Path(d, "material.md")
            src.write_text(chat, encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                code = main([str(src), "--manager", "Острый ряд", "-o", str(out)])
            self.assertEqual(code, 0)
            return out.read_text(encoding="utf-8")

    # И1: упоминание в изолятах и невидимые метки

    def test_mention_in_isolates_becomes_name_label(self):
        for opener in ("\u2066", "\u2067", "\u2068"):
            with self.subTest(opener=hex(ord(opener))):
                text = f"10/28/26, 2:05 PM - Острый ряд: @{opener}Борис Петров\u2069 привет\n"
                self.assertEqual(parse(text), [("Острый ряд", "[имя] привет")])

    def test_mention_does_not_swallow_following_lines(self):
        text = (
            "28.10.2026, 10:01 - Анна: @\u2068Борис привет\n"
            "28.10.2026, 10:02 - Анна: пока\u2069\n"
        )
        self.assertEqual(parse(text), [("Анна", "@Борис привет"), ("Анна", "пока")])

    def test_mention_in_material(self):
        chat = (
            "10/28/26, 2:04 PM - Anna: Hi\n"
            "10/28/26, 2:05 PM - Острый ряд: @\u2068Борис Петров\u2069 привет\n"
        )
        text = self._material(chat)
        self.assertIn("[1] Менеджер: [имя] привет", text)
        self.assertNotIn("Борис", text)

    def test_directional_marks_are_removed_from_body(self):
        marks = ["\u200e", "\u200f", *map(chr, range(0x202A, 0x202F)), *map(chr, range(0x2066, 0x206A))]
        for mark in marks:
            with self.subTest(mark=hex(ord(mark))):
                text = f"28.10.2026, 10:01 - Анна: При{mark}вет\n"
                self.assertEqual(parse(text), [("Анна", "Привет")])

    def test_sender_with_directional_marks_is_clean(self):
        lines = (
            "28.10.2026, 10:01 - \u202a+7 916 123-45-67\u202c: Привет\n",
            "[28.10.26, 10:01:15] \u202a+7 916 123-45-67\u202c: Привет\n",
        )
        for i, text in enumerate(lines):
            with self.subTest(line=i):
                self.assertEqual(parse(text), [("+7 916 123-45-67", "Привет")])

    # И2: iPhone пишет системные строки и звонки от имени отправителя, тело начинается с U+200E

    def test_ios_system_body_starting_with_lrm_is_skipped(self):
        text = (
            "[28.10.26, 10:01:20] Острый ряд: \u200eБорис Петров присоединился(ась)\n"
            "[28.10.26, 10:02:00] Острый ряд: \u200eMissed voice call\n"
            "[28.10.26, 10:03:00] Острый ряд: Здравствуйте\n"
        )
        self.assertEqual(parse(text), [("Острый ряд", "Здравствуйте")])

    def test_ios_system_lines_do_not_reach_material(self):
        chat = (
            "[28.10.26, 10:00:00] Анна: Вопрос\n"
            "[28.10.26, 10:01:20] Острый ряд: \u200eБорис Петров присоединился(ась)\n"
            "[28.10.26, 10:02:00] Острый ряд: \u200eMissed voice call\n"
            "[28.10.26, 10:03:00] Острый ряд: Ответ\n"
        )
        text = self._material(chat)
        self.assertIn("[1] Менеджер: Ответ", text)
        self.assertNotIn("присоединился", text)
        self.assertNotIn("voice call", text)

    def test_skipped_system_message_takes_its_continuation_lines(self):
        text = (
            "[28.10.26, 10:00:00] Анна: Вопрос\n"
            "[28.10.26, 10:01:00] Острый ряд: \u200eЗвонок\n"
            "продолжение служебной строки\n"
        )
        self.assertEqual(parse(text), [("Анна", "Вопрос")])

    def test_lrm_not_at_body_start_does_not_skip_message(self):
        text = (
            "\u200e[28.10.26, 10:00:00] Анна: Прив\u200eет\n"
            "[28.10.26, 10:01:00] Острый ряд: Здравствуй\u200eте\n"
        )
        self.assertEqual(parse(text), [("Анна", "Привет"), ("Острый ряд", "Здравствуйте")])

    def test_lrm_after_colon_inside_body_does_not_skip_message(self):
        text = "[28.10.26, 10:01:00] Острый ряд: Итог: \u200eтекст\n"
        self.assertEqual(parse(text), [("Острый ряд", "Итог: текст")])

    def test_encryption_notice_without_lrm_is_skipped(self):
        for body in ("Сообщения и звонки защищены сквозным шифрованием. Подробнее.",
                     "Messages and calls are end-to-end encrypted. No one outside of this chat can read them."):
            with self.subTest(body=body[:20]):
                text = f"[28.10.26, 10:00:00] Острый ряд: {body}\n[28.10.26, 10:01:00] Анна: Привет\n"
                self.assertEqual(parse(text), [("Анна", "Привет")])

    # И3: заглушки удалённых и медиа

    def test_deleted_placeholders_with_trailing_dot_are_skipped(self):
        for body in ("Это сообщение удалено.", "This message was deleted.",
                     "You deleted this message.", "Вы удалили это сообщение."):
            with self.subTest(body=body):
                text = f"28.10.2026, 10:01 - Анна: {body}\n28.10.2026, 10:02 - Анна: Привет\n"
                self.assertEqual(parse(text), [("Анна", "Привет")])

    def test_new_media_placeholders_are_skipped(self):
        for body in ("GIF отсутствует", "документ отсутствует", "Contact card omitted",
                     "карточка контакта отсутствует"):
            with self.subTest(body=body):
                text = f"28.10.2026, 10:01 - Анна: {body}\n28.10.2026, 10:02 - Анна: Привет\n"
                self.assertEqual(parse(text), [("Анна", "Привет")])

    def test_file_attached_suffix_is_skipped(self):
        for body in ("PTT-20261028-WA0002.opus (файл добавлен)", "IMG-1.jpg (file attached)"):
            with self.subTest(body=body):
                text = f"28.10.2026, 10:01 - Анна: {body}\n28.10.2026, 10:02 - Анна: Привет\n"
                self.assertEqual(parse(text), [("Анна", "Привет")])

    def test_ordinary_text_near_placeholders_is_kept(self):
        for body in ("Добрый день.", "Вот ваш файл (file attached) спасибо", "Файл добавлен",
                     "Сообщение удалено в чате заказа"):
            with self.subTest(body=body):
                text = f"28.10.2026, 10:01 - Анна: {body}\n"
                self.assertEqual(parse(text), [("Анна", body)])


if __name__ == "__main__":
    unittest.main()
