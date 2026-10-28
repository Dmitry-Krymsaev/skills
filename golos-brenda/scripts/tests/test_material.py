import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from material import (  # noqa: E402
    CLIENT, MANAGER, Dialog, Msg, build, finish, render, resolve_roles,
)

ROLES = {"Анна": CLIENT, "Магазин": MANAGER}
RAW = [("Диалог", "", [("Анна", "a"), ("Магазин", "b"), ("Магазин", "c")])]


def dialogs(*replies_per_dialog):
    out = []
    for n in replies_per_dialog:
        msgs = []
        for i in range(n):
            msgs += [Msg(CLIENT, f"вопрос {i}"), Msg(MANAGER, f"ответ {i}")]
        out.append(Dialog("Диалог", "", msgs))
    return out


class Build(unittest.TestCase):
    def test_anonymizes_drops_and_merges(self):
        raw = [("Диалог", "", [
            ("Анна", "Здравствуйте, где заказ 123456?"),
            ("Магазин", "Добрый день, Анна!"),
            ("Магазин", "Посылка в пути."),
            ("Анна", "+7 916 123-45-67"),
            ("Анна", "   "),
        ])]
        self.assertEqual(build(raw, ROLES), [Dialog("Диалог", "", [
            Msg(CLIENT, "Здравствуйте, где заказ [номер]?"),
            Msg(MANAGER, "Добрый день, [имя]!\nПосылка в пути."),
        ])])

    def test_dialog_without_manager_is_dropped(self):
        raw = [("Диалог", "", [("Анна", "Есть кто?"), ("Магазин", "https://example.ru")])]
        self.assertEqual(build(raw, ROLES), [])

    def test_note_is_anonymized(self):
        raw = [("Отзыв", "+7 916 123-45-67", [("Анна", "Привет"), ("Магазин", "Здравствуйте")])]
        built = build(raw, ROLES)
        self.assertEqual(built[0].note, "[телефон]")
        self.assertIn("## Отзыв 1 · [телефон]\n", render(built, "отзывы"))
        self.assertNotIn("916", render(built, "отзывы"))

    def test_safe_note_survives(self):
        raw = [("Отзыв", "★5", [("Анна", "Привет"), ("Магазин", "Здравствуйте")]),
               ("Диалог", "", [("Анна", "Привет"), ("Магазин", "Здравствуйте")])]
        self.assertEqual([d.note for d in build(raw, ROLES)], ["★5", ""])


class Render(unittest.TestCase):
    def test_numbers_replies_across_dialogs(self):
        text = render(dialogs(1, 1), "Telegram")
        self.assertIn("Источник: Telegram. Диалогов: 2. Ответов менеджера: 2.", text)
        self.assertIn("## Диалог 1\n\nКлиент: вопрос 0\n[1] Менеджер: ответ 0", text)
        self.assertIn("## Диалог 2\n\nКлиент: вопрос 0\n[2] Менеджер: ответ 0", text)

    def test_note_in_heading(self):
        d = [Dialog("Отзыв", "★5", [Msg(CLIENT, "(без текста)"), Msg(MANAGER, "Спасибо!")])]
        self.assertIn("## Отзыв 1 · ★5\n", render(d, "отзывы WB / Ozon"))

    def test_no_replies_is_none(self):
        self.assertIsNone(render([], "Telegram"))

    def test_max_keeps_latest_replies(self):
        text = render(dialogs(2, 2), "Telegram", max_replies=3)
        self.assertIn("Ответов менеджера: 3 (с конца выгрузки, всего 4).", text)
        self.assertIn("## Диалог 1\n\nКлиент: вопрос 1\n[1] Менеджер: ответ 1", text)
        self.assertIn("[3] Менеджер: ответ 1", text)
        self.assertNotIn("[4]", text)

    def test_max_zero_means_all(self):
        self.assertIn("Ответов менеджера: 3.", render(dialogs(3), "Telegram", max_replies=0))

    def test_render_taken_note_used_as_is(self):
        dialogs = build([("Отзыв", "", [(CLIENT, "Привет"), (MANAGER, "Здравствуйте!")])],
                        {CLIENT: CLIENT, MANAGER: MANAGER})
        text = render(dialogs, "отзывы WB / Ozon", 0, taken="1 (свежие, из них 1-3★: 0; всего 5)")
        self.assertIn("Ответов менеджера: 1 (свежие, из них 1-3★: 0; всего 5).", text)
    def test_render_taken_ignores_max_replies(self):
        text = render(dialogs(2, 2), "Telegram", max_replies=1, taken="4 (отобраны заранее; всего 9)")
        self.assertIn("Ответов менеджера: 4 (отобраны заранее; всего 9).", text)
        self.assertIn("[4] Менеджер: ответ 1", text)
        self.assertNotIn("с конца выгрузки", text)

    def test_render_taken_without_replies_is_none(self):
        self.assertIsNone(render([], "Telegram", taken="0 (х)"))


class ParserHelp(unittest.TestCase):
    def test_max_help_mentions_freshest_for_reviews_with_date(self):
        from material import parser
        text = " ".join(parser("x").format_help().split())
        self.assertIn("сколько ответов менеджера взять (0 - все); у отзывов с колонкой даты - самые свежие", text)
        self.assertNotIn("с конца выгрузки", text)


class ResolveRoles(unittest.TestCase):
    def test_without_manager_lists_senders_and_stops(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            resolve_roles(RAW, [])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("Магазин - 2", err.getvalue())
        self.assertIn("Анна - 1", err.getvalue())

    def test_unknown_manager_stops(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            resolve_roles(RAW, ["Магазинн"])
        self.assertIn("Не нашёл отправителя: Магазинн", err.getvalue())

    def test_roles(self):
        self.assertEqual(resolve_roles(RAW, ["магазин"]), {"Анна": CLIENT, "Магазин": MANAGER})

    def _stop_output(self, n_senders, managers=()):
        """Отправитель i написал i+1 сообщений: у всех разное число, порядок самых частых однозначен."""
        raw = [("Диалог", "", [(f"Клиент{i:02d}", "текст") for i in range(n_senders)
                               for _ in range(i + 1)])]
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            resolve_roles(raw, list(managers))
        return err.getvalue()

    def test_sender_list_is_cut_to_ten_most_frequent(self):
        out = self._stop_output(15)
        rows = [ln for ln in out.splitlines() if re.fullmatch(r"  .+ - \d+", ln)]
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0], "  Клиент14 - 15")
        self.assertEqual(rows[-1], "  Клиент05 - 6")
        self.assertNotIn("Клиент04", out)
        self.assertNotIn("Клиент00", out)
        self.assertEqual(out.count("…и ещё"), 1)
        self.assertIn("  …и ещё 5\n", out)

    def test_ten_senders_are_all_shown_without_tail(self):
        out = self._stop_output(10)
        rows = [ln for ln in out.splitlines() if re.fullmatch(r"  .+ - \d+", ln)]
        self.assertEqual(len(rows), 10)
        self.assertNotIn("ещё", out)

    def test_eleven_senders_hide_exactly_one(self):
        out = self._stop_output(11)
        self.assertIn("  …и ещё 1\n", out)
        self.assertNotIn("Клиент00", out)

    def test_unknown_manager_message_and_cut_list_together(self):
        out = self._stop_output(12, ["Нет такого"])
        self.assertIn("Не нашёл отправителя: Нет такого\n", out)
        self.assertIn("Отправители в файле (сообщений):\n", out)
        self.assertIn("  …и ещё 2\n", out)
        self.assertIn('Укажите менеджеров: --manager "Имя"', out)


class Finish(unittest.TestCase):
    def test_none_creates_no_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "material.md")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(finish(None, str(out)), 1)
            self.assertFalse(out.exists())

    def test_writes_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "material.md")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(finish("текст\n", str(out)), 0)
            self.assertEqual(out.read_text(encoding="utf-8"), "текст\n")


class Final3bMax(unittest.TestCase):
    """Финал 3б, п. 7: --max - целое число от 0, отрицательное - ошибка argparse с кодом 2."""

    def test_negative_max_is_an_error(self):
        from material import parser
        for managers in (True, False):
            with self.subTest(managers=managers):
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                    parser("x", managers=managers).parse_args(["f.txt", "--max", "-3"])
                self.assertEqual(cm.exception.code, 2)
                self.assertIn("--max", err.getvalue())

    def test_non_numeric_max_gets_russian_message(self):
        # задача 21б: «--max abc» - то же русское сообщение, что у отрицательного, а не английское argparse
        from material import parser
        for value in ("abc", "1.5", "", "десять"):
            with self.subTest(value=value):
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                    parser("x").parse_args(["f.txt", "--max", value])
                self.assertEqual(cm.exception.code, 2)
                self.assertIn(f"нужно целое число от 0 и больше, получено «{value}»", err.getvalue())
                self.assertNotIn("invalid", err.getvalue())

    def test_negative_max_keeps_its_message(self):
        from material import parser
        for value in ("-1", "-3"):
            with self.subTest(value=value):
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit):
                    parser("x").parse_args(["f.txt", "--max", value])
                self.assertIn(f"нужно целое число от 0 и больше, получено «{value}»", err.getvalue())

    def test_zero_and_positive_max_are_kept(self):
        from material import parser
        self.assertEqual(parser("x").parse_args(["f.txt", "--max", "0"]).max, 0)
        self.assertEqual(parser("x").parse_args(["f.txt", "--max", "7"]).max, 7)
        self.assertEqual(parser("x").parse_args(["f.txt"]).max, 60)


if __name__ == "__main__":
    unittest.main()
