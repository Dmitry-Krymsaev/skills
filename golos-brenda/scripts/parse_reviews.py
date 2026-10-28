"""Отзывы и вопросы WB / Ozon: CSV или .xlsx из кабинета → material.md.

Запуск: python3 parse_reviews.py reviews.csv|reviews.xlsx -o material.md [--kind вопрос]
Колонки ищутся по названию; не нашлись - скрипт покажет названия колонок шапки
(или скажет, что шапки нет), укажите --text-col / --answer-col / --rating-col.
Кодировка UTF-8 или Windows-1251, разделитель ; , или табуляция - определяются сами.
.xlsx читается напрямую (первый лист); старый .xls - сохраните как .xlsx или CSV.
Есть колонка даты - ответы идут от старых к новым, а при --max отбираются самые свежие;
строки без разобранной даты считаются самыми старыми;
в отзывах до двух третей мест отдано ответам на 1-3★. --max 0 - все ответы, без отбора.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

from anonymize import anonymize_text, mask_names, only_labels
from material import CLIENT, MANAGER, build, finish, parser, render

ANSWER = ("ответ", "ответ продавца", "текст ответа", "ответ на отзыв", "ответ на вопрос")
RATING = ("оценка", "рейтинг", "звезды", "количество звезд")
NAME_COLS = ("имя", "имя покупателя", "покупатель", "фио", "имя клиента", "имя пользователя", "пользователь",
             "автор", "автор отзыва", "имя автора")
NAME_LIKE = ("имя", "фио", "автор")  # незнакомый заголовок с такого начала - вероятно, колонка имени
TEXT = (
    ("достоинства", "Достоинства: "), ("недостатки", "Недостатки: "), ("комментарий", ""),
    ("текст отзыва", ""), ("отзыв", ""), ("текст", ""), ("вопрос", ""), ("текст вопроса", ""),
)
DATE = ("дата", "дата отзыва", "дата создания", "дата вопроса")
LOW_NUM, LOW_DEN = 2, 3  # до двух третей мест --max - ответам на 1-3★ (решение владельца)
NAMES = set(ANSWER) | set(RATING) | {name for name, _ in TEXT}
HEADER_LINES = 10  # шапку таблицы ищем в первых строках: над ней бывает заголовок выгрузки
STARS = re.compile(r"\d([.,]\d)?")  # в пометку «★» идёт только оценка, а не любое значение колонки
PERSONAL = ("имя", "фио", "телефон", "почта", "email", "адрес", "заказ", "артикул")
COLUMNS_SHOWN, COLUMN_WIDTH = 30, 40  # подсказка с колонками: не больше 30 названий по 40 знаков
XLSX_PART_LIMIT = 100 * 1024 * 1024  # одна распакованная часть xlsx: больше - не выгрузка отзывов, а мина
XLSX_TOTAL_LIMIT = 150 * 1024 * 1024  # все прочитанные части вместе
XLSX_MAX_COLS = 256  # колонки правее не читаем: в выгрузке отзывов их нет, а строка из 16384 пустых - раздувание
XLSX_MAX_ROWS = 200_000
XLSX_CELL_LIMIT = 32767  # длиннее ячейка Excel не бывает
XLSX_MAX_ROW_CELLS = 16_384  # столько колонок в Excel; больше <c> в одной строке - не выгрузка
XLSX_MAX_DEPTH = 32  # вложенность элементов: в листе Excel не глубже 8
XLSX_MAX_SHARED = 1_000_000  # общих строк
XLSX_MAX_CHARS = 20_000_000  # весь текст на выходе: общие строки умножаются ссылками
XLSX_MAX_TOKEN = 1024 * 1024  # между двумя «<» не больше: expat держит тег или атрибут целиком, а потом копирует
XLSX_MAX_NAMES = 1000  # разных имён элементов и атрибутов в части: expat запоминает каждое навсегда
_EPOCH = datetime(1899, 12, 30)  # от этого дня Excel считает даты
_DMY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})(?:[ T](\d{1,2}):(\d{2}))?")
_YMD = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?")
_TOO_BIG = "файл слишком большой для выгрузки отзывов"
_WIDE_BOMS = (b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")  # UTF-16 и UTF-32
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_ROW, _C, _V, _T, _SI, _SHEET = (f"{_NS}{name}" for name in ("row", "c", "v", "t", "si", "sheet"))


class XlsxError(Exception):
    pass


class TableError(Exception):
    """Таблицу (CSV) не удалось прочитать: кодировка, слишком длинная ячейка."""


def _looks_wide(data: bytes) -> bool:
    """UTF-16 / UTF-32: байтовая проверка DOCTYPE в них слепа. Excel пишет части в UTF-8."""
    return data.startswith(_WIDE_BOMS) or b"\x00" in data[:512]


class _Parts:
    """Части xlsx: каждая не больше XLSX_PART_LIMIT, все вместе не больше XLSX_TOTAL_LIMIT."""

    def __init__(self, z: zipfile.ZipFile):
        self.z, self.used = z, 0

    def read(self, name: str) -> bytes:
        size = self.z.getinfo(name).file_size  # размер из каталога: проверка до распаковки
        self.used += size
        if size > XLSX_PART_LIMIT or self.used > XLSX_TOTAL_LIMIT:
            raise XlsxError(_TOO_BIG)
        data = self.z.read(name)
        if _looks_wide(data) or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            raise ValueError("DOCTYPE или не UTF-8")  # в выгрузке Excel их не бывает
        if re.search(rb"<[^<]{%d,}" % XLSX_MAX_TOKEN, data):
            raise ValueError("слишком длинный тег или текст")  # в выгрузке Excel их не бывает
        return data


class _Done(Exception):
    """Нашли, что искали: разбор можно бросать (внутреннее)."""


class _Target:
    """Цель разбора expat. Дерево не строится: в памяти только то, что цель оставила себе.
    Глубина вложенности ограничена для всех частей."""

    def __init__(self):
        self.depth = 0
        self.names: set[str] = set()

    def start(self, tag, attrib):
        self.depth += 1
        if self.depth > XLSX_MAX_DEPTH:
            raise ValueError("слишком глубокая вложенность")
        self.names.add(tag)
        self.names.update(attrib)
        if len(self.names) > XLSX_MAX_NAMES:
            raise ValueError("слишком много разных имён")
        self.open(tag, attrib)

    def end(self, tag):
        self.shut(tag)
        self.depth -= 1

    def open(self, tag, attrib):
        pass

    def shut(self, tag):
        pass

    def data(self, text):
        pass

    def close(self):
        pass


def _parse(data: bytes, target: _Target) -> None:
    """Разбор кусками по 64 КБ: у expat нет дерева, а чтение идёт, пока цель не скажет _Done."""
    parser = ET.XMLParser(target=target)
    stream = io.BytesIO(data)
    try:
        while chunk := stream.read(1 << 16):
            parser.feed(chunk)
        parser.close()
    except _Done:
        pass


class _Find(_Target):
    def __init__(self, tag, test):
        super().__init__()
        self.tag, self.test, self.found = tag, test, None

    def open(self, tag, attrib):
        if tag == self.tag and self.test(attrib):
            self.found = attrib
            raise _Done


def _find(data: bytes, tag: str, test=lambda attrib: True) -> dict:
    """Атрибуты первого элемента tag, который прошёл test; остальное не читаем."""
    target = _Find(tag, test)
    _parse(data, target)
    if target.found is None:
        raise ValueError("элемент не найден")
    return target.found


class _Shared(_Target):
    """sharedStrings.xml → список строк (каждая не длиннее ячейки Excel)."""

    def __init__(self):
        super().__init__()
        self.items: list[str] = []
        self.pieces = self.sink = None
        self.room = 0

    def open(self, tag, attrib):
        if tag == _SI:
            if len(self.items) >= XLSX_MAX_SHARED:
                raise XlsxError(_TOO_BIG)
            self.pieces, self.room = [], XLSX_CELL_LIMIT
        elif tag == _T and self.pieces is not None:
            self.sink = self.pieces

    def data(self, text):
        if self.sink is not None and self.room > 0:
            self.sink.append(text[:self.room])
            self.room -= len(text)

    def shut(self, tag):
        if tag == _T:
            self.sink = None
        elif tag == _SI:
            self.items.append("".join(self.pieces or []))
            self.pieces = None


class _Cell:
    __slots__ = ("col", "kind", "v", "t")

    def __init__(self, col, kind):
        self.col, self.kind, self.v, self.t = col, kind, None, []


class _Sheet(_Target):
    """Лист → строки: emit({колонка: значение}) на каждую строку. Текст ячейки собирается
    не дальше XLSX_CELL_LIMIT знаков, ничего вне текущей строки не хранится."""

    def __init__(self, shared, emit):
        super().__init__()
        self.shared, self.emit = shared, emit
        self.rows = self.n = self.room = 0
        self.cells = self.cell = self.sink = None

    def open(self, tag, attrib):
        if tag == _ROW:
            self.rows += 1
            if self.rows > XLSX_MAX_ROWS:
                raise XlsxError("в файле больше 200 000 строк: выгрузите отзывы за период покороче")
            self.cells, self.n = {}, 0
        elif tag == _C and self.cells is not None:
            self.n += 1
            if self.n > XLSX_MAX_ROW_CELLS:
                raise ValueError("слишком много ячеек в строке")
            ref = attrib.get("r")
            col = _col(ref) if ref else self.n - 1
            self.cell = _Cell(col, attrib.get("t")) if col < XLSX_MAX_COLS else None
            self.room = XLSX_CELL_LIMIT
        elif self.cell is not None:
            if tag == _V and self.cell.v is None:
                self.cell.v = self.sink = []
            elif tag == _T:
                self.sink = self.cell.t

    def data(self, text):
        if self.sink is not None and self.room > 0:
            self.sink.append(text[:self.room])
            self.room -= len(text)

    def shut(self, tag):
        if tag == _V or tag == _T:
            self.sink = None
        elif tag == _C and self.cell is not None:
            cell, self.cell = self.cell, None
            if cell.kind == "s" and cell.v is not None:
                val = self.shared[int("".join(cell.v))]
            elif cell.kind == "inlineStr":
                val = "".join(cell.t)
            else:
                val = "".join(cell.v) if cell.v is not None else ""
            self.cells[cell.col] = _clean(val)
        elif tag == _ROW and self.cells is not None:
            cells, self.cells = self.cells, None
            self.emit(cells)


def _col(ref: str) -> int:
    n = 0
    for k, ch in enumerate(ref):
        if not ch.isalpha():
            break
        if k == 3:
            raise ValueError("колонка правее XFD")
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def _clean(val: str) -> str:
    return val.replace("\r\n", "\n").replace("\r", "\n")


def xlsx_text(path: str) -> str:
    """Первый лист .xlsx → текст CSV с «;»: дальше файл идёт тем же путём, что CSV."""
    try:
        with zipfile.ZipFile(path) as z:
            parts = _Parts(z)
            rid = _find(parts.read("xl/workbook.xml"), _SHEET).get(_RID)
            target = _find(parts.read("xl/_rels/workbook.xml.rels"), _PKG,
                           lambda attrib: attrib.get("Id") == rid).get("Target")
            part = target.lstrip("/") if target.startswith("/") else "xl/" + target
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                strings = _Shared()
                _parse(parts.read("xl/sharedStrings.xml"), strings)
                shared = strings.items
            out = io.StringIO()
            w = csv.writer(out, delimiter=";", lineterminator="\n")
            written = 0

            def emit(cells: dict[int, str]) -> None:
                nonlocal written
                written += w.writerow([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
                if written > XLSX_MAX_CHARS:  # считаем по ходу: после сборки размноженный текст уже занял бы память
                    raise XlsxError(_TOO_BIG)

            _parse(parts.read(part), _Sheet(shared, emit))
            return out.getvalue()
    except XlsxError:
        raise
    except Exception:  # битый zip, нет части, кривой XML: подробности пользователю не нужны
        raise XlsxError("не смог прочитать .xlsx. Откройте файл в Excel или Google Таблицах "
                        "и сохраните как CSV") from None


def norm(header: str) -> str:
    return " ".join(header.split()).casefold().replace("ё", "е")  # split() схлопывает и NBSP, и табы


def parse_date(cell: str) -> float | None:
    """Дата отзыва → дни от 30.12.1899, как в Excel. Не разобрал - None."""
    s = cell.strip()
    if re.fullmatch(r"\d{5}(?:[.,]\d+)?", s):
        return float(s.replace(",", "."))
    for rx, dmy in ((_DMY, True), (_YMD, False)):
        m = rx.match(s)
        if m:
            a, b, c, hh, mm = m.groups()
            y, mo, d = (int(c), int(b), int(a)) if dmy else (int(a), int(b), int(c))
            try:
                when = datetime(y, mo, d, int(hh or 0), int(mm or 0))
            except ValueError:
                return None
            return (when - _EPOCH).total_seconds() / 86400
    return None


def undated_note(n: int) -> str:
    """Сколько строк с ответом остались без разобранной даты (n > 0); число согласовано со словом «строка»."""
    if n % 10 == 1 and n % 100 != 11:
        return f"В {n} строке дата не разобралась - она взята как самая старая."
    return f"В {n} строках дата не разобралась - они взяты как самые старые."


def delimiter(line: str) -> str:
    return max(";,\t", key=line.count)


def known_cells(cells: list[str], names: list[str] | tuple[str, ...] = ()) -> bool:
    """Есть знакомое название колонки: из списков скрипта или из флагов (names)."""
    wanted = NAMES | {norm(n) for n in names}
    return any(norm(c) in wanted for c in cells)


def is_header(line: str, names: list[str] | tuple[str, ...] = ()) -> bool:
    return known_cells(next(csv.reader([line], delimiter=delimiter(line)), []), names)


def read_rows(path: str, names: list[str] | tuple[str, ...] = ()) -> tuple[list[dict[str, str]], list[str]]:
    """names - названия колонок из флагов --text-col / --answer-col / --rating-col: по ним тоже
    узнаётся шапка таблицы."""
    data = Path(path).read_bytes()
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise XlsxError("старый формат .xls: откройте файл в Excel или Google Таблицах "
                        "и сохраните как .xlsx или CSV")
    if data[:4] == b"PK\x03\x04":
        text = xlsx_text(path)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = data.decode("cp1251")
            except UnicodeDecodeError:  # в cp1251 есть байты без буквы (например 0x98)
                raise TableError("не смог прочитать таблицу: неизвестная кодировка. "
                                 "Сохраните файл как CSV UTF-8") from None
    lines = text.split("\n")
    try:  # ячейка длиннее предела модуля csv (131072 знака) или испорченный файл
        start = next((i for i, line in enumerate(lines[:HEADER_LINES]) if is_header(line, names)), 0)
        reader = csv.DictReader(io.StringIO("\n".join(lines[start:])), delimiter=delimiter(lines[start]))
        rows = list(reader)
        return rows, list(reader.fieldnames or [])
    except csv.Error:
        raise TableError("не смог прочитать таблицу: слишком длинная ячейка или испорченный файл") from None


def columns(headers: list[str], a: argparse.Namespace):
    """→ (колонка ответа, колонка оценки, [(колонка текста, приставка)])."""
    by = {norm(h): h for h in headers}
    answer = by.get(norm(a.answer_col)) if a.answer_col else next((by[n] for n in ANSWER if n in by), None)
    rating = by.get(norm(a.rating_col)) if a.rating_col else next((by[n] for n in RATING if n in by), None)
    if a.text_col:
        texts = [(by[norm(c)], "") for c in a.text_col if norm(c) in by]
    else:
        texts = [(by[n], prefix) for n, prefix in TEXT if n in by]
    return answer, rating, texts


def shown_columns(headers: list[str]) -> str:
    """Названия колонок для подсказки: обезличены, не больше COLUMNS_SHOWN по COLUMN_WIDTH знаков."""
    return ", ".join(anonymize_text(h)[:COLUMN_WIDTH] for h in headers[:COLUMNS_SHOWN])


def date_column(headers: list[str]) -> str | None:
    by = {norm(h): h for h in headers}
    return next((by[n] for n in DATE if n in by), None)


def name_column(headers: list[str], a: argparse.Namespace) -> str | None:
    by = {norm(h): h for h in headers}
    if a.name_col:
        return by.get(norm(a.name_col))
    return next((by[n] for n in NAME_COLS if n in by), None)


def main(argv: list[str] | None = None) -> int:
    p = parser("Отзывы и вопросы WB / Ozon: CSV или .xlsx → material.md", managers=False)
    p.add_argument("--kind", choices=("отзыв", "вопрос"), default="отзыв", help="что в файле")
    p.add_argument("--text-col", action="append", default=[],
                   help="колонка с текстом покупателя, можно несколько")
    p.add_argument("--answer-col", help="колонка с ответом продавца")
    p.add_argument("--rating-col", help="колонка с оценкой")
    p.add_argument("--name-col", help="колонка с именем покупателя: это имя скрипт вырежет из текстов")
    a = p.parse_args(argv)
    flag_names = [c for c in [*a.text_col, a.answer_col, a.rating_col, a.name_col] if c]
    entries = []  # (дата, ответ на 1-3★, диалог) - только строки с ответом
    had_date_col = by_date = False  # by_date: ответы действительно отсортированы по дате
    for path in a.input:
        try:
            rows, headers = read_rows(path, flag_names)
        except (XlsxError, TableError) as e:
            print(f"{path}: {e}.", file=sys.stderr)
            return 2
        answer, rating, texts = columns(headers, a)
        name_col = name_column(headers, a)
        date_col = date_column(headers)
        had_date_col = had_date_col or bool(date_col)
        if not answer or not texts:
            if not known_cells(headers, flag_names):
                # шапки нет: первая строка - уже данные (имена, телефоны), её не печатаем
                print(f"{path}: Не нашёл шапку таблицы в первых {HEADER_LINES} строках. "
                      "Укажите колонки флагами --text-col и --answer-col.", file=sys.stderr)
                return 2
            print(f"{path}: не нашёл колонки текста или ответа. Колонки в файле: {shown_columns(headers)}",
                  file=sys.stderr)
            print('Укажите их: --text-col "…" --answer-col "…"', file=sys.stderr)
            return 2
        if a.name_col and not name_col:
            print(f"{path}: не нашёл колонку имени «{a.name_col}». Колонки в файле: {shown_columns(headers)}",
                  file=sys.stderr)
            return 2
        if not name_col:
            for h in headers:
                if norm(h).startswith(NAME_LIKE) and h not in {answer, rating, *(c for c, _ in texts)}:
                    print(f"Внимание: колонка «{anonymize_text(h)[:COLUMN_WIDTH]}» похожа на имя покупателя, "
                          "но я её не узнал. Укажите её флагом --name-col, иначе имя останется в тексте.",
                          file=sys.stderr)
        if name_col in {answer, *(c for c, _ in texts)}:
            name_col = None  # колонку, которую сами назвали текстом или ответом, именем не считаем
        for name in [answer] + [c for c, _ in texts]:
            if norm(name).startswith(PERSONAL):
                print(f"Внимание: колонка «{name}» похожа на личные данные - проверьте material.md.",
                      file=sys.stderr)
        for row in rows:
            reply = (row.get(answer) or "").strip()
            if not reply:
                continue
            names = [row.get(name_col) or ""] if name_col else []
            reply = mask_names(reply, names)
            if only_labels(anonymize_text(reply)):
                continue  # build такой ответ выбросит: в отбор и в шапку он не идёт
            cells = [(prefix, mask_names(" ".join((row.get(c) or "").split()), names)) for c, prefix in texts]
            parts = [prefix + cell for prefix, cell in cells if cell]  # перевод строки только между частями
            stars = (row.get(rating) or "").strip() if rating else ""
            if not STARS.fullmatch(stars):
                stars = ""
            when = parse_date(row.get(date_col) or "") if date_col else None
            low = bool(stars) and float(stars.replace(",", ".")) <= 3
            entries.append((when, low, (a.kind.capitalize(), f"★{stars}" if stars else "",
                                        [(CLIENT, "\n".join(parts) or "(без текста)"), (MANAGER, reply)])))
    if had_date_col:
        undated = sum(1 for w, _, _ in entries if w is None)
        if undated < len(entries):  # хоть одна дата разобралась: строки без даты - самые старые
            entries.sort(key=lambda e: float("-inf") if e[0] is None else e[0])  # устойчиво: равные - в порядке файла
            by_date = True
            if undated:
                print(undated_note(undated), file=sys.stderr)
        elif entries:
            print("Не разобрал ни одной даты в колонке даты - беру ответы в порядке файла.", file=sys.stderr)
    total, taken = len(entries), None
    if a.kind == "отзыв" and a.max > 0 and total > a.max and any(low for _, low, _ in entries):
        lows = [i for i, (_, low, _) in enumerate(entries) if low]
        highs = [i for i, (_, low, _) in enumerate(entries) if not low]
        n_low = min(len(lows), max(a.max * LOW_NUM // LOW_DEN, a.max - len(highs)))
        n_high = a.max - n_low
        keep = sorted((lows[-n_low:] if n_low else []) + (highs[-n_high:] if n_high else []))
        entries = [entries[i] for i in keep]
        taken = f"{len(entries)} ({'свежие' if by_date else 'с конца выгрузки'}, из них 1-3★: {n_low}; всего {total})"
    raw = [d for _, _, d in entries]
    source = "отзывы WB / Ozon" if a.kind == "отзыв" else "вопросы WB / Ozon"
    return finish(render(build(raw, {CLIENT: CLIENT, MANAGER: MANAGER}), source,
                         0 if taken else a.max, taken=taken), a.output)


if __name__ == "__main__":
    sys.exit(main())
