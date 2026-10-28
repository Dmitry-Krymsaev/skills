import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from anonymize import anonymize_text, main, mask_names, only_labels, sender_roles  # noqa: E402


class Step2(unittest.TestCase):
    def check(self, src, want):
        self.assertEqual(anonymize_text(src), want)

    def test_links(self):
        self.check("смотрите https://shop.example/item?id=5 тут", "смотрите [ссылка] тут")
        self.check("сайт www.example.ru", "сайт [ссылка]")
        self.check("пишите в t.me/ostryi_ryad", "пишите в [ссылка]")
        self.check("мой ник @ivan_petrov", "мой ник [ссылка]")

    def test_email_is_not_login(self):
        self.check("пишите anna.k@mail.example", "пишите [почта]")

    def test_card(self):
        self.check("карта 2200 1234 5678 9012", "карта [карта]")
        self.check("карта 2200123456789012", "карта [карта]")

    def test_phone(self):
        self.check("звоните +7 (916) 123-45-67", "звоните [телефон]")
        self.check("звоните 8 916 123 45 67", "звоните [телефон]")
        self.check("звоните 89161234567", "звоните [телефон]")

    def test_long_numbers(self):
        self.check("заказ 123456", "заказ [номер]")
        self.check("заказ 1234567890", "заказ [номер]")
        self.check("5 штук по 12345", "5 штук по 12345")

    def test_address(self):
        self.check("ул. Ленина 5, кв. 12", "[адрес], [адрес]")
        self.check("доставили на дом 7", "доставили на [адрес]")
        self.check("и т.д. всё пришло", "и т.д. всё пришло")
        self.check("набор для дома", "набор для дома")

    def test_name_after_greeting(self):
        self.check("Добрый день, Иван Петрович! Посылка в пути", "Добрый день, [имя]! Посылка в пути")
        self.check("Здравствуйте, Анна, спасибо", "Здравствуйте, [имя], спасибо")
        self.check("Здравствуйте! Спасибо за отзыв", "Здравствуйте! Спасибо за отзыв")
        self.check("Здравствуйте, Спасибо за отзыв", "Здравствуйте, Спасибо за отзыв")

    def test_patronymic(self):
        self.check("Мария Ивановна, добрый день", "[имя], добрый день")
        self.check("Спасибо Марии Ивановне", "Спасибо [имя]")
        self.check("Спасибо Ивановне за помощь", "Спасибо [имя] за помощь")

    def test_keeps_products_dates_ratings(self):
        s = "Нож Острый ряд Шеф 20 см пришёл 28.10.2026, оценка 5"
        self.check(s, s)


class OnlyLabels(unittest.TestCase):
    def test_cases(self):
        self.assertTrue(only_labels("[телефон]"))
        self.assertTrue(only_labels(" [телефон], [почта] "))
        self.assertTrue(only_labels(""))
        self.assertFalse(only_labels("мой [телефон]"))
        self.assertFalse(only_labels("👍"))


class Step1Roles(unittest.TestCase):
    def test_roles_ignore_case_and_spaces(self):
        counts = Counter({"Анна": 3, "Магазин Острый ряд": 5})
        self.assertEqual(
            sender_roles(counts, ["магазин острый ряд "]),
            {"Анна": "Клиент", "Магазин Острый ряд": "Менеджер"},
        )
        # зеркально: менеджер с заглавными, отправитель в нижнем регистре и с пробелом по краю
        self.assertEqual(
            sender_roles(Counter({" магазин острый ряд": 2}), ["Магазин Острый Ряд"]),
            {" магазин острый ряд": "Менеджер"},
        )


class Cli(unittest.TestCase):
    def test_file_to_file(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "in.txt"), Path(d, "out.txt")
            src.write_text("звоните +7 916 123-45-67\n", encoding="utf-8")
            self.assertEqual(main([str(src), "-o", str(out)]), 0)
            self.assertEqual(out.read_text(encoding="utf-8"), "звоните [телефон]\n")


class Round1Base(unittest.TestCase):
    def check(self, src, want):
        self.assertEqual(anonymize_text(src), want)


class I1Logins(Round1Base):
    def test_login_with_dots(self):
        self.check("мой инст @anna.ivanova пишите", "мой инст [ссылка] пишите")
        self.check("пишите @a.b.c тут", "пишите [ссылка] тут")

    def test_trailing_punctuation_is_kept(self):
        self.check("пишите @anna_k.", "пишите [ссылка].")
        self.check("пишите @anna_k, жду", "пишите [ссылка], жду")
        self.check("пишите @anna.k...", "пишите [ссылка]...")

    def test_login_needs_three_chars(self):
        self.check("ник @ab", "ник @ab")

    def test_socials_without_scheme(self):
        for src, want in [
            ("vk.com/ivan.petrov", "[ссылка]"),
            ("мой профиль instagram.com/anna_k", "мой профиль [ссылка]"),
            ("пишите telegram.me/ivan_p", "пишите [ссылка]"),
            ("страница ok.ru/profile/123", "страница [ссылка]"),
            ("я тут facebook.com/ivan.p", "я тут [ссылка]"),
            ("Instagram.com/Anna_K", "[ссылка]"),
            ("зайди на m.vk.com/ivan", "зайди на [ссылка]"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_bare_domains_are_kept(self):
        self.check("заказывайте на shop-ostryi.ru", "заказывайте на shop-ostryi.ru")
        self.check("мы есть в vk.com и instagram.com", "мы есть в vk.com и instagram.com")
        self.check("пишите book.ru/catalog", "пишите book.ru/catalog")
        self.check("пишите my-vk.com/shop", "пишите my-vk.com/shop")


class I2PhonesCards(Round1Base):
    def test_phone_separator_up_to_three_chars(self):
        self.check("звоните 8 916 123 - 45 - 67", "звоните [телефон]")
        self.check("звоните +7 (916) 123 - 45 - 67", "звоните [телефон]")
        self.check("звоните 8 (916) 123-45-67.", "звоните [телефон].")

    def test_phone_separator_tab_and_nbsp(self):
        self.check("звоните 8\t916\t123\t45\t67", "звоните [телефон]")
        self.check("звоните 8\u00a0916\u00a0123\u00a045\u00a067", "звоните [телефон]")
        self.check("звоните 8\u00a0(916)\u00a0123\u00a0-\u00a045-67", "звоните [телефон]")

    def test_phone_separator_is_not_longer_than_three(self):
        self.check("размеры 8    916    123    45    67", "размеры 8    916    123    45    67")

    def test_phone_does_not_cross_lines(self):
        self.check("1\n2\n3\n4\n5\n6\n7\n8\n9\n0", "1\n2\n3\n4\n5\n6\n7\n8\n9\n0")
        self.check("оценки 8\n916\n123\n45\n67", "оценки 8\n916\n123\n45\n67")

    def test_card_separators(self):
        for src in [
            "4276.1234.5678.9012",
            "2200\u00a01234\u00a05678\u00a09012",
            "2200  1234  5678  9012",
            "2200 1234 5678 9012",
            "2200-1234-5678-9012",
            "2200 -1234 -5678 -9012",
        ]:
            with self.subTest(src=src):
                self.check("карта " + src + " спасибо", "карта [карта] спасибо")

    def test_dates_stay_whole(self):
        self.check("пришло 28.10.2026", "пришло 28.10.2026")
        self.check("пришло 28.10.2026, 14:05", "пришло 28.10.2026, 14:05")


class I3Addresses(Round1Base):
    def test_cases_of_street_and_avenue(self):
        for src, want in [
            ("живу на улице Ленина 5", "живу на [адрес]"),
            ("доставьте на улицу Мира", "доставьте на [адрес]"),
            ("мы с улицы Мира, спасибо", "мы с [адрес], спасибо"),
            ("едем улицей Мира 4", "едем [адрес]"),
            ("Улица Ленина 5", "[адрес]"),
            ("проспект Мира 10", "[адрес]"),
            ("мы с проспекта Мира", "мы с [адрес]"),
            ("на проспекте Мира 3", "на [адрес]"),
            ("к проспекту Мира 3", "к [адрес]"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_abbreviations_without_dot(self):
        self.check("ул Ленина 5", "[адрес]")
        self.check("Ул Ленина 5", "[адрес]")
        self.check("кв 12", "[адрес]")
        self.check("кв 12, этаж 3", "[адрес], этаж 3")

    def test_abbreviations_with_dot_or_hyphen(self):
        self.check("пер. Тихий 3", "[адрес]")
        self.check("наб. Мойки 5", "[адрес]")
        self.check("мкр. Северный 3", "[адрес]")
        self.check("б-р Победы 4", "[адрес]")

    def test_other_full_words(self):
        for src, want in [
            ("переулок Тихий 3", "[адрес]"),
            ("бульвар Победы 4", "[адрес]"),
            ("проезд Шокальского 9", "[адрес]"),
            ("шоссе Энтузиастов 12", "[адрес]"),
            ("набережная Мойки 5", "[адрес]"),
            ("микрорайон Северный 3", "[адрес]"),
            ("квартира 12", "[адрес]"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_full_word_needs_capital_or_digit_next(self):
        for s in [
            "на улице холодно",
            "хранить на улице",
            "улица была пуста",
            "проспект был красивый",
            "квартира большая",
            "в кв стоит дорого",
            "и т.д.",
            "набор для дома",
            "на улице\nХолодно",
            "ходили по шоссе и бульвару",
        ]:
            with self.subTest(s=s):
                self.check(s, s)

    def test_fragment_ends_as_before(self):
        self.check("живу на улице Ленина 5, жду", "живу на [адрес], жду")
        self.check("живу на улице Ленина 5. Жду", "живу на [адрес]. Жду")
        self.check("улица Мира 3\nпотом звоните", "[адрес]\nпотом звоните")


class I4Names(Round1Base):
    def test_full_name_with_patronymic(self):
        self.check("Иван Иванович", "[имя]")
        self.check("Иванов Иван Иванович", "[имя]")
        self.check("Иванова Мария Ивановна, добрый день", "[имя], добрый день")
        self.check(
            "Получатель Иванов Иван Иванович, тел 8 916 123 45 67",
            "Получатель [имя], тел [телефон]",
        )

    def test_service_word_before_name_is_kept(self):
        self.check("Спасибо Ивановне", "Спасибо [имя]")
        self.check("Спасибо Мария Ивановна", "Спасибо [имя]")
        self.check("Получатель Иван Иванович", "Получатель [имя]")
        self.check("Получатель Иванов Иван Иванович", "Получатель [имя]")

    def test_name_after_triggers(self):
        for src, want in [
            ("Уважаемая Анна, ваш заказ", "Уважаемая [имя], ваш заказ"),
            ("Уважаемый Иван!", "Уважаемый [имя]!"),
            ("Дорогая Анна, спасибо", "Дорогая [имя], спасибо"),
            ("Дорогой Иван, спасибо", "Дорогой [имя], спасибо"),
            ("Меня зовут Мария Петрова.", "Меня зовут [имя]."),
            ("меня зовут Мария, я из Тулы", "меня зовут [имя], я из Тулы"),
            ("Здравствуйте, Уважаемая Анна, ваш заказ", "Здравствуйте, Уважаемая [имя], ваш заказ"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_name_outside_triggers_is_kept(self):
        self.check("Анна, спасибо за отзыв", "Анна, спасибо за отзыв")
        self.check("Уважаемые клиенты, спасибо", "Уважаемые клиенты, спасибо")


class I5Greeting(Round1Base):
    def test_verb_after_greeting_is_not_a_name(self):
        for s in [
            "Добрый день\nПроверили заказ",
            "Здравствуйте, Сожалеем что так вышло",
            "Добрый день, Отправили ваш заказ",
            "Добрый день\nАнна",
            "Здравствуйте,\nАнна",
        ]:
            with self.subTest(s=s):
                self.check(s, s)

    def test_service_word_followed_by_punctuation_is_not_a_name(self):
        self.check("Здравствуйте, Спасибо, что написали", "Здравствуйте, Спасибо, что написали")
        self.check("Добрый день, Подскажите! Заказ ушёл", "Добрый день, Подскажите! Заказ ушёл")

    def test_comma_without_space(self):
        self.check("Добрый день,Анна!", "Добрый день,[имя]!")

    def test_tab_and_nbsp_between(self):
        self.check("Привет,\tАнна!", "Привет,\t[имя]!")
        self.check("Привет,\u00a0Анна!", "Привет,\u00a0[имя]!")

    def test_name_closed_by_each_punctuation(self):
        for src, want in [
            ("Здравствуйте, Анна, спасибо", "Здравствуйте, [имя], спасибо"),
            ("Здравствуйте, Анна! Спасибо", "Здравствуйте, [имя]! Спасибо"),
            ("Здравствуйте, Анна. Спасибо", "Здравствуйте, [имя]. Спасибо"),
            ("Здравствуйте, Анна? Спасибо", "Здравствуйте, [имя]? Спасибо"),
            ("(Здравствуйте, Анна) пишу", "(Здравствуйте, [имя]) пишу"),
            ("Здравствуйте, Анна", "Здравствуйте, [имя]"),
            ("Здравствуйте, Анна\nсейчас проверю", "Здравствуйте, [имя]\nсейчас проверю"),
            ("Здравствуйте, Анна\r\nсейчас проверю", "Здравствуйте, [имя]\r\nсейчас проверю"),
            ("Здравствуйте, Анна Петровна\nсейчас", "Здравствуйте, [имя]\nсейчас"),
            ("Здравствуйте, Анна   !", "Здравствуйте, [имя]   !"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_name_followed_by_a_word_is_not_closed(self):
        self.check("Здравствуйте, Анна спасибо", "Здравствуйте, Анна спасибо")
        self.check("Здравствуйте, Анна Иванова спасибо", "Здравствуйте, Анна Иванова спасибо")

    def test_second_name_word_stays_on_the_same_line(self):
        self.check("Здравствуйте, Анна\nПетрова.", "Здравствуйте, [имя]\nПетрова.")


class R1GreetingLock(Round1Base):
    def test_name_before_emoji_dash_colon_ellipsis(self):
        for src, want in [
            ("Здравствуйте, Анна 😊", "Здравствуйте, [имя] 😊"),
            ("Здравствуйте, Анна — спасибо", "Здравствуйте, [имя] — спасибо"),
            ("Привет, Анна:)", "Привет, [имя]:)"),
            ("Здравствуйте, Анна: заказ", "Здравствуйте, [имя]: заказ"),
            ("Здравствуйте, Анна…", "Здравствуйте, [имя]…"),
            ('Здравствуйте, Анна" заказ', 'Здравствуйте, [имя]" заказ'),
            ("Здравствуйте, Анна Иванова — спасибо", "Здравствуйте, [имя] — спасибо"),
            ("Уважаемая Анна 😊", "Уважаемая [имя] 😊"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_hyphenated_name(self):
        self.check("Здравствуйте, Анна-Мария!", "Здравствуйте, [имя]!")
        self.check("Здравствуйте, Анна-Мария Петрова, добрый", "Здравствуйте, [имя], добрый")

    def test_name_followed_by_a_word_is_kept(self):
        for s in [
            "Здравствуйте, Сожалеем что так вышло",
            "Добрый день, Отправили ваш заказ",
            "Здравствуйте, Анна спасибо",
            "Добрый день\nПроверили заказ",
            "Здравствуйте, Анна\tспасибо",
            "Здравствуйте, Анна  спасибо",
            "Здравствуйте, Анна\u00a0спасибо",
            "Здравствуйте, Анна ёлка",
            "Здравствуйте, Анна thanks",
            "Здравствуйте, Анна Thanks",
            "Здравствуйте, Анна Иванова Петрова",
            "Здравствуйте, Анна Иванова Ёлкина",
            "Здравствуйте, Посылка 123 в пути",
        ]:
            with self.subTest(s=s):
                self.check(s, s)

    def test_intro_needs_no_lock(self):
        for src, want in [
            ("Меня зовут Анна и я хочу вернуть", "Меня зовут [имя] и я хочу вернуть"),
            ("Меня зовут Анна 😊", "Меня зовут [имя] 😊"),
            ("Меня зовут Анна", "Меня зовут [имя]"),
            ("Здравствуйте, меня зовут Анна и я из Тулы", "Здравствуйте, меня зовут [имя] и я из Тулы"),
            ("Меня зовут Анна-Мария и я из Тулы", "Меня зовут [имя] и я из Тулы"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)


class R2LowercaseStreets(Round1Base):
    def test_lowercase_name_with_a_digit_in_the_fragment(self):
        for src, want in [
            ("улица ленина 5", "[адрес]"),
            ("проспект мира 10", "[адрес]"),
            ("ул ленина 5", "[адрес]"),
            ("живу на улице ленина 5", "живу на [адрес]"),
            ("кв дальняя 7, жду", "[адрес], жду"),
            ("квартира большая 12", "[адрес]"),
            ("живу на улице\tленина 5", "живу на [адрес]"),
            ("живу на улице\u00a0ленина 5", "живу на [адрес]"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_accepted_cost_digit_anywhere_in_the_fragment(self):
        self.check("на улице было 5 человек", "на [адрес]")

    def test_no_capital_and_no_digit_in_the_fragment_is_kept(self):
        for s in [
            "на улице холодно",
            "улица была пуста",
            "хранить на улице",
            "на улице холодно, минус 5",
            "на улице холодно. Минус 5",
            "на улице холодно! минус 5",
            "на улице холодно? минус 5",
            "на улице холодно\nминус 5",
            "на улице\nхолодно 5",
        ]:
            with self.subTest(s=s):
                self.check(s, s)


class R2DigitReach(Round1Base):
    def test_digit_within_one_hundred_chars_counts(self):
        self.check("на улице " + "х" * 100 + "5", "на [адрес]")

    def test_digit_farther_than_one_hundred_chars_does_not_count(self):
        s = "на улице " + "х" * 101 + "5"
        self.check(s, s)


class AddressSpeed(unittest.TestCase):
    def test_many_keywords_on_one_line_do_not_hang(self):
        import time

        import anonymize

        for name, s in [
            ("улица x 20000", "улица " * 20000),
            ("ул x 20000", "ул " * 20000),
            ("кв x 20000", "кв " * 20000),
        ]:
            with self.subTest(name=name):
                t = time.perf_counter()
                anonymize._ADDRESS.sub("[адрес]", s)
                self.assertLess(time.perf_counter() - t, 1.0)


class LinkSpeed(unittest.TestCase):
    def test_long_dotted_or_dashed_runs_do_not_hang(self):
        import time

        import anonymize

        for name, s in [
            ("a. x 20000", "a." * 20000),
            ("1- x 20000", "1-" * 20000),
            ("ab. x 10000 + /x", "ab." * 10000 + "/x"),
        ]:
            with self.subTest(name=name):
                t = time.perf_counter()
                anonymize._LINK.sub("[ссылка]", s)
                self.assertLess(time.perf_counter() - t, 1.0)


class FinalStreetCommaNumber(Round1Base):
    """Финальный фикс, А1: строчное название улицы, запятая и номер дома."""

    def test_lowercase_street_comma_number(self):
        for src, want in [
            ("улица ленина, 5", "[адрес], 5"),
            ("улица ленина, дом 5", "[адрес], [адрес]"),
            ("улица ленина, д. 5", "[адрес], [адрес]"),
            ("улица ленина,\t5", "[адрес],\t5"),
            ("улица ленина, д.\t5", "[адрес], [адрес]"),
        ]:
            with self.subTest(src=src):
                self.check(src, want)

    def test_comma_right_after_the_word_is_kept(self):
        self.check("на улице, 5 человек ждали", "на улице, 5 человек ждали")

    def test_many_streets_do_not_hang(self):
        import time

        t = time.perf_counter()
        anonymize_text("улица " * 20000)
        self.assertLess(time.perf_counter() - t, 1.0)


class FinalDashes(Round1Base):
    """Финальный фикс, А1: тире и минус между цифрами телефона и карты."""

    DASHES = "‐‑‒–—―−"

    def test_phone_with_dashes(self):
        for d in self.DASHES:
            with self.subTest(dash=hex(ord(d))):
                self.check(f"звоните 8 (916) 123{d}45{d}67", "звоните [телефон]")

    def test_card_with_dashes(self):
        for d in self.DASHES:
            with self.subTest(dash=hex(ord(d))):
                self.check(f"2200{d}1234{d}5678{d}9012", "[карта]")

    def test_size_range_with_dash_is_kept(self):
        self.check("размеры 38–40", "размеры 38–40")


class MaskNames(unittest.TestCase):
    def test_name_and_its_forms(self):
        self.assertEqual(mask_names("Наталья, спасибо! Натальи нет, Наталье привет", ["Наталья"]),
                         "[имя], спасибо! [имя] нет, [имя] привет")

    def test_first_name_and_surname(self):
        self.assertEqual(mask_names("Иван, спасибо! Петрову привет", ["Иван Петров"]),
                         "[имя], спасибо! [имя] привет")

    def test_short_name_exact_only(self):
        self.assertEqual(mask_names("Ия, спасибо! Иян тут", ["Ия"]), "[имя], спасибо! Иян тут")

    def test_lowercase_and_inside_word_untouched(self):
        self.assertEqual(mask_names("вера в лучшее, Вера. Ниначка, Анина", ["Вера", "Нина"]),
                         "вера в лучшее, [имя]. Ниначка, Анина")

    def test_placeholders_and_junk_skipped(self):
        self.assertEqual(mask_names("Покупатель доволен. Спасибо!", ["Покупатель", "", "-", "123"]),
                         "Покупатель доволен. Спасибо!")

    def test_regex_chars_in_name_are_safe(self):
        self.assertEqual(mask_names("Ан(на) тут", ["Ан(на"]), "[имя](на) тут")

    def test_four_letter_name_inflects_three_letter_exact(self):
        self.assertEqual(mask_names("Вере привет, Веры нет", ["Вера"]), "[имя] привет, [имя] нет")
        # трёхбуквенное имя не на «а»/«я» - только точно (с «а»/«я» - см. MaskNamesDeclension)
        self.assertEqual(mask_names("Лев, Лева, Левин", ["Лев"]), "[имя], Лева, Левин")

    def test_ending_grows_by_two_letters_not_more(self):
        self.assertEqual(mask_names("Петровым и Петрова", ["Петров"]), "[имя] и [имя]")
        # граница правила: после основы больше двух букв сверх замены последней - уже другое слово
        self.assertEqual(mask_names("Верочка", ["Вера"]), "Верочка")

    def test_last_letter_may_vanish(self):
        self.assertEqual(mask_names("Наталь, привет", ["Наталья"]), "[имя], привет")

    def test_latin_yo_and_hyphen(self):
        self.assertEqual(mask_names("Anna, thanks", ["Anna"]), "[имя], thanks")
        self.assertEqual(mask_names("Фёдор, спасибо", ["Фёдор"]), "[имя], спасибо")
        self.assertEqual(mask_names("с Дарьёй", ["Дарья"]), "с [имя]")
        self.assertEqual(mask_names("Анна-Мария, спасибо", ["Анна-Мария"]), "[имя]-[имя], спасибо")

    def test_name_inside_word_after_capital_untouched(self):
        self.assertEqual(mask_names("АВера тут", ["Вера"]), "АВера тут")

    def test_every_placeholder_and_service_word_skipped(self):
        words = ("Покупатель", "Покупательница", "Пользователь", "Клиент", "Аноним", "Получатель", "Спасибо")
        for word in words:
            with self.subTest(word=word):
                self.assertEqual(mask_names(f"{word} доволен", [word]), f"{word} доволен")


class MaskNamesCase(unittest.TestCase):
    """Раунд 1, I-3: регистр ячейки имени не важен, в тексте ловятся «Наталья» и «НАТАЛЬЯ»."""

    def test_lowercase_and_caps_cell(self):
        for cell in ("наталья", "НАТАЛЬЯ", "нАТАЛЬЯ"):
            with self.subTest(cell=cell):
                self.assertEqual(mask_names("Наталья, спасибо! Натальи нет", [cell]),
                                 "[имя], спасибо! [имя] нет")

    def test_caps_text_forms(self):
        self.assertEqual(mask_names("НАТАЛЬЯ, СПАСИБО! НАТАЛЬЕ привет", ["Наталья"]),
                         "[имя], СПАСИБО! [имя] привет")

    def test_caps_text_short_and_exact(self):
        self.assertEqual(mask_names("ИЯ, СПАСИБО! ИЯН тут", ["Ия"]), "[имя], СПАСИБО! ИЯН тут")

    def test_lowercase_text_still_untouched(self):
        self.assertEqual(mask_names("наталья вера", ["Наталья", "ВЕРА"]), "наталья вера")

    def test_mixed_case_text_untouched(self):
        self.assertEqual(mask_names("НаТаЛьЯ тут", ["Наталья"]), "НаТаЛьЯ тут")

    def test_placeholder_skipped_after_capitalize(self):
        for cell in ("ПОКУПАТЕЛЬ", "покупатель", "Клиент", "АНОНИМ"):
            with self.subTest(cell=cell):
                self.assertEqual(mask_names("Покупатель, Клиент и Аноним", [cell]),
                                 "Покупатель, Клиент и Аноним")

    def test_single_letter_initial_is_not_a_name(self):
        self.assertEqual(mask_names("Это И Петров, а не Я", ["И. Петров"]), "Это И [имя], а не Я")

    def test_length_rules_count_letters_not_case(self):
        # 4 буквы в любом регистре - склоняются; 2 буквы - только точно
        self.assertEqual(mask_names("Вере привет", ["ВЕРА"]), "[имя] привет")
        self.assertEqual(mask_names("Иян Ия", ["ИЯ"]), "Иян [имя]")


class MaskNamesYo(unittest.TestCase):
    """Раунд 1, I-4: «е» и «ё» - одна буква и в ячейке, и в тексте."""

    def test_yo_in_cell_ye_in_text_and_back(self):
        for cell, text in (("Артём", "Артем"), ("Артем", "Артём"), ("Фёдор", "Федор"), ("Федор", "Фёдор"),
                           ("Семён", "Семен"), ("Семен", "Семён")):
            with self.subTest(cell=cell, text=text):
                self.assertEqual(mask_names(f"{text}, спасибо!", [cell]), "[имя], спасибо!")

    def test_yo_in_inflected_ending_part(self):
        self.assertEqual(mask_names("Артема нет, Артёму привет", ["Артём"]), "[имя] нет, [имя] привет")

    def test_yo_in_caps_text(self):
        self.assertEqual(mask_names("АРТЕМ и АРТЁМ", ["Артём"]), "[имя] и [имя]")

    def test_yo_at_start_of_name(self):
        self.assertEqual(mask_names("Елена и Ёлена, ЕЛЕНА", ["Елена"]), "[имя] и [имя], [имя]")

    def test_peter_declension_via_yo(self):
        self.assertEqual(mask_names("Петра и Пётр", ["Пётр"]), "[имя] и [имя]")


class MaskNamesDeclension(unittest.TestCase):
    """Раунд 1, I-5: трёхбуквенные на «а»/«я» склоняются, беглая гласная выпадает."""

    def test_three_letter_a_ya_names_inflect(self):
        self.assertEqual(mask_names("Аня, Ане, Аню, Аней", ["Аня"]), "[имя], [имя], [имя], [имя]")
        self.assertEqual(mask_names("Оля, Олю, Оле", ["Оля"]), "[имя], [имя], [имя]")
        self.assertEqual(mask_names("Ева, Еву, Евой", ["Ева"]), "[имя], [имя], [имя]")

    def test_three_letter_ending_is_one_or_two_letters_after_stem(self):
        self.assertEqual(mask_names("Ан тут", ["Аня"]), "Ан тут")  # основа одна - это не имя
        self.assertEqual(mask_names("Анюта", ["Аня"]), "Анюта")  # три буквы после основы - уже другое слово

    def test_three_letter_caps_and_yo(self):
        self.assertEqual(mask_names("АНЕ привет", ["аня"]), "[имя] привет")
        self.assertEqual(mask_names("Ёля, Еле", ["Еля"]), "[имя], [имя]")

    def test_three_letter_other_endings_exact(self):
        self.assertEqual(mask_names("Лев, Лева", ["Лев"]), "[имя], Лева")
        self.assertEqual(mask_names("Ким, Кима", ["Ким"]), "[имя], Кима")

    def test_fleeting_vowel_forms(self):
        self.assertEqual(mask_names("Павел, Павла, Павлу, Павлом, Павле", ["Павел"]),
                         "[имя], [имя], [имя], [имя], [имя]")

    def test_fleeting_vowel_keeps_old_stem(self):
        self.assertEqual(mask_names("Павеле и Павелу", ["Павел"]), "[имя] и [имя]")

    def test_fleeting_vowel_set_is_e_o_yo(self):
        # вымышленные имена: проверяется только набор гласных, которые могут выпасть
        for cell in ("Павел", "Павол", "Павёл"):
            with self.subTest(cell=cell):
                self.assertEqual(mask_names("Павла тут", [cell]), "[имя] тут")
        self.assertEqual(mask_names("Павла тут", ["Павал"]), "Павла тут")

    def test_fleeting_vowel_only_before_consonant(self):
        # последняя буква - не согласная («й», «ь», гласная): гласная не выпадает
        for cell, text in (("Павей", "Павйу"), ("Павеь", "Павьу"), ("Павеа", "Павам")):
            with self.subTest(cell=cell):
                self.assertEqual(mask_names(f"{text} тут", [cell]), f"{text} тут")

    def test_fleeting_vowel_caps_and_yo_in_text(self):
        self.assertEqual(mask_names("ПАВЛА тут", ["Павел"]), "[имя] тут")
        self.assertEqual(mask_names("Мирла и Мирёл", ["Мирел"]), "[имя] и [имя]")

    def test_fleeting_vowel_needs_four_letters(self):
        self.assertEqual(mask_names("Льва, Лва", ["Лев"]), "Льва, Лва")

    def test_fleeting_vowel_tail_up_to_three_letters(self):
        self.assertEqual(mask_names("Павлова", ["Павел"]), "[имя]")

    def test_fleeting_vowel_tail_is_one_to_three_letters(self):
        self.assertEqual(mask_names("Павл тут", ["Павел"]), "Павл тут")
        self.assertEqual(mask_names("Павлович", ["Павел"]), "Павлович")  # четыре буквы после основы


class MaskNamesOtherAlphabets(unittest.TestCase):
    """Задача 21б: слово из колонки берётся целиком, с любыми буквами (Ә, І, Ү), а не обрезками по а-я и a-z."""

    def test_word_that_starts_inside_the_name_is_untouched(self):
        # раньше из «Әсел» брали «сел» и резали обычное слово «Сел»
        self.assertEqual(mask_names("Сел на стул", ["Әсел"]), "Сел на стул")
        self.assertEqual(mask_names("Ван, привет", ["Іван"]), "Ван, привет")

    def test_name_with_non_russian_letter_is_cut(self):
        self.assertEqual(mask_names("Әсел, спасибо!", ["Әсел"]), "[имя], спасибо!")
        self.assertEqual(mask_names("Іван, спасибо!", ["Іван"]), "[имя], спасибо!")

    def test_caps_and_cell_case(self):
        self.assertEqual(mask_names("ӘСЕЛ тут, ІВАН тут", ["Әсел", "Іван"]), "[имя] тут, [имя] тут")
        self.assertEqual(mask_names("Әсел, Іван", ["ӘСЕЛ", "іван"]), "[имя], [имя]")
        self.assertEqual(mask_names("әсел и іван", ["Әсел", "Іван"]), "әсел и іван")  # строчное не трогаем

    def test_endings_from_russian_letters(self):
        self.assertEqual(mask_names("Әселге привет, Әсела нет", ["Әсел"]), "[имя] привет, [имя] нет")

    def test_name_ends_on_any_letter(self):
        # последняя буква имени из колонки - не русская и не латинская: «і», «é»
        self.assertEqual(mask_names("Софі, спасибо", ["Софі"]), "[имя], спасибо")
        self.assertEqual(mask_names("Софії тут, Софію тут", ["Софі"]), "[имя] тут, [имя] тут")
        self.assertEqual(mask_names("José привет", ["José"]), "[имя] привет")

    def test_name_ends_on_any_letter_caps_and_lowercase(self):
        self.assertEqual(mask_names("СОФІ тут, JOSÉ тут", ["Софі", "José"]), "[имя] тут, [имя] тут")
        self.assertEqual(mask_names("софі тут, josé тут", ["Софі", "José"]), "софі тут, josé тут")

    def test_digit_or_underscore_after_name_is_another_word(self):
        # «любая буква» - не «любой знак слова»: цифра и «_» к окончанию не относятся
        for text in ("Вера2", "ВЕРА2", "Вера_", "ВЕРА_", "Софі3"):
            with self.subTest(text=text):
                self.assertEqual(mask_names(f"{text} тут", ["Вера", "Софі"]), f"{text} тут")

    def test_two_words_in_cell(self):
        self.assertEqual(mask_names("Әсел и Нұрлан тут, сел", ["Әсел Нұрлан"]), "[имя] и [имя] тут, сел")

    def test_digits_and_underscore_split_the_cell_word(self):
        # как и раньше: в слово из колонки входят только буквы
        self.assertEqual(mask_names("Ия, привет", ["Ия3"]), "[имя], привет")
        self.assertEqual(mask_names("Анна, привет", ["3Анна"]), "[имя], привет")
        self.assertEqual(mask_names("Анна и Иванова", ["Анна_Иванова"]), "[имя] и [имя]")
        self.assertEqual(mask_names("Әсел, привет", ["Әсел1"]), "[имя], привет")

    def test_one_letter_in_cell_is_not_a_name(self):
        self.assertEqual(mask_names("Это И Петров", ["И. Петров"]), "Это И [имя]")

    def test_greeting_without_column_is_still_a_known_gap(self):
        # privacy.md, «Где скрипт ошибается»: без колонки имя с такими буквами после приветствия остаётся
        for text in ("Здравствуйте, Әсел!", "Здравствуйте, Іван!"):
            with self.subTest(text=text):
                self.assertEqual(anonymize_text(text), text)


class GreetingForms(unittest.TestCase):
    def check(self, src, want):
        self.assertEqual(anonymize_text(src), want)

    def test_name_then_greeting(self):
        self.check("Нина, приветствуем Вас!", "[имя], приветствуем Вас!")
        self.check("Валентина, добрый день!\nСпасибо", "[имя], добрый день!\nСпасибо")
        self.check("Елена, здравствуйте!", "[имя], здравствуйте!")
        self.check("Анна-Мария, привет!", "[имя], привет!")
        self.check("Спасибо!\nИнна, приветствуем Вас!", "Спасибо!\n[имя], приветствуем Вас!")

    def test_greeting_then_name_new_words(self):
        self.check("Приветствуем Вас, Елена!", "Приветствуем Вас, [имя]!")
        self.check("Приветствуем, Габил!", "Приветствуем, [имя]!")
        self.check("Доброго времечка, Ирина!", "Доброго времечка, [имя]!")
        self.check("Доброго времени суток, Олег!", "Доброго времени суток, [имя]!")

    def test_not_names(self):
        self.check("Приветствуем Вас!", "Приветствуем Вас!")
        self.check("Спасибо, здравствуйте!", "Спасибо, здравствуйте!")
        self.check("Приветствуем Вас, уважаемый покупатель!", "Приветствуем Вас, уважаемый покупатель!")
        self.check("Добрый день, дорогой покупатель!", "Добрый день, дорогой покупатель!")

    def test_greeting_short_time_form(self):
        self.check("Доброго времени, Анна!", "Доброго времени, [имя]!")

    def test_you_words_are_not_names(self):
        self.check("Добрый день Вам!", "Добрый день Вам!")
        self.check("Приветствую Тебя!", "Приветствую Тебя!")

    def test_name_first_every_greeting(self):
        self.check("Нина, добрый вечер!", "[имя], добрый вечер!")
        self.check("Нина, доброе утро!", "[имя], доброе утро!")
        self.check("Нина, приветствую!", "[имя], приветствую!")
        self.check("Нина, доброго времени суток!", "[имя], доброго времени суток!")

    def test_name_first_greeting_in_any_case(self):
        self.check("Нина, Добрый день!", "[имя], Добрый день!")
        self.check("Нина, ПРИВЕТ!", "[имя], ПРИВЕТ!")

    def test_name_first_keeps_indent(self):
        self.check("  Нина, привет!", "  [имя], привет!")
        self.check("\tНина, привет!", "\t[имя], привет!")
        self.check("\u00a0Нина, привет!", "\u00a0[имя], привет!")

    def test_name_first_spaces_around_comma(self):
        self.check("Нина , привет!", "[имя] , привет!")
        self.check("Нина,привет!", "[имя],привет!")
        self.check("Нина\u00a0,\u00a0привет!", "[имя]\u00a0,\u00a0привет!")

    def test_name_first_latin_and_yo(self):
        self.check("Anna, привет!", "[имя], привет!")
        self.check("Алёна, привет!", "[имя], привет!")

    def test_name_first_only_at_line_start(self):
        self.check("Ответ: Нина, привет!", "Ответ: Нина, привет!")

    def test_greeting_word_first_is_not_a_name(self):
        self.check("Здравствуйте, добрый день!", "Здравствуйте, добрый день!")
        self.check("Здравствуйте, доброе утро!", "Здравствуйте, доброе утро!")
        self.check("Привет, привет!", "Привет, привет!")
        self.check("Приветствую, здравствуйте!", "Приветствую, здравствуйте!")

    def test_greeting_stems_first_are_not_a_name(self):
        self.check("Здравствуй, привет!", "Здравствуй, привет!")  # основа «здравств»
        self.check("Приветствуем, добрый день!", "Приветствуем, добрый день!")  # «привет»
        self.check("Добрый, привет!", "Добрый, привет!")  # «добр»
        self.check("Дорогой, привет!", "Дорогой, привет!")  # «дорог»
        self.check("Уважаемые, здравствуйте!", "Уважаемые, здравствуйте!")  # «уважаем» (форма не в _NOT_NAMES)

    def test_real_name_before_greeting_still_masked(self):
        self.check("Нина, добрый день!", "[имя], добрый день!")

    def test_name_first_before_zdravstvuy(self):
        self.check("Нина, здравствуй!", "[имя], здравствуй!")


class Final3bEmail(unittest.TestCase):
    """Финал 3б, п. 4: почта на длинной цепочке без «@» не тормозит, обычные адреса - как раньше."""

    def test_long_runs_without_at_are_fast(self):
        import time

        for name, s in [("я x 32767", "я" * 32767), ("a.vk. x 6553", "a.vk." * 6553),
                        ("-a x 16384", "-a" * 16384), ("+a x 16384", "+a" * 16384)]:
            with self.subTest(name=name):
                t = time.perf_counter()
                anonymize_text(s)
                self.assertLess(time.perf_counter() - t, 0.2)

    def test_typical_addresses_as_before(self):
        for src, want in [
            ("пишите anna.k@mail.example", "пишите [почта]"),
            ("Пишите на help@ostryi-ryad.example", "Пишите на [почта]"),
            ("ivan.petrov+shop@mail.example.ru", "[почта]"),
            ("a_b-c@x-y.example", "[почта]"),
            ("Почта: OLGA@MAIL.EXAMPLE.", "Почта: [почта]."),
            ("(anna@mail.example)", "([почта])"),
            ("почта anna@mail.example, тел", "почта [почта], тел"),
        ]:
            with self.subTest(src=src):
                self.assertEqual(anonymize_text(src), want)


if __name__ == "__main__":
    unittest.main()
