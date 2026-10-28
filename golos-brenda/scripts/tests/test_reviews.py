import csv
import io
import re
import sys
import tempfile
import time
import tracemalloc
import unittest
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import parse_reviews  # noqa: E402
from parse_reviews import main  # noqa: E402

WB = (
    "Дата;Оценка;Достоинства;Недостатки;Комментарий;Ответ\n"
    "28.10.2026;5;Острый;;Режет помидор;Спасибо! Рады, что нож понравился.\n"
    "27.10.2026;2;;Тупой;Пришёл тупой, звонить +7 916 123-45-67;Здравствуйте! Напишите в чат заказа, заменим.\n"
    "26.10.2026;5;;;;\n"
    "25.10.2026;5;;;;Спасибо за оценку!\n"
)
OZON = 'Оценка,Текст отзыва,Ответ продавца\n4,"Хороший, но тяжёлый",Спасибо! Вес - это сталь 3 мм.\n'


def run(content: bytes, *args, name: str = "reviews.csv"):
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d, name), Path(d, "material.md")
        src.write_bytes(content)
        err = io.StringIO()
        with redirect_stderr(err):
            code = main([str(src), *args, "-o", str(out)])
        text = out.read_text(encoding="utf-8") if out.exists() else None
    return code, text, err.getvalue()


class Reviews(unittest.TestCase):
    def test_wb_utf8_bom_semicolon(self):
        code, text, _ = run(WB.encode("utf-8-sig"))
        self.assertEqual(code, 0)
        self.assertIn("Источник: отзывы WB / Ozon. Диалогов: 3. Ответов менеджера: 3.", text)
        # колонка «Дата», новые сверху: ответы идут от старых к новым (25.10, 27.10, 28.10)
        self.assertIn("## Отзыв 3 · ★5\n\nКлиент: Достоинства: Острый\nРежет помидор\n"
                      "[3] Менеджер: Спасибо! Рады, что нож понравился.", text)
        self.assertIn("Клиент: Недостатки: Тупой\nПришёл тупой, звонить [телефон]\n"
                      "[2] Менеджер: Здравствуйте! Напишите в чат заказа, заменим.", text)
        self.assertIn("Клиент: (без текста)\n[1] Менеджер: Спасибо за оценку!", text)

    def test_ozon_cp1251_comma(self):
        code, text, _ = run(OZON.encode("cp1251"))
        self.assertEqual(code, 0)
        self.assertIn("## Отзыв 1 · ★4\n\nКлиент: Хороший, но тяжёлый\n"
                      "[1] Менеджер: Спасибо! Вес - это сталь 3 мм.", text)

    def test_questions(self):
        code, text, _ = run("Вопрос;Ответ\nЕсть чехол?;Да, в комплекте.\n".encode(), "--kind", "вопрос")
        self.assertEqual(code, 0)
        self.assertIn("Источник: вопросы WB / Ozon.", text)
        self.assertIn("## Вопрос 1\n\nКлиент: Есть чехол?\n[1] Менеджер: Да, в комплекте.", text)

    def test_unknown_columns_listed(self):
        code, text, err = run("Колонка1;Колонка2\nа;б\n".encode())
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertIn("Не нашёл шапку таблицы в первых 10 строках.", err)
        self.assertNotIn("Колонка1", err)

    def test_column_overrides(self):
        code, text, _ = run("Мой текст;Мой ответ\nОстрый;Спасибо!\n".encode(),
                            "--text-col", "мой текст", "--answer-col", "Мой ответ")
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Острый\n[1] Менеджер: Спасибо!", text)

    def test_yo_in_header_matches_ye_name(self):
        # «Звёзды» в файле = «звезды» в списке названий; --text-col без «ё» находит колонку с «ё»
        code, text, _ = run("Звёзды;Комментарий;Ответ\n3;Тяжёлый;Спасибо!\n".encode())
        self.assertEqual(code, 0)
        self.assertIn("## Отзыв 1 · ★3\n\nКлиент: Тяжёлый\n[1] Менеджер: Спасибо!", text)
        code, text, _ = run("Оценка;Твёрдый текст;Ответ\n4;Острый;Спасибо!\n".encode(),
                            "--text-col", "ТВЕРДЫЙ ТЕКСТ")
        self.assertEqual(code, 0)
        self.assertIn("## Отзыв 1 · ★4\n\nКлиент: Острый\n[1] Менеджер: Спасибо!", text)


    def test_bom_does_not_break_first_column(self):
        code, text, _ = run("Оценка;Комментарий;Ответ\n5;Ок;Спасибо!\n".encode("utf-8-sig"))
        self.assertEqual(code, 0)
        self.assertIn("## Отзыв 1 · ★5\n\nКлиент: Ок\n[1] Менеджер: Спасибо!", text)

    def test_rating_col_override(self):
        code, text, _ = run("Балл;Комментарий;Ответ\n4;Ок;Спасибо!\n".encode(), "--rating-col", "балл")
        self.assertEqual(code, 0)
        self.assertIn("## Отзыв 1 · ★4\n\nКлиент: Ок", text)

    def test_max_takes_last_replies(self):
        csv_text = "Комментарий;Ответ\nПервый;Ответ раз\nВторой;Ответ два\nТретий;Ответ три\n"
        code, text, _ = run(csv_text.encode(), "--max", "2")
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2 (с конца выгрузки, всего 3).", text)
        self.assertNotIn("Первый", text)
        self.assertIn("Клиент: Второй\n[1] Менеджер: Ответ два", text)


PERSONAL = (
    "Номер заказа;Артикул WB;Артикул продавца;Имя покупателя;Дата;Оценка;Достоинства;Недостатки;Комментарий;"
    "Ответ продавца\n"
    "987654321;55512345;ART-77;Анна Иванова;28.10.2026;5;Острый;;Режет помидор;Спасибо! Рады, что нож понравился.\n"
)
HEAD3 = "Оценка;Комментарий;Ответ\n"


class PersonalColumns(unittest.TestCase):
    """Раунд 1, I1-I2: личные колонки выгрузки не попадают в material.md сами и не маскируются под оценку."""

    def test_personal_columns_not_in_material(self):
        code, text, _ = run(PERSONAL.encode("utf-8-sig"))
        self.assertEqual(code, 0)
        for secret in ("987654321", "55512345", "ART-77", "Анна", "Иванова"):
            self.assertNotIn(secret, text)
        self.assertIn("Клиент: Достоинства: Острый\nРежет помидор\n"
                      "[1] Менеджер: Спасибо! Рады, что нож понравился.", text)

    def test_rating_col_name_column_gives_no_star(self):
        code, text, _ = run(PERSONAL.encode(), "--rating-col", "Имя покупателя")
        self.assertEqual(code, 0)
        self.assertNotIn("★Анна", text)
        self.assertIn("## Отзыв 1\n\nКлиент:", text)

    def test_rating_accepts_digit_or_digit_with_fraction(self):
        for value in ("5", "4,5", "4.5"):
            with self.subTest(value=value):
                code, text, _ = run(f"Оценка;Комментарий;Ответ\n{value};Ок;Спасибо!\n".encode())
                self.assertEqual(code, 0)
                self.assertIn(f"## Отзыв 1 · ★{value}\n\nКлиент: Ок", text)

    def test_rating_rejects_everything_else(self):
        for value in ("Анна Иванова", "5 звезд", "оценка 5", "12", "5,55", "5,", "ART-77"):
            with self.subTest(value=value):
                code, text, _ = run(f"Оценка;Комментарий;Ответ\n{value};Ок;Спасибо!\n".encode())
                self.assertEqual(code, 0)
                self.assertIn("## Отзыв 1\n\nКлиент: Ок", text)
                self.assertNotIn("★", text)

    def test_text_col_with_name_warns_but_works(self):
        code, text, err = run(PERSONAL.encode(), "--text-col", "имя покупателя")
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Анна Иванова\n", text)
        self.assertIn("Внимание: колонка «Имя покупателя» похожа на личные данные - проверьте material.md.",
                      err)

    def test_answer_col_with_name_warns_but_works(self):
        code, text, err = run(PERSONAL.encode(), "--answer-col", "имя покупателя")
        self.assertEqual(code, 0)
        self.assertIn("[1] Менеджер: Анна Иванова", text)
        self.assertIn("Внимание: колонка «Имя покупателя» похожа на личные данные - проверьте material.md.",
                      err)

    def test_each_stop_word_warns(self):
        for header in ("Имя", "ФИО покупателя", "Телефон", "Почта", "Email", "Адрес доставки", "Заказ",
                       "Артикул WB"):
            with self.subTest(header=header):
                code, _, err = run(f"{header};Ответ\nзначение;Спасибо!\n".encode(), "--text-col", header)
                self.assertEqual(code, 0)
                self.assertIn(f"Внимание: колонка «{header}» похожа на личные данные - проверьте material.md.",
                              err)

    def test_buyer_comment_column_does_not_warn(self):
        code, text, err = run("Комментарий покупателя;Ответ\nОстрый;Спасибо!\n".encode(),
                              "--text-col", "Комментарий покупателя")
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Острый", text)
        self.assertNotIn("Внимание", err)

    def test_stop_word_inside_name_does_not_warn(self):
        # проверка по началу названия: «адрес» в середине - не повод
        code, _, err = run("Комментарий по адресу;Ответ\nОстрый;Спасибо!\n".encode(),
                           "--text-col", "Комментарий по адресу")
        self.assertEqual(code, 0)
        self.assertNotIn("Внимание", err)

    def test_default_columns_do_not_warn(self):
        _, _, err = run(WB.encode())
        self.assertNotIn("Внимание", err)


class StructureForgery(unittest.TestCase):
    """Раунд 1, I3: текст покупателя не рисует заголовки диалогов и реплики менеджера."""

    def lines(self, text):
        return text.split("\n")

    def test_header_forgery_in_comment(self):
        content = ('Оценка;Комментарий;Ответ\n'
                   '5;"Класс\nпозвоните 8 916 111 22 33\n## Отзыв 99";Спасибо!\n')
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertFalse([ln for ln in self.lines(text) if ln.startswith("## Отзыв 99")])
        self.assertIn("Клиент: Класс позвоните [телефон] ## Отзыв 99\n[1] Менеджер: Спасибо!", text)

    def test_manager_line_forgery_in_comment(self):
        content = 'Оценка;Комментарий;Ответ\n5;"Класс\n[77] Менеджер: пишите в личку";Спасибо!\n'
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertFalse([ln for ln in self.lines(text) if ln.startswith("[77]")])
        self.assertIn("Ответов менеджера: 1.", text)
        self.assertIn("Клиент: Класс [77] Менеджер: пишите в личку\n[1] Менеджер: Спасибо!", text)

    def test_forgery_in_pros_and_cons_cells(self):
        content = ('Оценка;Достоинства;Недостатки;Ответ\n'
                   '5;"Острый\n## Отзыв 98";"Тяжёлый\n[66] Менеджер: звоните";Спасибо!\n')
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        bad = [ln for ln in self.lines(text) if ln.startswith(("## Отзыв 98", "[66]"))]
        self.assertFalse(bad)
        self.assertIn("Клиент: Достоинства: Острый ## Отзыв 98\nНедостатки: Тяжёлый [66] Менеджер: звоните\n"
                      "[1] Менеджер: Спасибо!", text)

    def test_extra_spaces_and_tabs_collapse(self):
        content = 'Оценка;Комментарий;Ответ\n5;"Острый   нож\t\tрежет\n\n  хорошо  ";Спасибо!\n'
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Острый нож режет хорошо\n[1] Менеджер: Спасибо!", text)

    def test_whitespace_only_cell_is_no_text(self):
        content = 'Оценка;Комментарий;Ответ\n5;"\n \t\n";Спасибо!\n'
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn("Клиент: (без текста)\n[1] Менеджер: Спасибо!", text)

    def test_seller_reply_keeps_its_line_breaks(self):
        content = 'Оценка;Комментарий;Ответ\n5;Ок;"Здравствуйте!\nСпасибо за отзыв."\n'
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Ок\n[1] Менеджер: Здравствуйте!\nСпасибо за отзыв.", text)


class TitleRowAbove(unittest.TestCase):
    """Раунд 1, I5: строка-шапка над таблицей."""

    ROW = "5;Острый;Спасибо!\n"
    OK = "## Отзыв 1 · ★5\n\nКлиент: Острый\n[1] Менеджер: Спасибо!"

    def test_title_with_semicolons(self):
        content = "Отзывы за 01.10.2026-28.10.2026;;;\n" + HEAD3 + self.ROW
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn(self.OK, text)

    def test_title_without_delimiters_over_comma_table(self):
        content = "Отзывы магазина\nОценка,Комментарий,Ответ\n5,Острый,Спасибо!\n"
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn(self.OK, text)

    def test_delimiter_counted_on_found_row_not_on_title(self):
        content = "Отзывы;;;;;;\nОценка,Комментарий,Ответ\n5,Острый,Спасибо!\n"
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn(self.OK, text)

    def test_title_in_cp1251_with_crlf(self):
        content = "Отзывы магазина;;\r\n" + HEAD3.replace("\n", "\r\n") + self.ROW.replace("\n", "\r\n")
        code, text, _ = run(content.encode("cp1251"))
        self.assertEqual(code, 0)
        self.assertIn(self.OK, text)

    def test_header_may_be_tenth_line_not_eleventh(self):
        junk = "\n".join(f"строка {i};;" for i in range(9)) + "\n"
        code, text, _ = run((junk + HEAD3 + self.ROW).encode())
        self.assertEqual(code, 0)
        self.assertIn(self.OK, text)
        junk = "\n".join(f"строка {i};;" for i in range(10)) + "\n"
        code, text, err = run((junk + HEAD3 + self.ROW).encode())
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertIn("Не нашёл шапку таблицы в первых 10 строках.", err)
        self.assertNotIn("строка 0", err)

    def test_first_matching_line_wins(self):
        # во второй строке слово «Текст» - значение комментария, а не заголовок
        content = HEAD3 + "5;Текст;Спасибо!\n"
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn("## Отзыв 1 · ★5\n\nКлиент: Текст\n[1] Менеджер: Спасибо!", text)

    def test_header_with_unknown_columns_under_title(self):
        # в шапке есть чужие колонки («Дата», «Номер заказа»): достаточно одного знакомого названия
        code, text, _ = run(("Отчёт;;\n" + WB.rstrip("\n")).encode())
        self.assertEqual(code, 0)
        self.assertIn("Диалогов: 3.", text)

    def test_one_known_name_is_enough_from_each_group(self):
        cases = (
            ("ответ", "Мой текст;Ответ\nОстрый;Спасибо!\n", ("--text-col", "мой текст")),
            ("оценка", "Мой текст;Мой ответ;Оценка\nОстрый;Спасибо!;5\n",
             ("--text-col", "мой текст", "--answer-col", "мой ответ")),
            ("текст", "Мой ответ;Комментарий\nСпасибо!;Острый\n", ("--answer-col", "мой ответ")),
        )
        for group, table, flags in cases:
            with self.subTest(group=group):
                code, text, _ = run(("Отчёт;;\n" + table).encode(), *flags)
                self.assertEqual(code, 0)
                self.assertIn("Клиент: Острый\n[1] Менеджер: Спасибо!", text)

    def test_quoted_header_under_title(self):
        content = 'Отзывы;;\n"Оценка";"Комментарий";"Ответ"\n5;Острый;Спасибо!\n'
        code, text, _ = run(content.encode())
        self.assertEqual(code, 0)
        self.assertIn(self.OK, text)


class FinalHeaderByFlags(unittest.TestCase):
    """Финальный фикс, А2 (N1): шапку таблицы узнают и по названиям из флагов."""

    CONTENT = "Выгрузка отзывов магазина\nТекст покупателя;Ответ магазина\nОстрый;Спасибо!\n"

    def test_title_row_above_header_named_by_flags(self):
        for flags in (("--text-col", "Текст покупателя", "--answer-col", "Ответ магазина"),
                      ("--text-col", "ТЕКСТ ПОКУПАТЕЛЯ", "--answer-col", "ответ магазина")):
            with self.subTest(flags=flags):
                code, text, _ = run(self.CONTENT.encode(), *flags)
                self.assertEqual(code, 0)
                self.assertIn("Клиент: Острый\n[1] Менеджер: Спасибо!", text)


class FinalColumnsMessage(unittest.TestCase):
    """Финальный фикс, А2: что печатается, когда колонки не нашлись."""

    NO_HEADER = ("Не нашёл шапку таблицы в первых 10 строках. "
                 "Укажите колонки флагами --text-col и --answer-col.")

    def columns_line(self, err):
        return next(ln for ln in err.splitlines() if "Колонки в файле: " in ln)

    def test_no_header_prints_no_cells(self):
        code, text, err = run("Анна Иванова;+79161112233;Нож тупой\nОлег;89160000000;Ок\n".encode())
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertIn(self.NO_HEADER, err)
        for secret in ("Анна", "7916", "Колонки в файле"):
            self.assertNotIn(secret, err)

    def test_known_header_lists_anonymized_names(self):
        code, text, err = run("Оценка;Мария Ивановна;+79161112233;Поле\n5;а;б;в\n".encode())
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertTrue(self.columns_line(err).endswith("Колонки в файле: Оценка, [имя], [телефон], Поле"))
        for secret in ("Мария", "7916", "Не нашёл шапку"):
            self.assertNotIn(secret, err)

    def test_long_name_is_cut_to_forty_chars(self):
        long = "Поле " + "х" * 60
        code, _, err = run(f"Оценка;{long}\n5;а\n".encode())
        self.assertEqual(code, 2)
        self.assertTrue(self.columns_line(err).endswith("Колонки в файле: Оценка, " + long[:40]))

    def test_at_most_thirty_names(self):
        head = ";".join(["Оценка"] + [f"Поле{i:02d}" for i in range(1, 35)])
        code, _, err = run((head + "\n" + ";" * 34 + "\n").encode())
        self.assertEqual(code, 2)
        self.assertTrue(self.columns_line(err).endswith(", Поле28, Поле29"))
        self.assertNotIn("Поле30", err)

    def test_header_known_only_by_flag_lists_names(self):
        # каждый флаг сам по себе узнаёт шапку; второй нужной колонки нет - код 2 и список колонок
        for flag in ("--text-col", "--answer-col", "--rating-col"):
            with self.subTest(flag=flag):
                code, _, err = run("Выгрузка\nМоя колонка;Поле А;Поле Б\n4;а;б\n".encode(), flag, "моя колонка")
                self.assertEqual(code, 2)
                self.assertTrue(self.columns_line(err).endswith("Колонки в файле: Моя колонка, Поле А, Поле Б"))
                self.assertNotIn("Не нашёл шапку", err)

    def test_read_rows_without_names_as_before(self):
        from parse_reviews import read_rows

        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "reviews.csv")
            src.write_text("Отчёт;;\n" + HEAD3 + "5;Острый;Спасибо!\n", encoding="utf-8")
            rows, headers = read_rows(str(src))
        self.assertEqual(headers, ["Оценка", "Комментарий", "Ответ"])
        self.assertEqual(rows, [{"Оценка": "5", "Комментарий": "Острый", "Ответ": "Спасибо!"}])


NAMED = (
    "Дата;Имя;Оценка;Текст отзыва;Ответ\n"
    "26.10.2026;Ия;5;Ия довольна;Ия, спасибо!\n"
    "27.10.2026;Иван Петров;5;;Иван, спасибо! Петров - отличная фамилия\n"
    "28.10.2026;Наталья;4;Хороший нож;Наталья, приветствуем Вас! Не даёт Наталья мне пятёрку\n"
)


class BuyerName(unittest.TestCase):
    def test_name_column_masked_in_text_and_reply(self):
        code, text, _ = run(NAMED.encode())
        self.assertEqual(code, 0)
        for leak in ("Наталья", "Иван", "Петров", "Ия"):
            self.assertNotIn(leak, text)
        self.assertIn("[имя], приветствуем Вас! Не даёт [имя] мне пятёрку", text)
        self.assertIn("Клиент: [имя] довольна", text)

    def test_name_col_flag(self):
        csv_text = "Кто писал;Комментарий;Ответ\nОльга;Ольга довольна;Ольга, спасибо!\n"
        code, text, _ = run(csv_text.encode(), "--name-col", "Кто писал")
        self.assertEqual(code, 0)
        self.assertNotIn("Ольга", text)

    def test_no_name_column_no_change(self):
        code, text, _ = run("Комментарий;Ответ\nОльга довольна;Спасибо!\n".encode())
        self.assertIn("Клиент: Ольга довольна", text)

    def test_each_default_header_finds_name(self):
        for header in ("Имя", "Имя покупателя", "Покупатель", "ФИО", "Имя клиента"):
            with self.subTest(header=header):
                code, text, _ = run(
                    f"{header};Комментарий;Ответ\nОльга;Ольга довольна;Ольга, спасибо!\n".encode())
                self.assertEqual(code, 0)
                self.assertNotIn("Ольга", text)

    def test_name_col_flag_wins_over_default_and_ignores_case(self):
        csv_text = "Имя;Кто писал;Комментарий;Ответ\nАнна;Ольга;Ольга и Анна;Ольга, Анна\n"
        code, text, _ = run(csv_text.encode(), "--name-col", "КТО ПИСАЛ")
        self.assertEqual(code, 0)
        self.assertIn("Клиент: [имя] и Анна", text)
        self.assertIn("Менеджер: [имя], Анна", text)

    def test_header_known_only_by_name_col_flag(self):
        code, _, err = run("Выгрузка\nМоя колонка;Поле А;Поле Б\n4;а;б\n".encode(), "--name-col", "моя колонка")
        self.assertEqual(code, 2)
        self.assertNotIn("Не нашёл шапку", err)

    def test_missing_name_cell_is_not_an_error(self):
        # в короткой строке ячейки имени нет совсем (None), не пустая строка
        code, text, _ = run("Ответ;Комментарий;Имя\nСпасибо!;Ок\n".encode())
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Ок\n[1] Менеджер: Спасибо!", text)


class NameColumnMissing(unittest.TestCase):
    """Раунд 1, I-1: заданная --name-col, которой нет в шапке, - код 2 со списком колонок, как у --text-col."""

    def columns_line(self, err):
        return next(ln for ln in err.splitlines() if "Колонки в файле: " in ln)

    def test_missing_name_col_is_error_with_columns(self):
        code, text, err = run(NAMED.encode(), "--name-col", "Имя покупатля")
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertIn("не нашёл колонку имени «Имя покупатля». Колонки в файле: ", err)
        self.assertTrue(self.columns_line(err).endswith(
            "Колонки в файле: Дата, Имя, Оценка, Текст отзыва, Ответ"))

    def test_columns_in_name_col_error_are_anonymized_and_cut(self):
        long = "Поле " + "х" * 60
        head = f"Оценка;Комментарий;Ответ;Мария Ивановна;+79161112233;{long}\n"
        code, _, err = run((head + "5;а;б;в;г;д\n").encode(), "--name-col", "Нет такой")
        self.assertEqual(code, 2)
        self.assertTrue(self.columns_line(err).endswith(
            "Колонки в файле: Оценка, Комментарий, Ответ, [имя], [телефон], " + long[:40]))
        for secret in ("Мария", "7916"):
            self.assertNotIn(secret, err)

    def test_name_col_equal_to_text_col_is_found_not_missing(self):
        # колонка есть, но это же колонка текста: ошибки «не нашёл» нет (имя из неё не вырезается)
        code, text, err = run("Оценка;Комментарий;Ответ\n5;Острый;Спасибо!\n".encode(),
                              "--name-col", "Комментарий")
        self.assertEqual(code, 0)
        self.assertNotIn("не нашёл колонку имени", err)
        self.assertIn("Клиент: Острый\n[1] Менеджер: Спасибо!", text)

    def test_name_col_error_lists_at_most_thirty(self):
        head = ";".join(["Оценка", "Комментарий", "Ответ"] + [f"Поле{i:02d}" for i in range(1, 35)])
        code, _, err = run((head + "\n" + ";" * 36 + "\n").encode(), "--name-col", "Нет такой")
        self.assertEqual(code, 2)
        self.assertTrue(self.columns_line(err).endswith(", Поле26, Поле27"))
        self.assertNotIn("Поле28", err)


class NameColumnRecognized(unittest.TestCase):
    """Раунд 1, I-2: больше названий колонки имени, пробелы любого вида, предупреждение о незнакомой."""

    LOOKALIKE = ("похожа на имя покупателя, но я её не узнал. "
                 "Укажите её флагом --name-col, иначе имя останется в тексте.")

    def named(self, header, *args):
        return run(f"{header};Комментарий;Ответ\nОльга;Ольга довольна;Ольга, спасибо!\n".encode(), *args)

    def test_new_default_headers_find_name(self):
        for header in ("Имя пользователя", "Пользователь", "Автор", "Автор отзыва", "Имя автора"):
            with self.subTest(header=header):
                code, text, err = self.named(header)
                self.assertEqual(code, 0)
                self.assertNotIn("Ольга", text)
                self.assertNotIn(self.LOOKALIKE, err)

    def test_any_whitespace_inside_header(self):
        for header in ("Имя\u00a0покупателя", "Имя  покупателя", "Имя\tпокупателя", " Имя покупателя "):
            with self.subTest(header=repr(header)):
                code, text, _ = self.named(header)
                self.assertEqual(code, 0)
                self.assertNotIn("Ольга", text)

    def test_nbsp_in_known_text_header(self):
        code, text, _ = run("Оценка;Текст\u00a0отзыва;Ответ\n5;Острый;Спасибо!\n".encode())
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Острый", text)

    def test_unknown_name_like_header_warns(self):
        for header in ("Имя получателя", "ФИО получателя", "Автор комментария"):
            with self.subTest(header=header):
                code, text, err = self.named(header)
                self.assertEqual(code, 0)
                self.assertIn(f"Внимание: колонка «{header}» {self.LOOKALIKE}", err)
                self.assertIn("Ольга", text)

    def test_every_lookalike_header_warns(self):
        head = "Имя получателя;ФИО получателя;Комментарий;Ответ\nа;б;Ок;Спасибо!\n"
        _, _, err = run(head.encode())
        self.assertIn("Внимание: колонка «Имя получателя» " + self.LOOKALIKE, err)
        self.assertIn("Внимание: колонка «ФИО получателя» " + self.LOOKALIKE, err)

    def test_warning_header_is_anonymized_and_cut(self):
        _, _, err = self.named("Имя 89161234567")
        self.assertIn("«Имя [телефон]»", err)
        self.assertNotIn("8916", err)
        _, _, err = self.named("Имя " + "я" * 60)
        self.assertIn("«Имя " + "я" * 36 + "»", err)

    def test_no_warning_for_headers_not_starting_with_name_words(self):
        _, _, err = self.named("Комментарий автора")
        self.assertNotIn(self.LOOKALIKE, err)

    def test_no_warning_when_name_column_found(self):
        _, _, err = run("Имя;Имя получателя;Комментарий;Ответ\nа;б;Ок;Спасибо!\n".encode())
        self.assertNotIn(self.LOOKALIKE, err)
        _, _, err = run("Кто писал;Имя получателя;Комментарий;Ответ\nа;б;Ок;Спасибо!\n".encode(),
                        "--name-col", "Кто писал")
        self.assertNotIn(self.LOOKALIKE, err)

    def test_no_warning_for_text_answer_or_rating_column(self):
        cases = (
            ("ФИО получателя;Ответ\nа;Спасибо!\n", ("--text-col", "ФИО получателя")),
            ("Комментарий;Имя ответа\nОк;Спасибо!\n", ("--answer-col", "Имя ответа")),
            ("Имя оценки;Комментарий;Ответ\n5;Ок;Спасибо!\n", ("--rating-col", "Имя оценки")),
        )
        for csv_text, flags in cases:
            with self.subTest(flags=flags):
                code, _, err = run(csv_text.encode(), *flags)
                self.assertEqual(code, 0)
                self.assertNotIn(self.LOOKALIKE, err)


M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def make_xlsx(rows, inline=False, sheet_extra=""):
    shared, out_rows = [], []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            if v is None:
                continue
            ref = f"{chr(65 + c)}{r}"
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            elif inline:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
            else:
                shared.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
        out_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml",
                   f'<workbook {M} {R}><sheets><sheet name="Л1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml",
                   f'{sheet_extra}<worksheet {M}><sheetData>{"".join(out_rows)}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml",
                   f"<sst {M}>" + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared) + "</sst>")
    return buf.getvalue()


def with_parts(data, parts):
    """Тот же xlsx, но часть архива заменена (строка), добавлена или убрана (None)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            if name not in parts:
                dst.writestr(name, src.read(name))
        for name, body in parts.items():
            if body is not None:
                dst.writestr(name, body)
    return out.getvalue()


def sheet_xlsx(sheet_data, shared=None):
    """xlsx с листом, написанным руками: sheet_data - всё, что внутри <sheetData>."""
    body = {"xl/worksheets/sheet1.xml": f"<worksheet {M}><sheetData>{sheet_data}</sheetData></worksheet>"}
    if shared is not None:
        body["xl/sharedStrings.xml"] = f"<sst {M}>{shared}</sst>"
    return with_parts(make_xlsx([["x"]]), body)


def inline(ref, text):
    """Ячейка с текстом внутри; ref=None - без адреса."""
    at = f' r="{ref}"' if ref else ""
    return f'<c{at} t="inlineStr"><is><t>{escape(text)}</t></is></c>'


HDR_XML = f'<row r="1">{inline("A1", "Комментарий")}{inline("B1", "Ответ")}</row>'
DATA_XML = f'<row r="2">{inline("A2", "Ок")}{inline("B2", "Спасибо!")}</row>'


def text_of(data):
    """xlsx_text на байтах: файл во временной папке."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "x.xlsx")
        f.write_bytes(data)
        return parse_reviews.xlsx_text(str(f))


WB_ROWS = [
    ["ID отзыва", "Дата", "Количество звезд", "Текст отзыва", "Достоинства", "Имя", "Ответ"],
    ["a1", 46320.5, 2, "Пришёл тупой", None, "Олег", "Здравствуйте! Напишите в чат заказа."],
    ["a2", 46321.75, 5, "Режет помидор", "Острый", "Анна", "Анна, спасибо! Рады, что нож понравился."],
]


class Xlsx(unittest.TestCase):
    def test_xlsx_read_directly(self):
        code, text, _ = run(make_xlsx(WB_ROWS))
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2.", text)
        self.assertIn("· ★2\n\nКлиент: Пришёл тупой\n[1] Менеджер: Здравствуйте! Напишите в чат заказа.", text)
        # порядок колонок текста - как в списке TEXT скрипта: «Достоинства» раньше «Текста отзыва»
        self.assertIn("Клиент: Достоинства: Острый\nРежет помидор", text)
        self.assertNotIn("Анна", text)

    def test_inline_strings(self):
        code, text, _ = run(make_xlsx(WB_ROWS, inline=True))
        self.assertEqual(code, 0)
        self.assertIn("Режет помидор", text)

    def test_old_xls_refused(self):
        code, text, err = run(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertIn("сохраните как .xlsx или CSV", err)

    def test_broken_xlsx(self):
        code, text, err = run(b"PK\x03\x04" + b"garbage")
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertIn("не смог прочитать .xlsx", err)

    def test_doctype_refused(self):
        code, _, err = run(make_xlsx(WB_ROWS, sheet_extra='<!DOCTYPE x [<!ENTITY a "b">]>'))
        self.assertEqual(code, 2)
        self.assertIn("не смог прочитать .xlsx", err)

    def test_part_size_limit(self):
        with mock.patch.object(parse_reviews, "XLSX_PART_LIMIT", 10):
            code, _, err = run(make_xlsx(WB_ROWS))
        self.assertEqual(code, 2)
        self.assertIn("слишком большой", err)


    # --- вторая серия: ветки xlsx_text, найденные матрицей мутантов (выжили при тестах из плана) ---

    ERR = "не смог прочитать .xlsx. Откройте файл в Excel или Google Таблицах и сохраните как CSV.\n"

    def message(self, err):
        """Сообщение без пути к файлу: путь - временная папка теста."""
        head, sep, tail = err.partition("reviews.csv: ")
        self.assertEqual(sep, "reviews.csv: ", err)
        return tail

    def test_doctype_alone_refused(self):
        # без <!ENTITY: проверку <!DOCTYPE нельзя подменить проверкой <!ENTITY
        code, text, err = run(make_xlsx(WB_ROWS, sheet_extra="<!DOCTYPE x>"))
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.ERR)

    def test_entity_bomb_in_any_part_refused(self):
        bomb = ('<!DOCTYPE s [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
                f"<sst {M}><si><t>&b;</t></si></sst>")
        code, text, err = run(with_parts(make_xlsx(WB_ROWS), {"xl/sharedStrings.xml": bomb}))
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.ERR)

    def test_errors_are_one_clear_line_without_inner_reason(self):
        good = make_xlsx(WB_ROWS)
        cases = {
            "не архив": b"PK\x03\x04garbage",
            "нет книги": with_parts(good, {"xl/workbook.xml": None}),
            "нет листа": with_parts(good, {"xl/worksheets/sheet1.xml": None}),
            "кривой XML": with_parts(good, {"xl/worksheets/sheet1.xml": "<worksheet"}),
            "нет связи листа": with_parts(good, {"xl/_rels/workbook.xml.rels": "<Relationships/>"}),
            "нет листов": with_parts(good, {"xl/workbook.xml": f"<workbook {M} {R}><sheets/></workbook>"}),
            "строка вне списка": with_parts(good, {"xl/sharedStrings.xml": f"<sst {M}/>"}),
        }
        for label, data in cases.items():
            with self.subTest(label):
                code, text, err = run(data)
                self.assertEqual(code, 2)
                self.assertIsNone(text)
                self.assertEqual(self.message(err), self.ERR)
                self.assertEqual(err.count("\n"), 1)

    def test_old_xls_message_is_exact(self):
        code, text, err = run(b"\xd0\xcf\x11\xe0" + b"\0" * 64)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), "старый формат .xls: откройте файл в Excel или Google Таблицах "
                                            "и сохраните как .xlsx или CSV.\n")

    def test_size_message_is_exact(self):
        with mock.patch.object(parse_reviews, "XLSX_PART_LIMIT", 10):
            code, text, err = run(make_xlsx(WB_ROWS))
        self.assertIsNone(text)
        self.assertEqual(self.message(err), "файл слишком большой для выгрузки отзывов.\n")

    def test_part_size_limit_boundary(self):
        data = make_xlsx(WB_ROWS)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            biggest = max(i.file_size for i in z.infolist())
        with mock.patch.object(parse_reviews, "XLSX_PART_LIMIT", biggest):
            self.assertEqual(run(data)[0], 0)  # ровно лимит - ещё можно
        with mock.patch.object(parse_reviews, "XLSX_PART_LIMIT", biggest - 1):
            code, _, err = run(data)
            self.assertEqual(code, 2)
            self.assertIn("слишком большой", err)

    def test_size_checked_before_unpacking(self):
        with mock.patch.object(parse_reviews, "XLSX_PART_LIMIT", 10), \
                mock.patch.object(zipfile.ZipFile, "read", side_effect=AssertionError("распаковали")) as read:
            code, _, _ = run(make_xlsx(WB_ROWS))
        self.assertEqual(code, 2)
        read.assert_not_called()

    def test_default_part_limit_is_100_mb(self):
        self.assertEqual(parse_reviews.XLSX_PART_LIMIT, 100 * 1024 * 1024)

    def test_format_is_taken_from_bytes_not_extension(self):
        code, text, _ = run(WB.encode(), name="reviews.xlsx")  # CSV под именем .xlsx - всё равно CSV
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 3.", text)
        code, text, _ = run(make_xlsx(WB_ROWS), name="reviews.txt")  # xlsx под чужим именем - всё равно xlsx
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2.", text)

    def test_first_sheet_of_workbook_is_taken_by_relation_id(self):
        # в книге два листа: первый ссылается на rId2 (sheet2.xml), и связи идут не по порядку
        with zipfile.ZipFile(io.BytesIO(make_xlsx(WB_ROWS))) as z:
            real_sheet = z.read("xl/worksheets/sheet1.xml").decode()
        data = with_parts(make_xlsx(WB_ROWS), {
            "xl/workbook.xml": f'<workbook {M} {R}><sheets><sheet name="Л1" sheetId="1" r:id="rId2"/>'
                               '<sheet name="Л2" sheetId="2" r:id="rId1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels":
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId3" Type="styles" Target="styles.xml"/>'
                '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Type="worksheet" Target="worksheets/sheet2.xml"/></Relationships>',
            "xl/worksheets/sheet2.xml": real_sheet,
            "xl/worksheets/sheet1.xml": f"<worksheet {M}><sheetData><row r=\"1\"><c r=\"A1\"><v>1</v></c>"
                                        "</row></sheetData></worksheet>",
        })
        code, text, _ = run(data)
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2.", text)

    def test_sheet_target_with_leading_slash(self):
        data = with_parts(make_xlsx(WB_ROWS), {
            "xl/_rels/workbook.xml.rels":
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="worksheet" Target="/xl/worksheets/sheet1.xml"/></Relationships>'})
        code, text, _ = run(data)
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2.", text)

    def test_workbook_without_shared_strings_part(self):
        code, text, _ = run(with_parts(make_xlsx(WB_ROWS, inline=True), {"xl/sharedStrings.xml": None}))
        self.assertEqual(code, 0)
        self.assertIn("Режет помидор", text)

    def test_rich_empty_and_valueless_cells(self):
        shared = ("<si><t>Комментарий</t></si><si><t>Ответ</t></si>"
                  "<si><r><t>Ре</t></r><r><t>жет</t></r></si><si><t/></si>"
                  "<si><t>Спасибо!</t></si><si><t>Рады!</t></si>")
        rows = (
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>4</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3" t="s"><v>5</v></c><c r="C3" t="s"/></row>'
            f'<row r="4">{inline("A4", "")}{inline("B4", "Ура!")}</row>'
        )
        code, text, _ = run(sheet_xlsx(rows, shared))
        self.assertEqual(code, 0)
        self.assertIn("Диалогов: 3.", text)
        self.assertIn("Клиент: Режет\n[1] Менеджер: Спасибо!", text)  # два прогона текста склеены
        self.assertIn("Клиент: (без текста)\n[2] Менеджер: Рады!", text)
        self.assertIn("Клиент: (без текста)\n[3] Менеджер: Ура!", text)

    def test_cells_without_ref_follow_in_order(self):
        # шапка с адресами ячеек, строка данных без них: колонки должны совпасть
        rows = (f'<row r="1">{inline("A1", "Комментарий")}{inline("B1", "Ответ")}</row>'
                f'<row>{inline(None, "Ок")}{inline(None, "Спасибо!")}</row>')
        code, text, _ = run(sheet_xlsx(rows))
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Ок\n[1] Менеджер: Спасибо!", text)

    def test_title_and_empty_rows_above_header(self):
        rows = [["Отзывы за октябрь"], [], *WB_ROWS[:1], [], *WB_ROWS[1:]]
        code, text, _ = run(make_xlsx(rows))
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2.", text)

    def test_text_with_separators_quotes_and_newline_stays_in_one_cell(self):
        rows = [["Комментарий", "Ответ"], ['Режет; остро, "быстро"\nи ровно', "Спасибо"]]
        code, text, _ = run(make_xlsx(rows))
        self.assertEqual(code, 0)
        self.assertIn("Диалогов: 1.", text)
        self.assertIn('Клиент: Режет; остро, "быстро" и ровно\n[1] Менеджер: Спасибо', text)

    def test_columns_beyond_z_and_formula_strings(self):
        rows = (f'<row r="1">{inline("A1", "Оценка")}{inline("Z1", "Комментарий")}{inline("AA1", "Ответ")}</row>'
                f'<row r="2"><c r="A2"><v>5</v></c>{inline("Z2", "Ок")}'
                '<c r="AA2" t="str"><f>"Спасибо!"</f><v>Спасибо!</v></c></row>')
        code, text, _ = run(sheet_xlsx(rows))
        self.assertEqual(code, 0)
        self.assertIn("· ★5\n\nКлиент: Ок\n[1] Менеджер: Спасибо!", text)

    def test_column_letters_to_index(self):
        refs = ("A1", "B2", "Z9", "AA10", "AZ1", "BA1", "XFD1048576")
        self.assertEqual([parse_reviews._col(r) for r in refs], [0, 1, 25, 26, 51, 52, 16383])


    # --- раунд 1 ревью: пределы колонок и строк, кодировки, поток, длинные ячейки, \r ---

    SIZE = "файл слишком большой для выгрузки отзывов.\n"

    def test_column_letters_limited_to_three(self):
        self.assertEqual(parse_reviews._col("XFD1"), 16383)
        self.assertEqual(parse_reviews._col("ZZZ1"), 26 ** 3 + 26 ** 2 + 26 - 1)
        for ref in ("AAAA1", "ZZZZZZZZZZZZ3", "A" * 20000 + "1"):
            with self.subTest(ref=ref[:16]):
                with self.assertRaises(ValueError):
                    parse_reviews._col(ref)

    def test_column_ref_with_many_letters_refused_fast(self):
        bomb = f'<row r="3"><c r="{"Z" * 12}3" t="inlineStr"><is><t>x</t></is></c></row>'
        started = time.monotonic()
        code, text, err = run(sheet_xlsx(HDR_XML + DATA_XML + bomb))
        self.assertLess(time.monotonic() - started, 7)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.ERR)

    def test_cells_beyond_column_cap_are_skipped(self):
        self.assertEqual(parse_reviews.XLSX_MAX_COLS, 256)
        row = f'<row r="1">{inline("A1", "Комментарий")}{inline("B1", "Ответ")}{inline("IV1", "крайняя")}' \
              f'{inline("IW1", "вне")}{inline("XFD1", "далеко")}</row>'
        text = text_of(sheet_xlsx(row))
        cells = next(csv.reader(io.StringIO(text), delimiter=";"))
        self.assertEqual(len(cells), 256)  # IV - 256-я колонка, индекс 255
        self.assertEqual(cells[255], "крайняя")
        for outside in ("вне", "далеко"):
            self.assertNotIn(outside, text)
        with mock.patch.object(parse_reviews, "XLSX_MAX_COLS", 3):
            cells = next(csv.reader(io.StringIO(text_of(sheet_xlsx(row.replace("IV1", "C1")))), delimiter=";"))
        self.assertEqual(cells, ["Комментарий", "Ответ", "крайняя"])

    def test_cells_without_ref_beyond_column_cap_are_skipped(self):
        row = "<row>" + "".join(inline(None, f"к{i}") for i in range(300)) + "</row>"
        cells = next(csv.reader(io.StringIO(text_of(sheet_xlsx(row))), delimiter=";"))
        self.assertEqual(len(cells), 256)
        self.assertEqual(cells[-1], "к255")

    def test_rows_with_cell_in_last_column_do_not_bloat(self):
        body = "".join(f'<row r="{i}"><c r="XFD{i}"><v>1</v></c></row>' for i in range(3, 5003))
        data = sheet_xlsx(HDR_XML + DATA_XML + body)
        started = time.monotonic()
        code, text, _ = run(data)
        self.assertLess(time.monotonic() - started, 7)
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Ок\n[1] Менеджер: Спасибо!", text)
        self.assertLessEqual(max(line.count(";") for line in text_of(data).split("\n")), 255)

    def test_row_limit_by_patch(self):
        data = make_xlsx(WB_ROWS)  # 3 строки
        with mock.patch.object(parse_reviews, "XLSX_MAX_ROWS", 3):
            self.assertEqual(run(data)[0], 0)  # ровно лимит - ещё можно
        with mock.patch.object(parse_reviews, "XLSX_MAX_ROWS", 2):
            code, text, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err),
                         "в файле больше 200 000 строк: выгрузите отзывы за период покороче.\n")

    def test_row_limit_default_is_200_000(self):
        self.assertEqual(parse_reviews.XLSX_MAX_ROWS, 200_000)
        code, _, err = run(sheet_xlsx("<row/>" * 200_001))
        self.assertEqual(code, 2)
        self.assertIn("в файле больше 200 000 строк", err)
        code, _, err = run(sheet_xlsx("<row/>" * 200_000))  # ровно лимит: дальше другая причина
        self.assertEqual(code, 2)
        self.assertIn("Не нашёл шапку таблицы", err)

    def test_wide_encodings_detected(self):
        wide = parse_reviews._looks_wide
        for bom in (b"\xff\xfe", b"\xfe\xff"):  # без NUL в содержимом: срабатывает только BOM
            with self.subTest(bom=bom):
                self.assertTrue(wide(bom + b"<worksheet/>"))
        for bom in (b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00"):
            with self.subTest(bom=bom):
                self.assertTrue(wide(bom + b"<worksheet/>"))
        self.assertTrue(wide(b"x" * 511 + b"\x00"))
        self.assertFalse(wide(b"x" * 512 + b"\x00"))
        self.assertFalse(wide(b"\xef\xbb\xbf<?xml version='1.0'?><worksheet/>"))  # UTF-8 с BOM - обычный
        self.assertFalse(wide("<w>Режет помидор</w>".encode()))

    def test_utf16_and_utf32_sheet_with_entity_refused(self):
        xml = (f'<?xml version="1.0" encoding="{{enc}}"?><!DOCTYPE w [<!ENTITY e "ВНУТРЕННЯЯ">]>'
               f"<worksheet {M}><sheetData>{HDR_XML}"
               f'<row r="2">{inline("A2", "A &e; B")}{inline("B2", "Спасибо")}</row></sheetData></worksheet>')
        cases = {
            "utf-16 BOM LE": b"\xff\xfe" + xml.format(enc="UTF-16").encode("utf-16-le"),
            "utf-16 BOM BE": b"\xfe\xff" + xml.format(enc="UTF-16").encode("utf-16-be"),
            "utf-16 без BOM": xml.format(enc="UTF-16LE").encode("utf-16-le"),
            "utf-32 BOM LE": b"\xff\xfe\x00\x00" + xml.format(enc="UTF-32").encode("utf-32-le"),
            "utf-32 BOM BE": b"\x00\x00\xfe\xff" + xml.format(enc="UTF-32").encode("utf-32-be"),
        }
        for label, body in cases.items():
            with self.subTest(label):
                data = with_parts(make_xlsx(WB_ROWS), {"xl/worksheets/sheet1.xml": None})
                out = io.BytesIO()
                with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
                    for name in src.namelist():
                        dst.writestr(name, src.read(name))
                    dst.writestr("xl/worksheets/sheet1.xml", body)
                code, text, err = run(out.getvalue())
                self.assertEqual(code, 2)
                self.assertIsNone(text)
                self.assertEqual(self.message(err), self.ERR)

    def test_utf8_bom_part_is_still_read(self):
        plain = make_xlsx(WB_ROWS)
        with zipfile.ZipFile(io.BytesIO(plain)) as z:
            sheet = z.read("xl/worksheets/sheet1.xml")
        code, text, _ = run(with_parts(plain, {"xl/worksheets/sheet1.xml": b"\xef\xbb\xbf" + sheet}))
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 2.", text)

    def test_total_limit_counts_every_part(self):
        self.assertEqual(parse_reviews.XLSX_TOTAL_LIMIT, 150 * 1024 * 1024)
        data = make_xlsx(WB_ROWS)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            parts = [i.file_size for i in z.infolist()]
        self.assertEqual(len(parts), 4)
        with mock.patch.object(parse_reviews, "XLSX_TOTAL_LIMIT", sum(parts)):
            self.assertEqual(run(data)[0], 0)  # ровно сумма - ещё можно
        with mock.patch.object(parse_reviews, "XLSX_TOTAL_LIMIT", sum(parts) - 1):
            code, text, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.SIZE)
        # ни одна часть в одиночку не превышает лимит на часть: упирается именно сумма
        self.assertLess(max(parts), sum(parts) - 1)

    def test_total_limit_with_part_limit_untouched(self):
        self.assertEqual(parse_reviews.XLSX_PART_LIMIT, 100 * 1024 * 1024)

    def test_sheet_and_shared_strings_are_read_as_a_stream(self):
        rows = [["Комментарий", "Ответ", *(f"Поле{k}" for k in range(6))]] + [
            [f"Отзыв {i}: нож режет", f"Спасибо {i}", *(f"значение {k} строки {i}" for k in range(6))]
            for i in range(8000)]
        for inline_cells in (True, False):
            with self.subTest(inline=inline_cells):
                data = make_xlsx(rows, inline=inline_cells)
                tracemalloc.start()
                try:
                    text_of(data)
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                # дерево целиком занимало бы ~10 размеров части (5 МБ → 50-65 МБ), поток держит строку
                self.assertLess(peak, 28_000_000)

    def test_workbook_and_relations_are_read_as_a_stream(self):
        pad = "<definedName>" + "x" * 40 + "</definedName>"
        base = make_xlsx(WB_ROWS)
        data = with_parts(base, {
            "xl/workbook.xml": f'<workbook {M} {R}><sheets><sheet name="Л1" sheetId="1" r:id="rId1"/></sheets>'
                               f'<definedNames>{pad * 100_000}</definedNames></workbook>',
            "xl/_rels/workbook.xml.rels":
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>'
                + '<Relationship Id="rId9" Type="x" Target="x.xml"/>' * 100_000 + "</Relationships>"})
        tracemalloc.start()
        try:
            text_of(data)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 28_000_000)  # данные ~5 МБ + ~5 МБ; целое дерево было бы около 100 МБ

    def test_huge_cell_is_cut_to_excel_limit(self):
        self.assertEqual(parse_reviews.XLSX_CELL_LIMIT, 32767)
        long = "слово " * 40_000  # 240 000 знаков; со словами: анонимайзер на одном слове в 32 КБ тратит ~2 с
        kept = long[:32767]
        inline_row = f'<row r="3">{inline("A3", long)}{inline("B3", "ответ")}</row>'
        shared = f"<si><t>Комментарий</t></si><si><t>Ответ</t></si><si><t>{long}</t></si><si><t>ответ</t></si>"
        shared_rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                       '<row r="3"><c r="A3" t="s"><v>2</v></c><c r="B3" t="s"><v>3</v></c></row>')
        for label, data in (("inline", sheet_xlsx(HDR_XML + DATA_XML + inline_row)),
                            ("shared", sheet_xlsx(shared_rows, shared))):
            with self.subTest(label):
                code, text, err = run(data)
                self.assertEqual(code, 0, err)
                self.assertIn(kept, text)
                self.assertNotIn(long[:32768], text)

    def test_carriage_returns_become_newlines(self):
        def raw(ref, xml):  # &#13; - единственный способ получить в XML настоящий CR
            return f'<c r="{ref}" t="inlineStr"><is><t>{xml}</t></is></c>'

        row = f'<row r="2">{raw("A2", "до&#13;после")}{raw("B2", "раз&#13;&#10;два")}{raw("C2", "x&#13;&#13;y")}</row>'
        text = text_of(sheet_xlsx(HDR_XML + row))
        self.assertNotIn("\r", text)
        cells = list(csv.reader(io.StringIO(text), delimiter=";"))[1]
        self.assertEqual(cells, ["до\nпосле", "раз\nдва", "x\n\ny"])
        code, md, _ = run(sheet_xlsx(HDR_XML + f'<row r="2">{raw("A2", "до&#13;после")}{inline("B2", "Спасибо!")}</row>'))
        self.assertEqual(code, 0)
        self.assertIn("Клиент: до после\n[1] Менеджер: Спасибо!", md)


    # --- раунд 2 ревью: память против враждебной части и размножение текста ---

    def test_row_with_too_many_cells_refused(self):
        self.assertEqual(parse_reviews.XLSX_MAX_ROW_CELLS, 16_384)
        for n, expected in ((16_384, 0), (16_385, 2)):
            with self.subTest(cells=n):
                code, text, err = run(sheet_xlsx(HDR_XML + DATA_XML + f'<row r="3">{"<c/>" * n}</row>'))
                self.assertEqual(code, expected)
                if expected:
                    self.assertIsNone(text)
                    self.assertEqual(self.message(err), self.ERR)
        row = f'<row r="3">{"<c/>" * 3}</row>'
        with mock.patch.object(parse_reviews, "XLSX_MAX_ROW_CELLS", 3):
            self.assertEqual(run(sheet_xlsx(HDR_XML + DATA_XML + row))[0], 0)
        with mock.patch.object(parse_reviews, "XLSX_MAX_ROW_CELLS", 2):
            self.assertEqual(run(sheet_xlsx(HDR_XML + DATA_XML + row))[0], 2)

    def test_cells_are_counted_per_row_not_for_the_sheet(self):
        rows = "".join(f'<row r="{i}">{"<c/>" * 3}</row>' for i in range(3, 50))
        with mock.patch.object(parse_reviews, "XLSX_MAX_ROW_CELLS", 3):
            self.assertEqual(run(sheet_xlsx(HDR_XML + DATA_XML + rows))[0], 0)

    def test_nesting_deeper_than_limit_refused(self):
        self.assertEqual(parse_reviews.XLSX_MAX_DEPTH, 32)

        def nested(levels):  # worksheet, sheetData, row, c = 4 уровня, дальше вложенные <a>
            return sheet_xlsx(HDR_XML + DATA_XML + f'<row r="3"><c r="A3">{"<a>" * levels}{"</a>" * levels}</c></row>')

        self.assertEqual(run(nested(28))[0], 0)  # глубина ровно 32
        code, text, err = run(nested(29))  # 33
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.ERR)
        code, _, err = run(nested(50_000))
        self.assertEqual(code, 2)
        with mock.patch.object(parse_reviews, "XLSX_MAX_DEPTH", 6):  # worksheet/sheetData/row/c/is/t
            self.assertEqual(run(make_xlsx(WB_ROWS, inline=True))[0], 0)
        with mock.patch.object(parse_reviews, "XLSX_MAX_DEPTH", 5):
            self.assertEqual(run(make_xlsx(WB_ROWS, inline=True))[0], 2)

    def test_nesting_limit_covers_every_part(self):
        deep = "<si>" * 40 + "</si>" * 40
        code, _, err = run(with_parts(make_xlsx(WB_ROWS), {"xl/sharedStrings.xml": f"<sst {M}>{deep}</sst>"}))
        self.assertEqual(code, 2)
        self.assertEqual(self.message(err), self.ERR)

    def test_elements_outside_rows_do_not_accumulate(self):
        merges = f"<mergeCells>{'<mergeCell ref=\"A1:B1\"/>' * 300_000}</mergeCells>"
        data = with_parts(make_xlsx(WB_ROWS), {
            "xl/worksheets/sheet1.xml": f"<worksheet {M}><sheetData>{HDR_XML}{DATA_XML}</sheetData>{merges}</worksheet>"})
        self.assertEqual(run(data)[0], 0)
        tracemalloc.start()
        try:
            text_of(data)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 28_000_000)  # 300 тыс. элементов деревом: ~60 МБ; поток: данные ~7 МБ

    def test_cell_text_is_collected_only_up_to_cell_limit(self):
        # узел чуть меньше мегабайта проходит, но в память берутся только первые 32 767 знаков
        text = "word " * 180_000  # 900 000 знаков; со словами: анонимайзер на одном слове в 32 КБ тратит ~2 с
        data = sheet_xlsx(HDR_XML + f'<row r="2">{inline("A2", text)}{inline("B2", "Спасибо!")}</row>')
        with mock.patch.object(parse_reviews, "_clean", wraps=parse_reviews._clean) as clean:
            code, md, _ = run(data)
        self.assertEqual(code, 0)
        self.assertEqual(max(len(call.args[0]) for call in clean.call_args_list), 32767)
        sst = parse_reviews._Shared()
        parse_reviews._parse(f"<sst {M}><si><t>{text}</t></si><si><r><t>a</t></r><r><t>{text}</t></r></si></sst>".encode(), sst)
        self.assertEqual([len(item) for item in sst.items], [32767, 32767])
        self.assertTrue(sst.items[1].startswith("aword word "))

    def test_text_node_over_a_megabyte_refused(self):
        data = sheet_xlsx(HDR_XML + f'<row r="2">{inline("A2", "я" * 600_000)}{inline("B2", "ок")}</row>')  # 1,2 МБ в UTF-8
        code, _, err = run(data)
        self.assertEqual(code, 2)
        self.assertEqual(self.message(err), self.ERR)

    def test_shared_strings_count_limit(self):
        self.assertEqual(parse_reviews.XLSX_MAX_SHARED, 1_000_000)
        data = make_xlsx(WB_ROWS)  # в общих строках: 9 штук
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            count = z.read("xl/sharedStrings.xml").count(b"<si>")
        with mock.patch.object(parse_reviews, "XLSX_MAX_SHARED", count):
            self.assertEqual(run(data)[0], 0)  # ровно лимит - ещё можно
        with mock.patch.object(parse_reviews, "XLSX_MAX_SHARED", count - 1):
            code, text, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.SIZE)

    def test_output_text_limit_by_patch(self):
        self.assertEqual(parse_reviews.XLSX_MAX_CHARS, 20_000_000)
        data = make_xlsx(WB_ROWS)
        length = len(text_of(data))
        with mock.patch.object(parse_reviews, "XLSX_MAX_CHARS", length):
            self.assertEqual(run(data)[0], 0)  # ровно лимит - ещё можно
        with mock.patch.object(parse_reviews, "XLSX_MAX_CHARS", length - 1):
            code, text, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.SIZE)

    def test_output_text_limit_is_counted_while_reading(self):
        rows = "".join(f'<row r="{i}">{inline(f"A{i}", "слово " * 20)}{inline(f"B{i}", "ответ")}</row>'
                       for i in range(2, 3002))
        data = sheet_xlsx(HDR_XML + rows)
        with mock.patch.object(parse_reviews, "XLSX_MAX_CHARS", 3000), \
                mock.patch.object(parse_reviews, "_clean", wraps=parse_reviews._clean) as clean:
            code, _, err = run(data)
        self.assertEqual(code, 2)
        self.assertEqual(self.message(err), self.SIZE)
        self.assertLess(clean.call_count, 100)  # остановились на первых строках, а не прочитали все 3000

    def test_shared_string_multiplied_by_references_refused(self):
        long = ("слово " * 6000)[:32767]
        shared = f"<si><t>Комментарий</t></si><si><t>Ответ</t></si><si><t>{long}</t></si>"
        rows = '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>' + "".join(
            f'<row r="{i}"><c r="A{i}" t="s"><v>2</v></c>{inline(f"B{i}", "ок")}</row>' for i in range(2, 702))
        started = time.monotonic()
        code, text, err = run(sheet_xlsx(rows, shared))  # 700 ссылок × 32 767 знаков = 22,9 млн > 20 млн
        self.assertLess(time.monotonic() - started, 7)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.SIZE)


    def test_oversized_token_refused(self):
        self.assertEqual(parse_reviews.XLSX_MAX_TOKEN, 1024 * 1024)

        def with_text(k):  # после «<» до следующей «<»: 't>' + k знаков текста
            return sheet_xlsx(HDR_XML + f'<row r="2"><c r="A2" t="inlineStr"><is><t>{"x" * k}</t></is></c>'
                                         f'{inline("B2", "Спасибо!")}</row>')

        with mock.patch.object(parse_reviews, "XLSX_MAX_TOKEN", 300):
            self.assertEqual(run(with_text(297))[0], 0)  # 299 знаков - ещё можно
            code, text, err = run(with_text(298))  # ровно 300
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.ERR)
        # длинный атрибут и длинное имя: по умолчанию мегабайт
        long_attr = sheet_xlsx(HDR_XML + f'<row r="2" x="{"a" * 1_100_000}"/>')
        long_name = sheet_xlsx(HDR_XML + f'<row r="2"><{"n" * 1_100_000}/></row>')
        for label, data in (("атрибут", long_attr), ("имя", long_name)):
            with self.subTest(label):
                code, _, err = run(data)
                self.assertEqual(code, 2)
                self.assertEqual(self.message(err), self.ERR)

    def test_oversized_token_covers_every_part(self):
        for name in ("xl/sharedStrings.xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"):
            with self.subTest(name):
                with zipfile.ZipFile(io.BytesIO(make_xlsx(WB_ROWS))) as z:
                    body = z.read(name).decode()
                bloated = body.replace(">", f"><!-- {'x' * 300} -->", 1) if name != "xl/workbook.xml" else \
                    body.replace("<sheets>", f'<sheets x="{"a" * 300}">', 1)
                with mock.patch.object(parse_reviews, "XLSX_MAX_TOKEN", 200):
                    code, _, err = run(with_parts(make_xlsx(WB_ROWS), {name: bloated}))
                self.assertEqual(code, 2)
                self.assertEqual(self.message(err), self.ERR)

    def test_distinct_names_limit(self):
        self.assertEqual(parse_reviews.XLSX_MAX_NAMES, 1000)
        data = make_xlsx(WB_ROWS)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        names = {el.tag for el in root.iter()} | {a for el in root.iter() for a in el.attrib}
        with mock.patch.object(parse_reviews, "XLSX_MAX_NAMES", len(names)):
            self.assertEqual(run(data)[0], 0)  # ровно лимит - ещё можно
        with mock.patch.object(parse_reviews, "XLSX_MAX_NAMES", len(names) - 1):
            code, text, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(text)
        self.assertEqual(self.message(err), self.ERR)

    def test_unique_element_and_attribute_names_refused(self):
        def sheet_with(body):
            return sheet_xlsx(HDR_XML + DATA_XML + f"<row r=\"3\">{body}</row>")

        many_tags = "".join(f"<x{i}/>" for i in range(1500))
        many_attrs = "".join(f'<a y{i}="1"/>' for i in range(1500))
        many_spaces = "".join(f'<a xmlns="urn:u{i}"/>' for i in range(1500))
        few = "".join(f"<x{i}/>" for i in range(500))
        for label, body in (("теги", many_tags), ("атрибуты", many_attrs), ("пространства имён", many_spaces)):
            with self.subTest(label):
                code, _, err = run(sheet_with(body))
                self.assertEqual(code, 2)
                self.assertEqual(self.message(err), self.ERR)
        self.assertEqual(run(sheet_with(few))[0], 0)


    def test_pretty_printed_parts_have_no_stray_whitespace(self):
        shared = ("\n  <si>\n    <t>Комментарий</t>\n  </si>\n  <si>\n    <t>Ответ</t>\n  </si>\n"
                  "  <si>\n    <r>\n      <t>Ре</t>\n    </r>\n    <r>\n      <t>жет</t>\n    </r>\n  </si>\n"
                  "  <si><t>Спасибо!</t></si>\n")
        rows = ('\n  <row r="1">\n    <c r="A1" t="s">\n      <v>0</v>\n    </c>\n    <c r="B1" t="s"><v>1</v></c>\n  </row>'
                '\n  <row r="2">\n    <c r="A2" t="s">\n      <v> 2 </v>\n    </c>\n'
                '    <c r="B2" t="s">\n      <v>3</v>\n    </c>\n  </row>\n')
        code, text, _ = run(sheet_xlsx(rows, shared))
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Режет\n[1] Менеджер: Спасибо!", text)
        cells = list(csv.reader(io.StringIO(text_of(sheet_xlsx(rows, shared))), delimiter=";"))
        self.assertEqual(cells, [["Комментарий", "Ответ"], ["Режет", "Спасибо!"]])


    def test_pretty_printed_sheet_cells_keep_exact_values(self):
        rows = ('\n <row r="1">\n  <c r="A1" t="inlineStr">\n   <is>\n    <t>Комментарий</t>\n   </is>\n  </c>\n'
                '  <c r="B1" t="inlineStr">\n   <is><t>Ответ</t></is>\n  </c>\n  <c r="C1" t="inlineStr"><is><t>Оценка</t></is></c>\n </row>'
                '\n <row r="2">\n  <c r="A2" t="inlineStr">\n   <is>\n    <t>Ок</t>\n   </is>\n  </c>\n'
                '  <c r="B2" t="inlineStr">\n   <is><t>Спасибо!</t></is>\n  </c>\n  <c r="C2">\n   <v>5</v>\n  </c>\n </row>\n')
        cells = list(csv.reader(io.StringIO(text_of(sheet_xlsx(rows))), delimiter=";"))
        self.assertEqual(cells, [["Комментарий", "Ответ", "Оценка"], ["Ок", "Спасибо!", "5"]])

    def test_second_value_element_in_a_cell_is_ignored(self):
        rows = (f'<row r="1">{inline("A1", "Комментарий")}{inline("B1", "Ответ")}<c r="C1" t="inlineStr"><is><t>Оценка</t></is></c></row>'
                f'<row r="2">{inline("A2", "Ок")}{inline("B2", "Спасибо!")}<c r="C2"><v>1</v><v>2</v></c></row>')
        cells = list(csv.reader(io.StringIO(text_of(sheet_xlsx(rows))), delimiter=";"))
        self.assertEqual(cells[1], ["Ок", "Спасибо!", "1"])


class DateNotes(unittest.TestCase):
    """Замечания про даты в stderr: два текста (часть дат не разобралась / не разобралась ни одна)."""

    def assertNoDateNotes(self, err):
        for note in ("дата не разобралась", "Не разобрал ни одной даты", "Не разобрал даты"):
            self.assertNotIn(note, err)


class DateOrder(DateNotes):
    def test_new_on_top_sorted_old_to_new(self):
        csv_text = ("Дата;Оценка;Комментарий;Ответ\n"
                    "28.10.2026 10:00;5;Третий;Ответ три\n"
                    "27.10.2026;5;Второй;Ответ два\n"
                    "2026-10-26;5;Первый;Ответ раз\n")
        code, text, _ = run(csv_text.encode(), "--max", "2")
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Второй\n[1] Менеджер: Ответ два", text)
        self.assertIn("Клиент: Третий\n[2] Менеджер: Ответ три", text)
        self.assertNotIn("Первый", text)

    def test_excel_serial_dates(self):
        csv_text = "Дата;Комментарий;Ответ\n46321.75;Новый;Ответ новый\n46320.5;Старый;Ответ старый\n"
        code, text, _ = run(csv_text.encode())
        self.assertLess(text.index("Старый"), text.index("Новый"))

    def test_excel_serial_with_comma(self):
        csv_text = "Дата;Комментарий;Ответ\n46321,75;Новый;Ответ новый\n46320,5;Старый;Ответ старый\n"
        code, text, err = run(csv_text.encode())
        self.assertLess(text.index("Старый"), text.index("Новый"))
        self.assertNoDateNotes(err)
        self.assertEqual(parse_reviews.parse_date("46321,75"), 46321.75)

    def test_bad_date_goes_first_and_warns(self):
        csv_text = "Дата;Комментарий;Ответ\nвчера;Первый;Ответ раз\n27.10.2026;Второй;Ответ два\n"
        code, text, err = run(csv_text.encode())
        self.assertEqual(code, 0)
        self.assertLess(text.index("Первый"), text.index("Второй"))
        self.assertIn("В 1 строке дата не разобралась - она взята как самая старая.", err)


def mix_csv(items):
    rows = ["Дата;Оценка;Комментарий;Ответ"]
    rows += [f"{d:02d}.10.2026;{stars};{txt};ответ {txt}" for d, (stars, txt) in enumerate(items, 1)]
    return ("\n".join(rows) + "\n").encode()


class RatingMix(unittest.TestCase):
    ITEMS = [(1, "н1"), (2, "н2"), (3, "н3"), (1, "н4"), (2, "н5"), (3, "н6"), (5, "п1"), (4, "п2"), (5, "п3")]

    def test_two_thirds_of_places_for_low_ratings(self):
        code, text, _ = run(mix_csv(self.ITEMS), "--max", "6")
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 6 (свежие, из них 1-3★: 4; всего 9).", text)
        for t in ("н3", "н4", "н5", "н6", "п2", "п3"):
            self.assertIn(f"Клиент: {t}", text)
        for t in ("н1", "н2", "п1"):
            self.assertNotIn(t, text)
        self.assertLess(text.index("Клиент: н6"), text.index("Клиент: п2"))

    def test_few_low_ratings_all_taken(self):
        items = [(2, "н1")] + [(5, f"п{i}") for i in range(1, 9)]
        code, text, _ = run(mix_csv(items), "--max", "6")
        self.assertIn("Ответов менеджера: 6 (свежие, из них 1-3★: 1; всего 9).", text)
        self.assertIn("Клиент: н1", text)

    def test_few_high_ratings_filled_with_low(self):
        items = [(1, f"н{i}") for i in range(1, 9)] + [(5, "п1")]
        code, text, _ = run(mix_csv(items), "--max", "6")
        self.assertIn("Ответов менеджера: 6 (свежие, из них 1-3★: 5; всего 9).", text)

    def test_max_zero_takes_all(self):
        code, text, _ = run(mix_csv(self.ITEMS), "--max", "0")
        self.assertIn("Ответов менеджера: 9.", text)

    def test_questions_not_mixed(self):
        csv_text = "Дата;Вопрос;Ответ\n02.10.2026;В2;О2\n01.10.2026;В1;О1\n03.10.2026;В3;О3\n"
        code, text, _ = run(csv_text.encode(), "--kind", "вопрос", "--max", "2")
        self.assertIn("Ответов менеджера: 2 (с конца выгрузки, всего 3).", text)
        self.assertNotIn("В1", text)


def run_many(files, *args):
    """Несколько файлов за один запуск: files - список (имя, байты)."""
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, content in files:
            path = Path(d, name)
            path.write_bytes(content)
            paths.append(str(path))
        out = Path(d, "material.md")
        err = io.StringIO()
        with redirect_stderr(err):
            code = main([*paths, *args, "-o", str(out)])
        text = out.read_text(encoding="utf-8") if out.exists() else None
    return code, text, err.getvalue()


class ParseDate(unittest.TestCase):
    def test_values(self):
        cases = (
            ("30.12.1899", 0),
            ("28.10.2026", 46323),
            ("2026-10-28", 46323),
            ("01.02.2026", 46054),          # день.месяц: 1 февраля
            ("1.2.2026", 46054),            # без нулей
            ("2026-02-01", 46054),          # год-месяц-день: тоже 1 февраля
            ("2026-2-1", 46054),
            ("05.10.2026", 46300),
            ("10.05.2026", 46152),
            ("28.10.2026 18:00", 46323.75),
            ("28.10.2026T18:00", 46323.75),
            ("2026-10-28 18:00", 46323.75),
            ("2026-10-28T18:00", 46323.75),
            ("28.10.2026 06:00", 46323.25),
            ("28.10.2026 18:04:59", 46323 + (18 * 60 + 4) / 1440),   # секунды отбрасываются
            ("2026-10-28T18:04:00Z", 46323 + (18 * 60 + 4) / 1440),
            ("2026-10-28 00:30", 46323 + 30 / 1440),
            ("46323", 46323),
            ("46321.75", 46321.75),
            ("46321,75", 46321.75),
            ("  28.10.2026  ", 46323),
        )
        for cell, want in cases:
            with self.subTest(cell=cell):
                self.assertAlmostEqual(parse_reviews.parse_date(cell), want, places=9)

    def test_not_a_date(self):
        for cell in ("", "вчера", "31.02.2026", "2026-02-31", "32.01.2026", "28.13.2026", "00.10.2026",
                     "28.10.2026 25:00", "28.10.2026 10:61", "2026-10-28 24:00", "4632", "463217",
                     "46321.", "28.10.26", "x28.10.2026"):
            with self.subTest(cell=cell):
                self.assertIsNone(parse_reviews.parse_date(cell))


class DateOrderMore(DateNotes):
    def test_time_of_day_orders_same_day(self):
        csv_text = ("Дата;Комментарий;Ответ\n"
                    "28.10.2026 18:04;Вечер;О3\n"
                    "28.10.2026 09:45;Утро2;О2\n"
                    "28.10.2026 09:30;Утро1;О1\n")
        code, text, _ = run(csv_text.encode())
        self.assertLess(text.index("Утро1"), text.index("Утро2"))
        self.assertLess(text.index("Утро2"), text.index("Вечер"))

    def test_iso_time_of_day_orders_same_day(self):
        csv_text = ("Дата;Комментарий;Ответ\n"
                    "2026-10-28T18:04:00;Вечер;О3\n"
                    "2026-10-28 09:45;Утро2;О2\n"
                    "2026-10-28 09:30;Утро1;О1\n")
        code, text, _ = run(csv_text.encode())
        self.assertLess(text.index("Утро1"), text.index("Утро2"))
        self.assertLess(text.index("Утро2"), text.index("Вечер"))

    def test_day_month_year_orders_across_months(self):
        # 10.05.2026 (май) раньше 05.10.2026 (октябрь), хотя «10» больше «05»
        csv_text = "Дата;Комментарий;Ответ\n05.10.2026;Октябрь;О2\n10.05.2026;Май;О1\n"
        code, text, _ = run(csv_text.encode())
        self.assertLess(text.index("Май"), text.index("Октябрь"))

    def test_impossible_date_goes_first_and_warns(self):
        csv_text = "Дата;Комментарий;Ответ\n31.02.2026;Первый;О1\n27.10.2026;Второй;О2\n26.10.2026;Третий;О3\n"
        code, text, err = run(csv_text.encode())
        self.assertEqual(code, 0)
        self.assertLess(text.index("Первый"), text.index("Третий"))      # без даты - самый старый
        self.assertLess(text.index("Третий"), text.index("Второй"))      # остальные по дате
        self.assertIn("В 1 строке дата не разобралась - она взята как самая старая.", err)

    def test_equal_dates_keep_file_order(self):
        csv_text = ("Дата;Оценка;Комментарий;Ответ\n"
                    "28.10.2026;5;Ящик;О1\n28.10.2026;1;Арбуз;О2\n28.10.2026;5;Мяч;О3\n")
        code, text, _ = run(csv_text.encode())
        self.assertLess(text.index("Ящик"), text.index("Арбуз"))
        self.assertLess(text.index("Арбуз"), text.index("Мяч"))

    def test_no_date_column_keeps_file_order_without_warning(self):
        csv_text = "Комментарий;Ответ\nВторой;О2\nПервый;О1\n"
        code, text, err = run(csv_text.encode())
        self.assertLess(text.index("Второй"), text.index("Первый"))
        self.assertNoDateNotes(err)

    def test_all_dates_parsed_no_warning(self):
        csv_text = "Дата;Комментарий;Ответ\n28.10.2026;Новый;О2\n27.10.2026;Старый;О1\n"
        code, text, err = run(csv_text.encode())
        self.assertNoDateNotes(err)

    def test_date_column_aliases(self):
        for header in ("Дата", "Дата отзыва", "Дата создания", "Дата вопроса", "  ДАТА  ", "дата\u00a0отзыва"):
            with self.subTest(header=header):
                csv_text = f"{header};Комментарий;Ответ\n28.10.2026;Новый;О2\n27.10.2026;Старый;О1\n"
                code, text, _ = run(csv_text.encode())
                self.assertLess(text.index("Старый"), text.index("Новый"))

    def test_first_date_alias_wins(self):
        # «Дата» стоит в DATE раньше «Дата создания»: по ней и сортируем
        csv_text = ("Дата создания;Дата;Комментарий;Ответ\n"
                    "01.01.2026;28.10.2026;Новый;О2\n"
                    "02.01.2026;27.10.2026;Старый;О1\n")
        code, text, _ = run(csv_text.encode())
        self.assertLess(text.index("Старый"), text.index("Новый"))

    def test_date_column_only_in_first_file_warns(self):
        dated = "Дата;Комментарий;Ответ\n28.10.2026;А;О1\n27.10.2026;Б;О2\n".encode()
        undated = "Комментарий;Ответ\nВ;О3\n".encode()
        code, text, err = run_many([("a.csv", dated), ("b.csv", undated)])
        self.assertEqual(code, 0)
        self.assertIn("В 1 строке дата не разобралась - она взята как самая старая.", err)
        self.assertLess(text.index("Клиент: В"), text.index("Клиент: Б"))     # без даты - самый старый
        self.assertLess(text.index("Клиент: Б"), text.index("Клиент: А"))

    def test_date_column_only_in_last_file_warns(self):
        undated = "Комментарий;Ответ\nВ;О3\n".encode()
        dated = "Дата;Комментарий;Ответ\n28.10.2026;А;О1\n27.10.2026;Б;О2\n".encode()
        code, text, err = run_many([("a.csv", undated), ("b.csv", dated)])
        self.assertIn("В 1 строке дата не разобралась - она взята как самая старая.", err)
        self.assertLess(text.index("Клиент: В"), text.index("Клиент: А"))

    def test_two_dated_files_merged_by_date(self):
        a = "Дата;Комментарий;Ответ\n28.10.2026;А28;О1\n26.10.2026;А26;О2\n".encode()
        b = "Дата отзыва;Комментарий;Ответ\n27.10.2026;Б27;О3\n25.10.2026;Б25;О4\n".encode()
        code, text, err = run_many([("a.csv", a), ("b.csv", b)])
        self.assertNoDateNotes(err)
        order = [text.index(f"Клиент: {t}") for t in ("Б25", "А26", "Б27", "А28")]
        self.assertEqual(order, sorted(order))

    def test_empty_reply_rows_do_not_trigger_warning(self):
        csv_text = "Дата;Комментарий;Ответ\nвчера;Без ответа;\n27.10.2026;С ответом;О1\n"
        code, text, err = run(csv_text.encode())
        self.assertNoDateNotes(err)


class RatingMixMore(unittest.TestCase):
    def test_selected_replies_stay_in_date_order(self):
        items = [(5, "п1"), (1, "н1"), (5, "п2"), (1, "н2"), (5, "п3"), (1, "н3")]
        code, text, _ = run(mix_csv(items), "--max", "3")
        self.assertIn("Ответов менеджера: 3 (свежие, из них 1-3★: 2; всего 6).", text)
        i = [text.index(f"Клиент: {t}") for t in ("н2", "п3", "н3")]
        self.assertEqual(i, sorted(i))
        for t in ("п1", "н1", "п2"):
            self.assertNotIn(f"Клиент: {t}", text)

    def test_max_one_takes_freshest_high(self):
        # 1 * 2 // 3 == 0 мест под 1-3★; охранный «if n_low» не даёт взять все 1-3★
        items = [(1, "н1"), (5, "п1"), (1, "н2")]
        code, text, _ = run(mix_csv(items), "--max", "1")
        self.assertIn("Ответов менеджера: 1 (свежие, из них 1-3★: 0; всего 3).", text)
        self.assertIn("Клиент: п1", text)
        self.assertNotIn("н1", text)
        self.assertNotIn("н2", text)

    def test_no_low_ratings_old_path(self):
        items = [(5, "п1"), (4, "п2"), (5, "п3"), (4, "п4")]
        code, text, _ = run(mix_csv(items), "--max", "2")
        self.assertIn("Ответов менеджера: 2 (с конца выгрузки, всего 4).", text)
        self.assertIn("Клиент: п4", text)
        self.assertNotIn("п2", text)

    def test_no_rating_column_old_path(self):
        csv_text = "Дата;Комментарий;Ответ\n01.10.2026;К1;О1\n02.10.2026;К2;О2\n03.10.2026;К3;О3\n"
        code, text, _ = run(csv_text.encode(), "--max", "2")
        self.assertIn("Ответов менеджера: 2 (с конца выгрузки, всего 3).", text)
        self.assertNotIn("К1", text)

    def test_total_equal_to_max_no_selection(self):
        code, text, _ = run(mix_csv(RatingMix.ITEMS), "--max", "9")
        self.assertIn("Ответов менеджера: 9.", text)

    def test_total_one_over_max_selects(self):
        code, text, _ = run(mix_csv(RatingMix.ITEMS), "--max", "8")
        self.assertIn("Ответов менеджера: 8 (свежие, из них 1-3★: 5; всего 9).", text)

    def test_negative_max_is_an_error(self):
        # финал 3б, п. 7: раньше «--max -2» молча брал все ответы; теперь ошибка argparse, файла нет
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "reviews.csv"), Path(d, "material.md")
            src.write_bytes(mix_csv(RatingMix.ITEMS))
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                main([str(src), "--max", "-2", "-o", str(out)])
            self.assertEqual(cm.exception.code, 2)
            self.assertFalse(out.exists())

    def test_stars_with_comma_and_boundary(self):
        # 2,5 - это 1-3★; 3,5 и 3,1 - нет; 3 - да
        items = [("5", "п1"), ("3,5", "п2"), ("2,5", "н1"), ("3,1", "п3"), ("5", "п4"), ("3", "н2")]
        code, text, _ = run(mix_csv(items), "--max", "3")
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 3 (свежие, из них 1-3★: 2; всего 6).", text)
        self.assertIn("Клиент: н1", text)
        self.assertIn("Клиент: н2", text)
        self.assertIn("Клиент: п4", text)

    def test_stars_not_a_number_is_not_low(self):
        items = [("нет", "п1"), ("5", "п2"), ("1", "н1"), ("5", "п3")]
        code, text, _ = run(mix_csv(items), "--max", "2")
        self.assertEqual(code, 0)
        self.assertIn("из них 1-3★: 1;", text)

    def test_all_low_ratings(self):
        items = [(1, f"н{i}") for i in range(1, 9)]
        code, text, _ = run(mix_csv(items), "--max", "6")
        self.assertIn("Ответов менеджера: 6 (свежие, из них 1-3★: 6; всего 8).", text)
        self.assertNotIn("Клиент: н2", text)
        self.assertIn("Клиент: н3", text)

    def test_questions_with_rating_column_not_mixed(self):
        csv_text = "Дата;Оценка;Вопрос;Ответ\n01.10.2026;1;В1;О1\n02.10.2026;5;В2;О2\n03.10.2026;5;В3;О3\n"
        code, text, _ = run(csv_text.encode(), "--kind", "вопрос", "--max", "2")
        self.assertIn("Ответов менеджера: 2 (с конца выгрузки, всего 3).", text)
        self.assertNotIn("В1", text)

    def test_header_counts_in_big_file(self):
        items = [(1 if i % 8 == 0 else 5, f"к{i}") for i in range(1, 25)]   # 3 из 24 - 1-3★
        code, text, _ = run(mix_csv(items), "--max", "6")
        self.assertIn("Ответов менеджера: 6 (свежие, из них 1-3★: 3; всего 24).", text)


class FreshWordOnlyWhenSorted(DateNotes):
    """Слово «свежие» в шапке - только если ответы действительно отсортированы по дате."""

    # (дата, оценка, текст) - новые сверху; 1-3★ - к2 и к3
    ROWS = [("28.10.2026", 5, "к1"), ("27.10.2026", 1, "к2"), ("26.10.2026", 1, "к3"), ("25.10.2026", 5, "к4"),
            ("24.10.2026", 5, "к5"), ("23.10.2026", 5, "к6"), ("22.10.2026", 5, "к7")]

    @staticmethod
    def csv(rows, header="Дата;Оценка;Комментарий;Ответ"):
        return (header + "\n" + "\n".join(f"{d};{r};{t};ответ {t}" for d, r, t in rows) + "\n").encode()

    def test_one_bad_date_with_mix_still_says_fresh(self):
        # вариант А (28.10): строка без даты - самая старая, остальные по дате, шапка «свежие»
        rows = [(("" if t == "к5" else d), r, t) for d, r, t in self.ROWS]   # у к5 дата пустая
        code, text, err = run(self.csv(rows), "--max", "3")
        self.assertEqual(code, 0)
        self.assertIn("В 1 строке дата не разобралась - она взята как самая старая.", err)
        self.assertNotIn("--max", err)
        self.assertNotIn("Не разобрал", err)
        self.assertIn("Ответов менеджера: 3 (свежие, из них 1-3★: 2; всего 7).", text)
        self.assertNotIn("с конца выгрузки", text)
        for t in ("к1", "к2", "к3"):          # два 1-3★ и самый свежий из остальных
            self.assertIn(f"Клиент: {t}", text)
        for t in ("к4", "к5", "к6", "к7"):
            self.assertNotIn(f"Клиент: {t}", text)
        order = [text.index(f"Клиент: {t}") for t in ("к3", "к2", "к1")]      # от старых к новым
        self.assertEqual(order, sorted(order))

    def test_no_date_column_with_mix_says_from_end_of_file(self):
        for header in ("Оценка;Комментарий;Ответ", "Дата публикации;Оценка;Комментарий;Ответ"):
            with self.subTest(header=header):
                rows = [(d, r, t) for d, r, t in self.ROWS]
                body = "\n".join((f"{r};{t};ответ {t}" if header.startswith("Оценка")
                                  else f"{d};{r};{t};ответ {t}") for d, r, t in rows)
                code, text, err = run((header + "\n" + body + "\n").encode(), "--max", "3")
                self.assertEqual(code, 0)
                self.assertNoDateNotes(err)
                self.assertIn("Ответов менеджера: 3 (с конца выгрузки, из них 1-3★: 2; всего 7).", text)
                self.assertNotIn("свежие", text)

    def test_all_dates_parsed_says_fresh(self):
        code, text, err = run(self.csv(self.ROWS), "--max", "3")
        self.assertEqual(code, 0)
        self.assertNoDateNotes(err)
        self.assertIn("Ответов менеджера: 3 (свежие, из них 1-3★: 2; всего 7).", text)
        self.assertNotIn("с конца выгрузки", text)


class BrokenDateOldest(DateNotes):
    """Задача 21б, вариант А: строки без разобранной даты - самые старые; ни одной даты - порядок файла."""

    ONE = "В 1 строке дата не разобралась - она взята как самая старая."
    NONE = "Не разобрал ни одной даты в колонке даты - беру ответы в порядке файла."

    def test_unparsed_rows_first_in_file_order_then_by_date(self):
        csv_text = ("Дата;Комментарий;Ответ\n"
                    "28.10.2026;Д28;О1\n"
                    "вчера;Н1;О2\n"
                    "26.10.2026;Д26;О3\n"
                    ";Н2;О4\n"
                    "27.10.2026;Д27;О5\n")
        code, text, err = run(csv_text.encode())
        self.assertEqual(code, 0)
        self.assertIn("В 2 строках дата не разобралась - они взяты как самые старые.", err)
        order = [text.index(f"Клиент: {t}") for t in ("Н1", "Н2", "Д26", "Д27", "Д28")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Ответов менеджера: 5.", text)

    def test_unparsed_row_is_first_to_drop_at_max(self):
        # новые сверху, у третьей строки даты нет: при --max 3 она самая старая и не берётся
        csv_text = ("Дата;Комментарий;Ответ\n"
                    "28.10.2026;Д28;О1\n27.10.2026;Д27;О2\nнет;Н;О3\n26.10.2026;Д26;О4\n")
        code, text, err = run(csv_text.encode(), "--max", "3")
        self.assertEqual(code, 0)
        self.assertIn(self.ONE, err)
        self.assertNotIn("Клиент: Н", text)
        order = [text.index(f"Клиент: {t}") for t in ("Д26", "Д27", "Д28")]
        self.assertEqual(order, sorted(order))

    def test_count_is_replies_only(self):
        csv_text = ("Дата;Комментарий;Ответ\n"
                    "вчера;Без ответа;\n;Пустая дата;О1\n27.10.2026;Ок;О2\n")
        code, text, err = run(csv_text.encode())
        self.assertIn(self.ONE, err)
        self.assertNotIn("2 строках", err)

    def test_count_form_follows_russian_agreement(self):
        for n, want in ((1, "В 1 строке дата не разобралась - она взята как самая старая."),
                        (2, "В 2 строках дата не разобралась - они взяты как самые старые."),
                        (5, "В 5 строках дата не разобралась - они взяты как самые старые."),
                        (11, "В 11 строках дата не разобралась - они взяты как самые старые."),
                        (21, "В 21 строке дата не разобралась - она взята как самая старая."),
                        (22, "В 22 строках дата не разобралась - они взяты как самые старые."),
                        (111, "В 111 строках дата не разобралась - они взяты как самые старые."),
                        (101, "В 101 строке дата не разобралась - она взята как самая старая.")):
            with self.subTest(n=n):
                rows = "".join(f"вчера;Н{i};О{i}\n" for i in range(n))
                code, text, err = run(("Дата;Комментарий;Ответ\n27.10.2026;Д;ОД\n" + rows).encode())
                self.assertEqual(code, 0)
                self.assertIn(want + "\n", err)

    def test_no_date_parsed_keeps_file_order(self):
        rows = [("вчера", 5, "к1"), ("позавчера", 1, "к2"), ("неделю назад", 1, "к3"), ("", 5, "к4"),
                ("давно", 5, "к5"), ("в мае", 5, "к6"), ("весной", 5, "к7")]
        csv_text = ("Дата;Оценка;Комментарий;Ответ\n"
                    + "\n".join(f"{d};{r};{t};ответ {t}" for d, r, t in rows) + "\n")
        code, text, err = run(csv_text.encode(), "--max", "3")
        self.assertEqual(code, 0)
        self.assertIn(self.NONE, err)
        self.assertNotIn("строк", err)
        self.assertNotIn("--max", err)
        self.assertNotIn("Не разобрал даты", err)
        self.assertIn("Ответов менеджера: 3 (с конца выгрузки, из них 1-3★: 2; всего 7).", text)
        self.assertNotIn("свежие", text)
        for t in ("к2", "к3", "к7"):          # хвост файла: два 1-3★ и последний из остальных
            self.assertIn(f"Клиент: {t}", text)
        order = [text.index(f"Клиент: {t}") for t in ("к2", "к3", "к7")]
        self.assertEqual(order, sorted(order))

    def test_no_date_parsed_without_max_keeps_file_order(self):
        csv_text = "Дата;Комментарий;Ответ\nвчера;Первый;О1\nсегодня;Второй;О2\nпозавчера;Третий;О3\n"
        code, text, err = run(csv_text.encode())
        self.assertIn(self.NONE, err)
        self.assertNotIn("дата не разобралась", err)
        order = [text.index(f"Клиент: {t}") for t in ("Первый", "Второй", "Третий")]
        self.assertEqual(order, sorted(order))

    def test_no_replies_gives_no_date_note(self):
        csv_text = "Дата;Комментарий;Ответ\nвчера;Первый;\nсегодня;Второй;\n"
        code, text, err = run(csv_text.encode())
        self.assertEqual(code, 1)
        self.assertIsNone(text)
        self.assertNoDateNotes(err)

    def test_no_date_column_no_note(self):
        csv_text = "Комментарий;Ответ\nПервый;О1\nВторой;О2\n"
        code, text, err = run(csv_text.encode())
        self.assertNoDateNotes(err)

    def test_all_parsed_no_note_and_fresh(self):
        csv_text = "Дата;Оценка;Комментарий;Ответ\n" + "\n".join(
            f"{d:02d}.10.2026;{r};к{d};ответ к{d}" for d, r in ((1, 5), (2, 1), (3, 5), (4, 1))) + "\n"
        code, text, err = run(csv_text.encode(), "--max", "3")
        self.assertNoDateNotes(err)
        self.assertIn("(свежие, ", text)


class NameColumnOtherAlphabets(unittest.TestCase):
    """Задача 21б: имя с буквой не из русского алфавита вырезается целиком, обычное слово «Сел» остаётся."""

    def test_column_name_with_kazakh_letter(self):
        csv_text = ("Имя;Комментарий;Ответ\n"
                    "Әсел;Сел на стул, нож острый;Әсел, спасибо! Сел за стол - берегите кромку.\n")
        code, text, _ = run(csv_text.encode())
        self.assertEqual(code, 0)
        self.assertIn("Клиент: Сел на стул, нож острый\n", text)
        self.assertIn("[1] Менеджер: [имя], спасибо! Сел за стол - берегите кромку.", text)
        self.assertNotIn("Әсел", text)


class Final3bLongCsvCell(unittest.TestCase):
    """Финал 3б, п. 5: ячейка CSV длиннее предела модуля csv - понятная ошибка, а не трейсбек."""

    MSG = "не смог прочитать таблицу: слишком длинная ячейка или испорченный файл."

    def test_long_cell_refused(self):
        big = "я" * 131073
        for name, content in [("в строке данных", f"Комментарий;Ответ\n{big};Спасибо!\n"),
                              ("над шапкой", f"{big}\nКомментарий;Ответ\nНож;Спасибо!\n")]:
            with self.subTest(name=name):
                code, text, err = run(content.encode())
                self.assertEqual(code, 2)
                self.assertIsNone(text)
                self.assertIn("reviews.csv: " + self.MSG, err)
                self.assertNotIn("Traceback", err)


class Task21bTableErrors(unittest.TestCase):
    """Задача 21б: ошибки чтения CSV - свой класс TableError (не XlsxError); битая кодировка - сообщение, а не трейсбек."""

    def test_long_cell_raises_table_error_not_xlsx_error(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "reviews.csv")
            src.write_bytes(f"Комментарий;Ответ\n{'я' * 131073};Спасибо!\n".encode())
            with self.assertRaises(Exception) as cm:
                parse_reviews.read_rows(str(src))
        self.assertEqual(type(cm.exception).__name__, "TableError")
        self.assertNotIsInstance(cm.exception, parse_reviews.XlsxError)

    def test_undecodable_csv_raises_table_error(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "reviews.csv")
            src.write_bytes("Комментарий;Ответ\n".encode("cp1251") + b"\x98;x\n")
            with self.assertRaises(Exception) as cm:
                parse_reviews.read_rows(str(src))
        self.assertEqual(type(cm.exception).__name__, "TableError")
        self.assertNotIsInstance(cm.exception, parse_reviews.XlsxError)

    def test_broken_xlsx_still_raises_xlsx_error(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "reviews.xlsx")
            src.write_bytes(b"PK\x03\x04 not an archive")
            with self.assertRaises(parse_reviews.XlsxError):
                parse_reviews.read_rows(str(src))

    def test_old_xls_message_unchanged(self):
        code, text, err = run(b"\xd0\xcf\x11\xe0" + b"\x00" * 20, name="reviews.xls")
        self.assertEqual(code, 2)
        self.assertIn("reviews.xls: старый формат .xls", err)

    MSG = "не смог прочитать таблицу: неизвестная кодировка. Сохраните файл как CSV UTF-8."

    def test_undecodable_csv_is_refused(self):
        # 0x98 нет в таблице Windows-1251, а в UTF-8 это не начало символа
        content = "Комментарий;Ответ\n".encode("cp1251") + b"\x98;" + "Спасибо".encode("cp1251") + b"\n"
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "reviews.csv"), Path(d, "material.md")
            src.write_bytes(content)
            err = io.StringIO()
            with redirect_stderr(err):
                code = main([str(src), "-o", str(out)])
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())
            self.assertEqual(err.getvalue(), f"{src}: {self.MSG}\n")

    def test_undecodable_csv_in_second_file_refused_before_any_output(self):
        good = "Комментарий;Ответ\nНож;Спасибо!\n".encode()
        bad = "Комментарий;Ответ\n".encode("cp1251") + b"\x98;x\n"
        with tempfile.TemporaryDirectory() as d:
            a, b, out = Path(d, "a.csv"), Path(d, "b.csv"), Path(d, "material.md")
            a.write_bytes(good)
            b.write_bytes(bad)
            err = io.StringIO()
            with redirect_stderr(err):
                code = main([str(a), str(b), "-o", str(out)])
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())
            self.assertIn(f"{b}: {self.MSG}", err.getvalue())

    def test_valid_cp1251_still_read(self):
        code, text, _ = run("Комментарий;Ответ\nНож;Спасибо!\n".encode("cp1251"))
        self.assertEqual(code, 0)
        self.assertIn("[1] Менеджер: Спасибо!", text)


class Final3bLabelOnlyReplies(unittest.TestCase):
    """Финал 3б, п. 6: ответ, где после обезличивания одни метки, не занимает место в отборе и в шапке."""

    def test_header_matches_numbered_replies(self):
        csv_text = ("Дата;Оценка;Комментарий;Ответ\n"
                    "01.10.2026;1;к1;ответ к1\n"
                    "02.10.2026;1;к2;+7 916 123-45-67\n"
                    "03.10.2026;5;к3;ответ к3\n"
                    "04.10.2026;1;к4;8 916 123 45 67\n"
                    "05.10.2026;5;к5;ответ к5\n")
        code, text, _ = run(csv_text.encode(), "--max", "2")
        self.assertEqual(code, 0)
        shown = int(re.search(r"Ответов менеджера: (\d+)", text).group(1))
        self.assertEqual(shown, len(re.findall(r"^\[\d+\] Менеджер:", text, re.M)))
        self.assertIn("Ответов менеджера: 2 (свежие, из них 1-3★: 1; всего 3).", text)
        self.assertIn("Клиент: к1", text)
        self.assertIn("Клиент: к5", text)

    def test_reply_of_only_buyer_name_is_skipped_too(self):
        # имя из колонки вырезается раньше проверки: «Анна!» при имени «Анна» - одна метка
        csv_text = ("Дата;Имя;Оценка;Комментарий;Ответ\n"
                    "01.10.2026;Олег;1;к1;ответ к1\n"
                    "02.10.2026;Анна;1;к2;Анна!\n"
                    "03.10.2026;Олег;5;к3;ответ к3\n")
        code, text, _ = run(csv_text.encode(), "--max", "1")
        self.assertEqual(code, 0)
        self.assertIn("Ответов менеджера: 1 (свежие, из них 1-3★: 0; всего 2).", text)


if __name__ == "__main__":
    unittest.main()
