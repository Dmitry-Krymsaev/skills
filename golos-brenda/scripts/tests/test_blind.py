import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blind import main, make, reveal  # noqa: E402

PAIRS = [{"request": f"обращение {i}", "old": f"старый {i}", "new": f"новый {i}"} for i in range(1, 4)]


def letters_for_new(key):
    return "".join("А" if o[0] == "new" else "Б" for o in key["order"])


class Make(unittest.TestCase):
    def test_blank_has_both_answers_and_no_key(self):
        md, key = make(PAIRS, random.Random(7))
        for i in range(1, 4):
            self.assertIn(f"Обращение: обращение {i}", md)
            self.assertIn(f"старый {i}", md)
            self.assertIn(f"новый {i}", md)
        self.assertNotIn("old", md)
        self.assertNotIn("new", md)
        self.assertEqual(len(key["order"]), 3)
        for o in key["order"]:
            self.assertEqual(sorted(o), ["new", "old"])

    def test_order_is_shuffled(self):
        _, key = make([{"request": "о", "old": "с", "new": "н"}] * 20, random.Random(1))
        self.assertEqual(len({tuple(o) for o in key["order"]}), 2)

    def test_same_seed_same_blank(self):
        self.assertEqual(make(PAIRS, random.Random(3)), make(PAIRS, random.Random(3)))

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            make([{"request": "о", "old": "с"}], random.Random(1))
        with self.assertRaises(ValueError):
            make([], random.Random(1))


class Reveal(unittest.TestCase):
    def test_all_new_wins(self):
        _, key = make(PAIRS, random.Random(7))
        out = reveal(key, letters_for_new(key))
        self.assertIn("Паспорт выиграл 3 из 3.", out)

    def test_latin_digits_spaces(self):
        key = {"order": [["old", "new"], ["new", "old"]]}
        self.assertEqual(
            reveal(key, "1b 2a"),
            "1: выбран Б - ответ по паспорту\n2: выбран А - ответ по паспорту\nПаспорт выиграл 2 из 2.\n",
        )

    def test_wrong_count(self):
        with self.assertRaises(ValueError):
            reveal({"order": [["old", "new"]]}, "АБ")


class Cli(unittest.TestCase):
    def test_make_then_reveal(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, blank, keyf = Path(d, "pairs.json"), Path(d, "blind.md"), Path(d, "key.json")
            pairs.write_text(json.dumps(PAIRS, ensure_ascii=False), encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["make", str(pairs), "-o", str(blank), "--key", str(keyf),
                                       "--seed", "5"]), 0)
            self.assertTrue(blank.exists())
            key = json.loads(keyf.read_text(encoding="utf-8"))
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["reveal", str(keyf), letters_for_new(key)]), 0)
        self.assertIn("Паспорт выиграл 3 из 3.", out.getvalue())

    def test_bad_pairs_returns_2(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stderr(err):
            pairs = Path(d, "pairs.json")
            pairs.write_text('[{"request": "о"}]', encoding="utf-8")
            code = main(["make", str(pairs), "-o", str(Path(d, "b.md")), "--key", str(Path(d, "k.json"))])
        self.assertEqual(code, 2)
        self.assertIn("Ошибка", err.getvalue())


class KeyMatchesBlank(unittest.TestCase):
    def test_letters_in_blank_follow_key_order(self):
        pairs = [{"request": f"обращение {i}", "old": f"старый {i}", "new": f"новый {i}"} for i in range(1, 13)]
        md, key = make(pairs, random.Random(7))
        under_a = re.findall(r"\*\*А:\*\* (.*)", md)
        under_b = re.findall(r"\*\*Б:\*\* (.*)", md)
        self.assertEqual(len(under_a), len(pairs))
        self.assertEqual(len(under_b), len(pairs))
        self.assertEqual(len({tuple(o) for o in key["order"]}), 2)
        for i, p in enumerate(pairs):
            self.assertEqual(under_a[i], p[key["order"][i][0]])
            self.assertEqual(under_b[i], p[key["order"][i][1]])


class MakeDoesNotOverwrite(unittest.TestCase):
    def run_make(self, d, pairs, blank, key, extra=()):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["make", str(pairs), "-o", str(blank), "--key", str(key), *extra])
        return code, err.getvalue()

    def write_pairs(self, path, n):
        data = [{"request": f"о{i}", "old": f"с{i}", "new": f"н{i}"} for i in range(n)]
        Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_repeat_make_keeps_key_and_blank(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, pairs2 = Path(d, "pairs.json"), Path(d, "pairs2.json")
            blank, keyf = Path(d, "blind.md"), Path(d, "key.json")
            self.write_pairs(pairs, 3)
            self.write_pairs(pairs2, 5)
            self.assertEqual(self.run_make(d, pairs, blank, keyf, ("--seed", "5"))[0], 0)
            key_before = keyf.read_bytes()
            blank_before = blank.read_bytes()
            code, err = self.run_make(d, pairs2, blank, keyf, ("--seed", "6"))
            self.assertEqual(code, 2)
            self.assertIn("Ошибка", err)
            self.assertIn("уже есть", err)
            self.assertEqual(keyf.read_bytes(), key_before)
            self.assertEqual(blank.read_bytes(), blank_before)

    def test_existing_blank_alone_blocks_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, blank, keyf = Path(d, "pairs.json"), Path(d, "blind.md"), Path(d, "key.json")
            self.write_pairs(pairs, 3)
            blank.write_text("прошлый бланк", encoding="utf-8")
            code, err = self.run_make(d, pairs, blank, keyf)
            self.assertEqual(code, 2)
            self.assertIn(str(blank), err)
            self.assertIn("уже есть", err)
            self.assertEqual(blank.read_text(encoding="utf-8"), "прошлый бланк")
            self.assertFalse(keyf.exists())

    def test_existing_key_alone_blocks_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, blank, keyf = Path(d, "pairs.json"), Path(d, "blind.md"), Path(d, "key.json")
            self.write_pairs(pairs, 3)
            keyf.write_text("прошлый ключ", encoding="utf-8")
            code, err = self.run_make(d, pairs, blank, keyf)
            self.assertEqual(code, 2)
            self.assertIn(str(keyf), err)
            self.assertIn("уже есть", err)
            self.assertEqual(keyf.read_text(encoding="utf-8"), "прошлый ключ")
            self.assertFalse(blank.exists())

    def test_output_equal_to_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, keyf = Path(d, "pairs.json"), Path(d, "key.json")
            self.write_pairs(pairs, 3)
            before = pairs.read_bytes()
            code, err = self.run_make(d, pairs, pairs, keyf)
            self.assertEqual(code, 2)
            self.assertIn("один и тот же файл", err)
            self.assertEqual(pairs.read_bytes(), before)
            self.assertFalse(keyf.exists())

    def test_key_equal_to_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, blank = Path(d, "pairs.json"), Path(d, "blind.md")
            self.write_pairs(pairs, 3)
            before = pairs.read_bytes()
            code, err = self.run_make(d, pairs, blank, pairs)
            self.assertEqual(code, 2)
            self.assertIn("один и тот же файл", err)
            self.assertEqual(pairs.read_bytes(), before)
            self.assertFalse(blank.exists())

    def test_output_equal_to_key(self):
        with tempfile.TemporaryDirectory() as d:
            pairs, same = Path(d, "pairs.json"), Path(d, "same.json")
            self.write_pairs(pairs, 3)
            code, err = self.run_make(d, pairs, same, same)
            self.assertEqual(code, 2)
            self.assertIn("один и тот же файл", err)
            self.assertFalse(same.exists())

    def test_same_file_written_differently(self):
        with tempfile.TemporaryDirectory() as d:
            pairs = Path(d, "pairs.json")
            self.write_pairs(pairs, 3)
            os.mkdir(Path(d, "sub"))
            blank = os.path.join(d, "same.json")
            keyf = os.path.join(d, "sub", "..", "same.json")
            code, err = self.run_make(d, pairs, blank, keyf)
            self.assertEqual(code, 2)
            self.assertIn("один и тот же файл", err)
            self.assertFalse(os.path.exists(blank))


if __name__ == "__main__":
    unittest.main()
