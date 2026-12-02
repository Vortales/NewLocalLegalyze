"""law_refs.py — реквизиты правовых норм из действующей законодательной базы.

Зачем нужен модуль (v74)
------------------------
Клиент жил с зашитыми номерами норм: «ст. 12 Регламента», «статьи 27–28
Регламента», «пункт «б» части 1 статьи 23», «часть 1 статьи 16». Эти номера
были из прежней редакции Регламента подачи обращений. В действующем снимке
базы (52 акта, разбор от 30.11.2026) Регламент переиздан, и прежних статей в
нём физически нет: документ напечатал бы ссылку, которую нельзя подтвердить.

Модуль переводит клиента на правило «сначала смысл нормы, потом реквизит»:

1. у каждой ссылки есть СМЫСЛ («срок первичного рассмотрения обращения») и
   способ найти норму в базе (акт, статья или пункт, признака текста);
2. реквизит (номер статьи, части, пункта, срок в часах) клиент берёт ИЗ БАЗЫ,
   а не из строки в коде: если Генеральный прокурор перенесёт срок из пункта 1
   в пункт 3, печать поедет за базой, а не останется вчерашней;
3. если базы рядом нет (папку не положили, файл повреждён, акт переименован),
   печатается запасная строка — те же реквизиты, что подтверждены снимком от
   30.11.2026. Документ остаётся рабочим, а в диагностику уходит
   `law.ref.fallback`.

Нумерация актов без «Статья N»
------------------------------
Пользователь заметил: «нумерация на самом деле есть, но она автоматическая, и
парсер её не видел; возможно ли по порядку и по логике понять, какой это пункт
статьи». Да — возможно, и модуль это делает. Парсер базы
(`format=ultiparser/1`) сохраняет структуру поста: блоки `paragraph`,
`list_item`, `table`, `divider`. Автоматическая нумерация форума живёт именно
в порядке блоков `list_item` внутри главы:

    Глава I. Общие положения          → пункты 1–4
    Глава II. Правила подачи …        → пункты 1–6
    Глава III. Отказ и результаты …   → пункты 1–7

Номер пункта клиент НЕ хранит: он находит пункт по признаку текста
(`point_body`) и считает его порядковый номер в главе на каждом запуске.
Поэтому перестановка пунктов в базе меняет и напечатанный реквизит — ссылка
остаётся верной. Так «статьи 27–28 Регламента» превратились в «пункт 6 главы
III Регламента» (обжалование решений, действий и бездействия ОГП), а
«статья 16» — в «пункт 1 главы III» (основания отказа).

Если ни статей, ни пунктов в акте нет, действуют запасные политики
(`NO_NUMBERING_POLICY`): глава → носитель нормы из другого акта → только
название акта. Номер клиент не выдумывает никогда.

Что читать из кода
------------------
* `load_base()` — снимок базы (лениво: 52 файла на 14 МБ не разбираются
  целиком, читаются только нужные акты);
* `law_ref(key)` — реквизит нормы для места печати;
* `law_fact(key, group)` — число из нормы (например, срок в часах);
* `preamble_basis()` — три строки вводной части постановления;
* `request_basis(kind)` — реквизиты для заявки в чат (короткая форма);
* `explain(key)` — почему ссылка разрешилась именно так (для диагностики);
* `missing_refs()` / `base_status()` — самопроверка: какие ссылки не
  подтвердились базой и какой снимок сейчас прочитан.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

try:                                    # диагностика необязательна (тесты)
    import diagnostics as diag
except Exception:                       # pragma: no cover - защита импорта
    diag = None


#: Где лежит снимок базы. `law_base` — папка v74 (пользователь обновляет её
#: вместе с `Memphis.enc`); `reestr` — прежняя папка с одним уставом, она
#: осталась для `default_regulation_path()`, поэтому искать начинаем с новой.
LAW_BASE_DIRS = ("law_base", "reestr")


def data_roots() -> tuple:
    """Корни, в которых может лежать `data/` со снимком базы (порядок важен).

    Папка exe → ресурсы сборки → папка модуля → постоянная папка приложения
    (`%APPDATA%/Legalyze`). Тот же порядок, что в `main._program_dir()` (v35):
    в сборке Nuitka `__file__` указывает внутрь `Legalyze.dist` или во
    временную папку распаковки, а пользователь кладёт снимок базы рядом с exe
    — вместе с `Memphis.enc`. Без перебора корней в собранной программе
    находилась бы только копия, уехавшая внутрь сборки, то есть клиент всегда
    печатал бы запасные строки.
    """
    roots = []
    try:
        import sys
        if getattr(sys, "frozen", False) or "__compiled__" in globals():
            roots.append(Path(sys.executable).resolve().parent)
    except Exception:                       # pragma: no cover - защита
        pass
    try:
        import config
        roots.append(Path(config.RESOURCE_DIR))
    except Exception:                       # pragma: no cover - защита
        pass
    roots.append(Path(__file__).resolve().parent)
    try:
        import config
        roots.append(Path(config.APP_DIR))
    except Exception:                       # pragma: no cover - защита
        pass
    seen, unique = set(), []
    for root in roots:
        key = str(root)
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return tuple(unique)


def find_law_folder(roots=None) -> tuple:
    """Первая непустая папка снимка: `(folder, paths, searched)`.

    `searched` — какие корни и подпапки проверены (для диагностики и для
    ответа «куда же класть базу», если клиент её не нашёл).
    """
    searched = []
    for root in (roots if roots is not None else data_roots()):
        base_root = Path(root) / "data"
        for name in LAW_BASE_DIRS:
            candidate = base_root / name
            searched.append(str(candidate))
            try:
                if not candidate.is_dir():
                    continue
                found = sorted(candidate.glob("*.json"))
            except Exception:               # pragma: no cover - защита
                continue
            if found:
                return candidate, found, tuple(searched)
    return None, [], tuple(searched)


# --------------------------------------------------------------------------- #
#  Политика для актов, где номеров нет вовсе
# --------------------------------------------------------------------------- #

#: Восстановленная нумерация: «пункт 6 главы III Регламента …». Номер пункта
#: считается по порядку блоков `list_item` внутри главы (см. докстринг).
NO_NUMBERING_POINTS = "points"
#: Только глава: «глава III Регламента …».
NO_NUMBERING_CHAPTER = "chapter"
#: Носитель нормы: название акта без номера + норма из другого акта, где номер
#: есть: «Регламентом … и статьёй 10.6 Устава Офиса Генерального Прокурора».
NO_NUMBERING_CARRIER = "carrier"
#: Только название акта, без номера и без добавок.
NO_NUMBERING_ACT_ONLY = "act_only"

NO_NUMBERING_POLICY = NO_NUMBERING_POINTS


# --------------------------------------------------------------------------- #
#  Названия актов в нужных падежах
# --------------------------------------------------------------------------- #

ACT_CONSTITUTION_NOM = "Конституция штата Сан-Андреас"
ACT_CONSTITUTION_GEN = "Конституции штата Сан-Андреас"
ACT_GOV_LAW_NOM = ("Закон «О деятельности офиса Генерального прокурора штата "
                   "San-Andreas»")
ACT_GOV_LAW_GEN = ("Закона «О деятельности офиса Генерального прокурора штата "
                   "San-Andreas»")
ACT_GOV_CHARTER_NOM = "Устав Офиса Генерального Прокурора"
ACT_GOV_CHARTER_GEN = "Устава Офиса Генерального Прокурора"
ACT_PROCEDURE_NOM = "Процессуальный кодекс штата Сан-Андреас"
ACT_PROCEDURE_GEN = "Процессуального кодекса штата Сан-Андреас"
ACT_ETHICS_GEN = "Этического кодекса штата Сан-Андреас"

REG_NOM = ("Регламент подачи обращений в Офис Генерального прокурора штата "
           "San-Andreas")
REG_GEN = ("Регламента подачи обращений в Офис Генерального прокурора штата "
           "San-Andreas")
REG_INS = ("Регламентом подачи обращений в Офис Генерального прокурора штата "
           "San-Andreas")
REG_NOM_SHORT = "Регламент подачи обращений в Офис Генерального прокурора"
REG_GEN_SHORT = "Регламента подачи обращений в Офис Генерального прокурора"
REG_INS_SHORT = "Регламентом подачи обращений в Офис Генерального прокурора"

#: Сокращения для заявок в чат: там реквизиты пишутся служебно и коротко
#: («ч. 6 ст. 8 Закона об ОГП»), а в документе — полностью.
GOV_LAW_ABBR = "Закона об ОГП"
CHARTER_ABBR = "Устава ОГП"
PROCEDURE_ABBR = "Процессуального кодекса"
ETHICS_ABBR = "Этического кодекса"
REG_ABBR = "Регламента подачи обращений"


# --------------------------------------------------------------------------- #
#  Разбор акта
# --------------------------------------------------------------------------- #

def _norm(text: str) -> str:
    """Сравнимый вид текста: NFKC, ё→е, регистр, пробелы."""
    flat = " ".join(str(text or "").split())
    flat = unicodedata.normalize("NFKC", flat)
    return flat.replace("ё", "е").replace("Ё", "Е").lower()


#: Заголовок статьи. Терпим к склейке «Статья 10.2. Сроки…1. Срок первичного…»
#: (Устав ОГП в снимке лежит одним куском без переносов).
_ARTICLE_HEAD = re.compile(r"Статья\s+(\d+(?:[.\u2013\u2014-]\d+)?)\.?\s*",
                           re.IGNORECASE)

#: Заголовок главы: «Глава III. Отказ и результаты рассмотрения».
_CHAPTER_HEAD = re.compile(r"^Глава\s+([IVXLCDM]+|\d+)\s*[.．]?\s*(.*)$",
                           re.IGNORECASE | re.UNICODE)


@dataclass
class Article:
    """Статья акта: номер, заголовок и тело (текст до следующей статьи)."""

    num: str
    title: str
    body: str

    def has_part(self, part: str) -> bool:
        return bool(re.search(rf"ч\.\s*{re.escape(str(part))}\b", self.body))


@dataclass
class Point:
    """Пункт акта без нумерованных статей.

    Номер (`ordinal`) восстановлен клиентом: это порядковый номер блока
    `list_item` внутри главы. `chapter` — римское или арабское обозначение
    главы дословно из базы («III»), `chapter_title` — её название.
    """

    ordinal: int
    text: str
    chapter: str = ""
    chapter_title: str = ""

    @property
    def ref(self) -> str:
        """«пункт 6 главы III» — короткая форма для diagnostics."""
        if self.chapter:
            return f"пункт {self.ordinal} главы {self.chapter}"
        return f"пункт {self.ordinal}"


@dataclass
class Chapter:
    """Глава акта: обозначение, название и пункты по порядку."""

    roman: str
    title: str
    points: list

    @property
    def label(self) -> str:
        title = str(self.title or "").strip(" .")
        return f"глава {self.roman}" + (f". {title}" if title else "")


@dataclass
class Act:
    """Один акт снимка базы."""

    path: Path
    title: str
    parsed_at: str
    text: str
    blocks: list
    sections: list

    # -- статьи -------------------------------------------------------------
    @property
    def articles(self) -> list:
        """Список статей (лениво не делаем: акт и так читается целиком)."""
        if getattr(self, "_articles", None) is None:
            self._articles = _split_articles(self.text)
        return self._articles

    @property
    def has_articles(self) -> bool:
        return bool(self.articles)

    def article(self, num: str = "", title: str = ""):
        """Статья по номеру («10.2») или по regex заголовка."""
        wanted = str(num or "").strip()
        for item in self.articles:
            if wanted and item.num == wanted:
                return item
        if title:
            needle = re.compile(title, re.IGNORECASE)
            for item in self.articles:
                if needle.search(item.title or "") or needle.search(
                        (item.body or "")[:160]):
                    return item
        return None

    # -- главы и пункты -----------------------------------------------------
    @property
    def chapters(self) -> list:
        """Главы с пунктами: из блоков поста, а если их нет — из строк текста."""
        if getattr(self, "_chapters", None) is None:
            self._chapters = (_chapters_from_blocks(self.blocks)
                              or _chapters_from_text(self.text))
        return self._chapters

    @property
    def points(self) -> list:
        """Все пункты акта одним списком (по главам, по порядку)."""
        return [point for chapter in self.chapters for point in chapter.points]

    def find_point(self, pattern: str, chapter: str = ""):
        """Пункт по признаку текста. `chapter` — ожидаемое обозначение главы."""
        needle = re.compile(pattern, re.IGNORECASE | re.UNICODE)
        candidates = self.points
        if chapter:
            wanted = _norm(chapter)
            preferred = [point for point in candidates
                         if _norm(point.chapter) == wanted]
            candidates = preferred or candidates
        for point in candidates:
            if needle.search(point.text or ""):
                return point
        return None

    def find_chapter(self, pattern: str = ""):
        """Глава по названию (или первая, если признак не задан)."""
        if not self.chapters:
            return None
        if not pattern:
            return self.chapters[0]
        needle = re.compile(pattern, re.IGNORECASE | re.UNICODE)
        for chapter in self.chapters:
            if needle.search(chapter.title or ""):
                return chapter
        return None

    def chapter_of(self, needle_text: str):
        """В какой главе встречается текст: «глава III» (или пустая строка)."""
        low = _norm(needle_text)
        if not low:
            return None
        for chapter in self.chapters:
            for point in chapter.points:
                if low in _norm(point.text):
                    return chapter
        return None

    def section_of(self, pattern: str) -> str:
        """Заголовок раздела до глав («Форма подачи обращения в ОГП»)."""
        needle = re.compile(pattern, re.IGNORECASE | re.UNICODE)
        for block in self.blocks:
            if block.get("type") == "paragraph" and needle.search(
                    str(block.get("text") or "")):
                return " ".join(str(block.get("text") or "").split())
        for line in (self.text or "").splitlines():
            if needle.search(line) and len(line.strip()) < 90:
                return " ".join(line.split())
        return ""


def _split_articles(text: str) -> list:
    """Текст акта → список статей. Заголовок статьи идёт в `title`."""
    flat = unicodedata.normalize("NFKC", str(text or ""))
    heads = list(_ARTICLE_HEAD.finditer(flat))
    articles = []
    for index, match in enumerate(heads):
        end = heads[index + 1].start() if index + 1 < len(heads) else len(flat)
        body = flat[match.end():end]
        title = ""
        for line in body.splitlines():
            line = line.strip()
            if line:
                title = line[:160]
                break
        if not title:
            title = " ".join(body.split())[:160]
        articles.append(Article(num=match.group(1), title=title,
                                body=" ".join(body.split())))
    return articles


def _chapters_from_blocks(blocks: list) -> list:
    """Главы и пункты из структуры поста (`paragraph` + `list_item`).

    Автоматическая нумерация форума в снимке не хранится, зато хранится
    порядок блоков: заголовок «Глава N» — это `paragraph`, а пункты главы —
    идущие за ним `list_item`. Номер пункта = порядковый номер блока внутри
    главы, поэтому он всегда следует за текущей редакцией акта.
    """
    chapters, current, ordinal = [], None, 0
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        kind = str(block.get("type") or "")
        text = " ".join(unicodedata.normalize("NFKC",
                                              str(block.get("text") or "")).split())
        if kind == "paragraph":
            match = _CHAPTER_HEAD.match(text)
            if match:
                current = Chapter(roman=match.group(1), title=match.group(2),
                                  points=[])
                chapters.append(current)
                ordinal = 0
            elif _CHAPTER_HEAD.match(text) is None and current is None:
                continue
        elif kind == "list_item" and current is not None:
            ordinal += 1
            current.points.append(Point(ordinal=ordinal, text=text,
                                        chapter=current.roman,
                                        chapter_title=current.title))
    return [chapter for chapter in chapters if chapter.points]


def _chapters_from_text(text: str) -> list:
    """То же по строкам текста, если блоков в снимке нет.

    Пунктом считаем строку-маркер («- …», «• …», «1) …») внутри главы; если
    глав в акте нет, все маркеры идут в одну главу с пустым обозначением.
    """
    flat = unicodedata.normalize("NFKC", str(text or ""))
    chapters, current, ordinal = [], None, 0
    bullet = re.compile(r"^\s*(?:[-•–—]|\d+[).])\s*(.+)$")
    for raw in flat.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        match = _CHAPTER_HEAD.match(line)
        if match:
            current = Chapter(roman=match.group(1), title=match.group(2),
                              points=[])
            chapters.append(current)
            ordinal = 0
            continue
        item = bullet.match(line)
        if item and len(item.group(1)) > 40:
            if current is None:
                current = Chapter(roman="", title="", points=[])
                chapters.append(current)
            ordinal += 1
            current.points.append(Point(ordinal=ordinal, text=item.group(1),
                                        chapter=current.roman,
                                        chapter_title=current.title))
    return [chapter for chapter in chapters if chapter.points]


def _act_from_json(path: Path):
    """JSON снимка → `Act` (или None, если файл не читается)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    posts = data.get("posts") or []
    texts, blocks = [], []
    for post in posts:
        if not isinstance(post, dict):
            continue
        chunk = unicodedata.normalize("NFKC", str(post.get("text") or ""))
        if chunk:
            texts.append(chunk)
        for block in (post.get("blocks") or []):
            if isinstance(block, dict):
                blocks.append(block)
    return Act(path=Path(path),
               title=str(data.get("title") or Path(path).stem),
               parsed_at=str(data.get("parsed_at") or ""),
               text="\n".join(texts),
               blocks=blocks,
               sections=[s for s in (data.get("sections") or [])
                         if isinstance(s, dict)])


class LawBase:
    """Снимок законодательной базы: файлы актов и поиск по названию.

    Загрузка ленивая: в снимке 52 файла на 14 МБ, а постановлению нужны
    пять-семь актов, поэтому JSON разбирается только у найденного акта и
    кэшируется. Дата снимка читается из заголовков файлов (первые байты), без
    разбора всего текста.
    """

    def __init__(self, paths=(), folder=None, searched=()):
        self.paths = [Path(item) for item in paths]
        self.folder = folder
        #: Какие папки проверены перед тем, как снимок найден (или не найден):
        #: ответ на «куда же класть базу», если клиент её не видит.
        self.searched = tuple(str(item) for item in searched)
        self._acts: dict = {}
        self._parsed_at = ""

    def __bool__(self) -> bool:
        return bool(self.paths)

    @property
    def count(self) -> int:
        return len(self.paths)

    @property
    def parsed_at(self) -> str:
        """Самая свежая дата разбора в снимке («2026-11-30 13:44:33»)."""
        if self._parsed_at:
            return self._parsed_at
        stamps = []
        for path in self.paths:
            try:
                with path.open("r", encoding="utf-8", errors="ignore") as handle:
                    head = handle.read(900)
            except Exception:
                continue
            match = re.search(r"\"parsed_at\"\s*:\s*\"([^\"]+)\"", head)
            if match:
                stamps.append(match.group(1))
        self._parsed_at = sorted(stamps)[-1] if stamps else ""
        return self._parsed_at

    def load(self, path: Path):
        """Акт из файла (кэшируется)."""
        key = str(path)
        if key not in self._acts:
            self._acts[key] = _act_from_json(Path(path))
        return self._acts[key]

    def find(self, fragment: str):
        """Акт по фрагменту названия (регистр, ё/е и пробелы не важны).

        Название ищется по имени файла — в базе оно совпадает с `title`, а
        читать ради этого весь JSON не нужно.
        """
        needle = _norm(fragment)
        if not needle:
            return None
        best = None
        for path in self.paths:
            stem = _norm(path.stem)
            if needle in stem and (best is None or len(path.stem) < len(best.stem)):
                best = path
        return self.load(best) if best is not None else None

    def titles(self) -> list:
        return [path.stem for path in self.paths]


_CACHE: dict = {}


def load_base(data_dir=None, reload: bool = False) -> LawBase:
    """Снимок базы из `data/law_base/` (первая непустая папка выигрывает).

    `data_dir` — переопределить корень (тесты кладут снимок во временную
    папку). Отсутствие базы — не ошибка: возвращаем пустой `LawBase`, а
    печать уходит на запасные строки.
    """
    key = str(data_dir or "")
    if not reload and key in _CACHE:
        return _CACHE[key]
    if data_dir:
        # тесты и ручной вызов: `data_dir` — сам каталог `data`
        folder, paths = None, []
        for name in LAW_BASE_DIRS:
            candidate = Path(data_dir) / name
            if candidate.is_dir():
                found = sorted(candidate.glob("*.json"))
                if found:
                    folder, paths = candidate, found
                    break
        searched = tuple(str(Path(data_dir) / name) for name in LAW_BASE_DIRS)
    else:
        folder, paths, searched = find_law_folder()
    base = LawBase(paths, folder, searched)
    _CACHE[key] = base
    if diag is not None:
        try:
            if base:
                diag.event("law.base.loaded", acts=base.count,
                           folder=str(folder or "")[-80:],
                           parsed_at=base.parsed_at)
            else:
                diag.event("law.base.missing", dirs=",".join(LAW_BASE_DIRS),
                           searched="|".join(searched)[-400:])
        except Exception:
            pass
    return base


# --------------------------------------------------------------------------- #
#  Ссылка: смысл нормы → реквизит из базы
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class LawRef:
    """Одна правовая ссылка: как найти её в базе и как напечатать.

    * `act` — фрагмент названия акта в базе;
    * `article_num` / `article_title` — какая статья нужна (номер дословно или
      regex по заголовку);
    * `body` — regex по телу статьи с именованными группами (`part`, `point`,
      `hours`): группы подставляются в `render`, поэтому номер части, пункта и
      даже срок следуют за базой;
    * `parts` — какие части статьи должны существовать (вводная Закона об ОГП);
    * `sub_articles` — какие подстатьи должны существовать рядом («9.1–9.3» у
      мер прокурорского реагирования): в `render` подставляется `{subs_note}`;
    * `point_body` — regex по тексту пункта для актов БЕЗ нумерованных статей
      (Регламент подачи обращений): номер пункта клиент считает сам, по
      порядку блоков в главе;
    * `chapter` — ожидаемое обозначение главы («III»); если в базе пункт
      оказался в другой главе, печатается фактическая — база важнее ожидания;
    * `render` — шаблон в том падеже, в котором ссылка печатается;
    * `fallback` — что печатать, если базы нет или норма в ней не найдена
      (исправленный литерал v74, а не устаревший номер v72);
    * `carrier` — ссылка-носитель для политики `NO_NUMBERING_CARRIER`;
    * `no_numbering` — название акта в нужном падеже для политики `act_only`.
    """

    key: str
    meaning: str
    act: str
    render: str
    fallback: str
    article_num: str = ""
    article_title: str = ""
    body: str = ""
    point_body: str = ""
    chapter: str = ""
    carrier: str = ""
    no_numbering: str = ""
    parts: tuple = ()
    sub_articles: tuple = ()

    def describe(self) -> str:
        return f"{self.key}: {self.meaning}"


def _russian_list(numbers: tuple) -> str:
    """(1, 2, 6) → «1, 2 и 6»."""
    items = [str(item) for item in numbers if str(item).strip()]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " и " + items[-1]


#: Реестр ссылок. Ключ выбирается по МЕСТУ печати (падеж зашит в `render`),
#: поэтому одна и та же норма встречается несколько раз — это не дубли, а
#: разные падежные формы и разные акты-носители одного реквизита.
LAW_REFS: dict = {
    # ── вводная часть постановления («руководствуясь …, а также …») ────────
    "preamble_constitution": LawRef(
        key="preamble_constitution",
        meaning="полномочия Офиса Генерального прокурора: часть 1 — место в "
                "структуре Департамента юстиции и подотчётность Сенату, "
                "часть 2 — надзор за соблюдением законности (вводная)",
        act="Конституция штата Сан-Андреас",
        article_num="36",
        parts=("1", "2"),
        render="частями {list} статьи {num} " + ACT_CONSTITUTION_GEN,
        fallback="частями 1 и 2 статьи 36 " + ACT_CONSTITUTION_GEN),
    "preamble_gov_law": LawRef(
        key="preamble_gov_law",
        meaning="рассмотрение и разрешение обращений в ОГП (вводная)",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        article_title=r"Рассмотрение и разрешение заявлений",
        parts=("1", "2", "6"),
        render="частями {list} статьи {num} " + ACT_GOV_LAW_GEN,
        fallback="частями 1, 2 и 6 статьи 8 " + ACT_GOV_LAW_GEN),
    "preamble_reglament": LawRef(
        key="preamble_reglament",
        meaning="порядок подачи и рассмотрения обращений (вводная): глава II "
                "Регламента — правила подачи и рассмотрения",
        act="Регламент подачи обращений",
        point_body=r"После предварительного изучения ОГП принимает обращение",
        chapter="II",
        render="главой {chapter} " + REG_GEN,
        fallback="главой II " + REG_GEN,
        carrier="gov_charter_appeals_by",
        no_numbering=REG_INS),
    "preamble_charter": LawRef(
        key="preamble_charter",
        meaning="приём, регистрация и предварительное изучение обращения "
                "(вводная): статья 10.6 Устава ОГП",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Работа с обращениями",
        body=r"(?P<point>\d+)\.\s*Сотрудники обязаны принимать",
        render="статьёй {num} " + ACT_GOV_CHARTER_GEN,
        fallback="статьёй 10.6 " + ACT_GOV_CHARTER_GEN),
    # ── сроки рассмотрения ────────────────────────────────────────────────
    "deadline_primary": LawRef(
        key="deadline_primary",
        meaning="срок первичного рассмотрения обращения (принятие либо отказ)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=(r"(?P<point>\d+)\.\s*Срок первичного рассмотрения[^0-9]{0,220}?"
              r"не более\s*(?P<hours>\d+)\s*час"),
        render="пункт {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пункт 1 статьи 10.2 " + ACT_GOV_CHARTER_GEN),
    "deadline_primary_by": LawRef(
        key="deadline_primary_by",
        meaning="то же, творительный падеж («в соответствии с …»)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=(r"(?P<point>\d+)\.\s*Срок первичного рассмотрения[^0-9]{0,220}?"
              r"не более\s*(?P<hours>\d+)\s*час"),
        render="пунктом {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пунктом 1 статьи 10.2 " + ACT_GOV_CHARTER_GEN),
    "deadline_full": LawRef(
        key="deadline_full",
        meaning="срок полного рассмотрения обращения по существу",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=(r"(?P<point>\d+)\.\s*Срок полного рассмотрения[^0-9]{0,220}?"
              r"не более\s*(?P<hours>\d+)\s*час"),
        render="пункт {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пункт 2 статьи 10.2 " + ACT_GOV_CHARTER_GEN),
    "deadline_full_by": LawRef(
        key="deadline_full_by",
        meaning="то же, творительный падеж («в соответствии с …»)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=(r"(?P<point>\d+)\.\s*Срок полного рассмотрения[^0-9]{0,220}?"
              r"не более\s*(?P<hours>\d+)\s*час"),
        render="пунктом {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пунктом 2 статьи 10.2 " + ACT_GOV_CHARTER_GEN),
    "deadline_rule_reglament": LawRef(
        key="deadline_rule_reglament",
        meaning="сроки рассмотрения устанавливает законодательство, а при "
                "отсутствии специального порядка — Устав ОГП (глава I)",
        act="Регламент подачи обращений",
        point_body=r"Сроки рассмотрения устанавливаются законодательством",
        chapter="I",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 4 главы I " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "deadline_rule_reglament_by": LawRef(
        key="deadline_rule_reglament_by",
        meaning="то же, творительный падеж («в соответствии с пунктом 4 "
                "главы I …»)",
        act="Регламент подачи обращений",
        point_body=r"Сроки рассмотрения устанавливаются законодательством",
        chapter="I",
        render="пунктом {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пунктом 4 главы I " + REG_GEN_SHORT,
        no_numbering=REG_INS_SHORT),
    # ── работа с обращениями и требования к решениям (Устав ОГП) ──────────
    "gov_charter_appeals": LawRef(
        key="gov_charter_appeals",
        meaning="работа с обращениями: приём, регистрация, решение в сроки",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Работа с обращениями",
        body=r"(?P<point>\d+)\.\s*Сотрудники обязаны принимать",
        render="статья {num} " + ACT_GOV_CHARTER_GEN,
        fallback="статья 10.6 " + ACT_GOV_CHARTER_GEN),
    "gov_charter_appeals_by": LawRef(
        key="gov_charter_appeals_by",
        meaning="то же, творительный падеж («и статьёй 10.6 …»)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Работа с обращениями",
        body=r"(?P<point>\d+)\.\s*Сотрудники обязаны принимать",
        render="статьёй {num} " + ACT_GOV_CHARTER_GEN,
        fallback="статьёй 10.6 " + ACT_GOV_CHARTER_GEN),
    "refusal_requirements": LawRef(
        key="refusal_requirements",
        meaning="отказ: обстоятельства, основание, мотивировка, обжалование",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Требования к официальным документам и решениям",
        body=r"(?P<point>\d+)\.\s*Решение об отказе в рассмотрении обращения",
        render="пункт {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пункт 2 статьи 10.4 " + ACT_GOV_CHARTER_GEN),
    "refusal_requirements_by": LawRef(
        key="refusal_requirements_by",
        meaning="то же, творительный падеж",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Требования к официальным документам и решениям",
        body=r"(?P<point>\d+)\.\s*Решение об отказе в рассмотрении обращения",
        render="пунктом {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пунктом 2 статьи 10.4 " + ACT_GOV_CHARTER_GEN),
    # ── Регламент подачи обращений: восстановленные пункты глав ───────────
    "reglament_accept": LawRef(
        key="reglament_accept",
        meaning="после предварительного изучения ОГП принимает обращение либо "
                "мотивированно отказывает (прежняя «статья 14»)",
        act="Регламент подачи обращений",
        point_body=r"После предварительного изучения ОГП принимает обращение",
        chapter="II",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 4 главы II " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_form": LawRef(
        key="reglament_form",
        meaning="что указывается в обращении: заявитель, контакты, "
                "обстоятельства и просьба, лицо или орган, доказательства, "
                "представитель (прежняя «статья 5»)",
        act="Регламент подачи обращений",
        point_body=r"В обращении указываются",
        chapter="II",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 2 главы II " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_amend": LawRef(
        key="reglament_amend",
        meaning="до принятия обращение можно исправлять и дополнять "
                "(«оставить без движения»)",
        act="Регламент подачи обращений",
        point_body=r"До принятия обращения его можно исправлять и дополнять",
        chapter="II",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 5 главы II " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_refusal_grounds": LawRef(
        key="reglament_refusal_grounds",
        meaning="когда допускается отказ: нельзя установить заявителя, не "
                "подтверждены полномочия, вопрос вне полномочий ОГП, тот же "
                "вопрос уже рассмотрен (прежняя «статья 16»)",
        act="Регламент подачи обращений",
        point_body=r"отказ допускается, когда",
        chapter="III",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 1 главы III " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_refusal_content": LawRef(
        key="reglament_refusal_content",
        meaning="отказ содержит причину, основание и порядок обжалования; "
                "иные основания запрещены (прежняя «статья 27»)",
        act="Регламент подачи обращений",
        point_body=r"Отказ должен содержать причину, основание и порядок обжалования",
        chapter="III",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 3 главы III " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_stop": LawRef(
        key="reglament_stop",
        meaning="рассмотрение прекращается при отзыве обращения, утрате "
                "предмета или по другому законному основанию (прежняя "
                "«статья 25»)",
        act="Регламент подачи обращений",
        point_body=r"Рассмотрение прекращается при отзыве обращения",
        chapter="III",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 4 главы III " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_final_decision": LawRef(
        key="reglament_final_decision",
        meaning="итоговое решение: обстоятельства, оценка доказательств, "
                "правовое обоснование, принятые меры и порядок обжалования "
                "(прежняя «статья 23»)",
        act="Регламент подачи обращений",
        point_body=r"Итоговое решение содержит установленные обстоятельства",
        chapter="III",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 5 главы III " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_appeal": LawRef(
        key="reglament_appeal",
        meaning="решения, действия и бездействие ОГП обжалуются "
                "уполномоченному прокурору или в суд (прежние «статьи 27–28»)",
        act="Регламент подачи обращений",
        point_body=r"можно обжаловать уполномоченному прокурору или в суд",
        chapter="III",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 6 главы III " + REG_GEN_SHORT,
        no_numbering=REG_NOM_SHORT),
    "reglament_appeal_by": LawRef(
        key="reglament_appeal_by",
        meaning="то же, творительный падеж (вводная часть постановления)",
        act="Регламент подачи обращений",
        point_body=r"можно обжаловать уполномоченному прокурору или в суд",
        chapter="III",
        render="пунктом {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пунктом 6 главы III " + REG_GEN_SHORT,
        no_numbering=REG_INS_SHORT),
    # ── обжалование решения ───────────────────────────────────────────────
    "appeal_right": LawRef(
        key="appeal_right",
        meaning="отказ, переадресация и прекращение обжалуются вышестоящему "
                "прокурору, Генеральному прокурору, заместителю либо в суд",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Решения об отказе в рассмотрении обращения",
        render="часть {part} статьи {num} " + ACT_GOV_LAW_GEN,
        fallback="часть 15 статьи 8 " + ACT_GOV_LAW_GEN),
    "appeal_deadline_rule": LawRef(
        key="appeal_deadline_rule",
        meaning="сроки и порядок обжалования определяет процессуальный кодекс",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Сроки и порядок такого обжалования",
        render="часть {part} статьи {num} " + ACT_GOV_LAW_GEN,
        fallback="часть 16 статьи 8 " + ACT_GOV_LAW_GEN),
    "appeal_deadline_same": LawRef(
        key="appeal_deadline_same",
        meaning="то же, коротко: «часть 16 той же статьи» (не повторяем "
                "длинное название акта в одном предложении)",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Сроки и порядок такого обжалования",
        render="часть {part} той же статьи",
        fallback="часть 16 той же статьи"),
    "appeal_procedure_code": LawRef(
        key="appeal_procedure_code",
        meaning="право на обжалование процессуальных действий и решений",
        act="Процессуальный кодекс",
        article_title=r"Право на обжалование процессуальных действий",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Действия \(бездействие\) и решения суда",
        render="статья {num} " + ACT_PROCEDURE_GEN,
        fallback="статья 9 " + ACT_PROCEDURE_GEN),
    # ── решение по существу, отказ в удовлетворении, передача в суд ────────
    "final_decision": LawRef(
        key="final_decision",
        meaning="рассмотрение обращения по существу и решение по нему",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=r"(?P<point>\d+)\.\s*Срок полного рассмотрения",
        render="пункт {point} статьи {num} " + ACT_GOV_CHARTER_GEN,
        fallback="пункт 2 статьи 10.2 " + ACT_GOV_CHARTER_GEN),
    "refusal_grounds": LawRef(
        key="refusal_grounds",
        meaning="основания отказа в принятии обращения к рассмотрению "
                "(«обстоятельства, предусмотренные …»): пункт главы III "
                "Регламента и требования Устава ОГП к содержанию отказа",
        act="Регламент подачи обращений",
        point_body=r"отказ допускается, когда",
        chapter="III",
        render=("пунктом {point} главы {chapter} " + REG_GEN_SHORT
                + " и {carrier}"),
        fallback=REG_INS + " и {carrier}",
        carrier="refusal_requirements_by",
        no_numbering=REG_INS),
    "refusal_in_satisfaction": LawRef(
        key="refusal_in_satisfaction",
        meaning="отказ в удовлетворении обращения: требования к итоговому "
                "решению (скобка в пункте резолюции)",
        act="Регламент подачи обращений",
        point_body=r"Итоговое решение содержит установленные обстоятельства",
        chapter="III",
        render="пункт {point} главы {chapter} " + REG_GEN_SHORT,
        fallback="пункт 5 главы III " + REG_GEN_SHORT,
        carrier="final_decision",
        no_numbering=REG_NOM_SHORT),
    "court_transfer": LawRef(
        key="court_transfer",
        meaning="передача материалов обращения в суд (скобка в пункте "
                "резолюции): полномочия при направлении уголовных дел в суд",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Полномочия при направлении уголовных дел в суд",
        render="статья {num} " + ACT_GOV_LAW_GEN,
        fallback="статья 23 " + ACT_GOV_LAW_GEN),
    # ── заявки в чат (этап 2 внедрения): короткие реквизиты ───────────────
    #    Закон об ОГП, статья 8 — вся процедура обращения: форма (ч. 3–5),
    #    четыре решения (ч. 6), основания отказа (ч. 7–8), переадресация
    #    (ч. 9–12), прекращение (ч. 13–14), обжалование (ч. 15–16), меры по
    #    привлечению к ответственности (ч. 17).
    "gov_law_form": LawRef(
        key="gov_law_form",
        meaning="порядок и форма подачи обращения; право отклонить обращение "
                "при нарушении внутреннего регламента",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Обращение в Офис Генерального прокурора подается",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 3 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_required": LawRef(
        key="gov_law_required",
        meaning="обязательные сведения обращения: заявитель, предмет, "
                "обстоятельства, чьи действия обжалуются",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Обращение должно содержать сведения",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 4 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_form_details": LawRef(
        key="gov_law_form_details",
        meaning="требования к форме, содержанию и приложениям — внутренний "
                "регламент ОГП",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Конкретные требования к форме",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 5 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_decisions": LawRef(
        key="gov_law_decisions",
        meaning="четыре решения по результатам предварительного изучения: "
                "принятие, отказ, переадресация, прекращение",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*По результатам предварительного изучения обращения",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 6 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_refusal_only": LawRef(
        key="gov_law_refusal_only",
        meaning="отказ — только по основаниям Закона, ПК и внутреннего "
                "регламента ОГП",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*В рассмотрении обращения может быть отказано",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 7 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_refusal_no_other": LawRef(
        key="gov_law_refusal_no_other",
        meaning="иные основания отказа не допускаются",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Иные основания отказа не допускаются",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 8 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_redirect": LawRef(
        key="gov_law_redirect",
        meaning="переадресация по подведомственности",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Обращение подлежит переадресации по подведомственности",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 9 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_redirect_body": LawRef(
        key="gov_law_redirect_body",
        meaning="обращение против сотрудника госоргана направляется в "
                "следственное, подразделение внутренней безопасности или "
                "дисциплинарное подразделение",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Если обращение подано против сотрудника",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 10 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_redirect_limit": LawRef(
        key="gov_law_redirect_limit",
        meaning="переадресация не допускается лицу, чьи действия обжалуются",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Переадресация не допускается непосредственно лицу",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 11 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_redirect_appeal": LawRef(
        key="gov_law_redirect_appeal",
        meaning="переадресация не лишает заявителя права на обжалование",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Переадресация обращения не лишает заявителя",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 12 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_stop": LawRef(
        key="gov_law_stop",
        meaning="прекращение производства по обращению: переадресация, отзыв, "
                "утрата предмета",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Производство по обращению в Офисе Генерального прокурора прекращается",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 13 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_stop_reconsider": LawRef(
        key="gov_law_stop_reconsider",
        meaning="прекращение не препятствует пересмотру при новых "
                "обстоятельствах",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Прекращение производства по обращению[^\n]{0,80}не препятствует",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 14 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_appeal_short": LawRef(
        key="gov_law_appeal_short",
        meaning="обжалование отказа, переадресации и прекращения (коротко, для "
                "заявки)",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Решения об отказе в рассмотрении обращения",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 15 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_appeal_rule_short": LawRef(
        key="gov_law_appeal_rule_short",
        meaning="сроки и порядок обжалования — по процессуальному кодексу "
                "(коротко, для заявки)",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Сроки и порядок такого обжалования",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 16 ст. 8 " + GOV_LAW_ABBR),
    "gov_law_measures": LawRef(
        key="gov_law_measures",
        meaning="прокурор принимает меры по привлечению к ответственности",
        act="О деятельности офиса Генерального прокурора",
        article_num="8",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Прокурор в установленном законом порядке принимает меры",
        render="ч. {part} ст. {num} " + GOV_LAW_ABBR,
        fallback="ч. 17 ст. 8 " + GOV_LAW_ABBR),
    # ── заявки в чат: шаги этапа 2 (полномочия прокурора, Закон об ОГП) ────
    "gov_law_reactions": LawRef(
        key="gov_law_reactions",
        meaning="меры прокурорского реагирования: предостережение, протест, "
                "представление (статьи 9.1–9.3)",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Меры прокурорского реагирования",
        body=r"Меры прокурорского реагирования",
        sub_articles=("9.1", "9.2", "9.3"),
        render="ст. {num} " + GOV_LAW_ABBR + "{subs_note}",
        fallback="ст. 9 " + GOV_LAW_ABBR + " (9.1–9.3)"),
    "gov_law_demand": LawRef(
        key="gov_law_demand",
        meaning="истребование документов, сведений, привлечение специалистов",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Истребование документов",
        render="ст. {num} " + GOV_LAW_ABBR,
        fallback="ст. 20 " + GOV_LAW_ABBR),
    "gov_law_summon": LawRef(
        key="gov_law_summon",
        meaning="вызов должностных лиц и граждан (допрос)",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Вызов должностных лиц и граждан",
        render="ст. {num} " + GOV_LAW_ABBR,
        fallback="ст. 21 " + GOV_LAW_ABBR),
    "gov_law_court_case": LawRef(
        key="gov_law_court_case",
        meaning="полномочия при направлении уголовных дел в суд",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Полномочия при направлении уголовных дел в суд",
        render="ст. {num} " + GOV_LAW_ABBR,
        fallback="ст. 23 " + GOV_LAW_ABBR),
    "gov_law_video": LawRef(
        key="gov_law_video",
        meaning="фото-, видео- и аудиофиксация",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Фото, видео и аудиофиксация",
        render="ст. {num} " + GOV_LAW_ABBR,
        fallback="ст. 29 " + GOV_LAW_ABBR),
    "gov_law_notice": LawRef(
        key="gov_law_notice",
        meaning="уведомления и запрос информации по обращениям",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Уведомления и запрос информации по обращениям",
        render="ст. {num} " + GOV_LAW_ABBR,
        fallback="ст. 32 " + GOV_LAW_ABBR),
    "gov_law_case": LawRef(
        key="gov_law_case",
        meaning="возбуждение производств и привлечение к ответственности",
        act="О деятельности офиса Генерального прокурора",
        article_title=r"Возбуждение производств и привлечение к ответственности",
        render="ст. {num} " + GOV_LAW_ABBR,
        fallback="ст. 33 " + GOV_LAW_ABBR),
    "ethics_penalty": LawRef(
        key="ethics_penalty",
        meaning="штраф за нарушение Этического кодекса — от 10 000 до "
                "50 000 $ в казну правительства",
        act="Этический кодекс",
        article_title=r"Ответственность за нарушение",
        body=r"штрафа в казну правительства",
        render="ст. {num} " + ETHICS_ABBR,
        fallback="ст. 28 " + ETHICS_ABBR),
    # ── короткие формы Устава ОГП, ПК и Регламента (для заявок) ───────────
    "charter_deadline_primary_short": LawRef(
        key="charter_deadline_primary_short",
        meaning="срок первичного рассмотрения (коротко, для заявки)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=(r"(?P<point>\d+)\.\s*Срок первичного рассмотрения[^0-9]{0,220}?"
              r"не более\s*(?P<hours>\d+)\s*час"),
        render="п. {point} ст. {num} " + CHARTER_ABBR,
        fallback="п. 1 ст. 10.2 " + CHARTER_ABBR),
    "charter_deadline_full_short": LawRef(
        key="charter_deadline_full_short",
        meaning="срок рассмотрения по существу (коротко, для заявки)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Сроки рассмотрения обращений",
        body=(r"(?P<point>\d+)\.\s*Срок полного рассмотрения[^0-9]{0,220}?"
              r"не более\s*(?P<hours>\d+)\s*час"),
        render="п. {point} ст. {num} " + CHARTER_ABBR,
        fallback="п. 2 ст. 10.2 " + CHARTER_ABBR),
    "charter_appeals_short": LawRef(
        key="charter_appeals_short",
        meaning="приём, регистрация и предварительное изучение обращения "
                "(коротко, для заявки)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Работа с обращениями",
        body=r"(?P<point>\d+)\.\s*Сотрудники обязаны принимать",
        render="ст. {num} " + CHARTER_ABBR,
        fallback="ст. 10.6 " + CHARTER_ABBR),
    "charter_refusal_short": LawRef(
        key="charter_refusal_short",
        meaning="содержание отказа: обстоятельства, основание, мотивировка, "
                "порядок обжалования (коротко, для заявки)",
        act="Устав Офиса Генерального Прокурора",
        article_title=r"Требования к официальным документам и решениям",
        body=r"(?P<point>\d+)\.\s*Решение об отказе в рассмотрении обращения",
        render="п. {point} ст. {num} " + CHARTER_ABBR,
        fallback="п. 2 ст. 10.4 " + CHARTER_ABBR),
    "procedure_appeal_short": LawRef(
        key="procedure_appeal_short",
        meaning="право на обжалование процессуальных действий и решений "
                "(коротко, для заявки)",
        act="Процессуальный кодекс",
        article_title=r"Право на обжалование процессуальных действий",
        body=r"ч\.\s*(?P<part>\d+)\.?\s*Действия \(бездействие\) и решения суда",
        render="ст. {num} " + PROCEDURE_ABBR,
        fallback="ст. 9 " + PROCEDURE_ABBR),
    "reglament_refusal_short": LawRef(
        key="reglament_refusal_short",
        meaning="основания отказа (коротко, для заявки)",
        act="Регламент подачи обращений",
        point_body=r"отказ допускается, когда",
        chapter="III",
        render="п. {point} гл. {chapter} " + REG_ABBR,
        fallback="п. 1 гл. III " + REG_ABBR,
        no_numbering=REG_ABBR),
    "reglament_appeal_short": LawRef(
        key="reglament_appeal_short",
        meaning="обжалование решений, действий и бездействия ОГП (коротко, "
                "для заявки)",
        act="Регламент подачи обращений",
        point_body=r"можно обжаловать уполномоченному прокурору или в суд",
        chapter="III",
        render="п. {point} гл. {chapter} " + REG_ABBR,
        fallback="п. 6 гл. III " + REG_ABBR,
        no_numbering=REG_ABBR),
    "reglament_final_short": LawRef(
        key="reglament_final_short",
        meaning="содержание итогового решения (коротко, для заявки)",
        act="Регламент подачи обращений",
        point_body=r"Итоговое решение содержит установленные обстоятельства",
        chapter="III",
        render="п. {point} гл. {chapter} " + REG_ABBR,
        fallback="п. 5 гл. III " + REG_ABBR,
        no_numbering=REG_ABBR),
    "reglament_form_short": LawRef(
        key="reglament_form_short",
        meaning="что указывается в обращении (коротко, для заявки)",
        act="Регламент подачи обращений",
        point_body=r"В обращении указываются",
        chapter="II",
        render="п. {point} гл. {chapter} " + REG_ABBR,
        fallback="п. 2 гл. II " + REG_ABBR,
        no_numbering=REG_ABBR),
    "reglament_stop_short": LawRef(
        key="reglament_stop_short",
        meaning="прекращение рассмотрения (коротко, для заявки)",
        act="Регламент подачи обращений",
        point_body=r"Рассмотрение прекращается при отзыве обращения",
        chapter="III",
        render="п. {point} гл. {chapter} " + REG_ABBR,
        fallback="п. 4 гл. III " + REG_ABBR,
        no_numbering=REG_ABBR),
    "reglament_deadline_short": LawRef(
        key="reglament_deadline_short",
        meaning="сроки устанавливает законодательство, а при отсутствии "
                "специального порядка — Устав ОГП (коротко, для заявки)",
        act="Регламент подачи обращений",
        point_body=r"Сроки рассмотрения устанавливаются законодательством",
        chapter="I",
        render="п. {point} гл. {chapter} " + REG_ABBR,
        fallback="п. 4 гл. I " + REG_ABBR,
        no_numbering=REG_ABBR),
}


# --------------------------------------------------------------------------- #
#  Разрешение ссылки
# --------------------------------------------------------------------------- #

def explain(key: str, base: LawBase | None = None) -> dict:
    """Как ссылка разрешилась: {'ok', 'value', 'reason', 'act', 'groups'}.

    Причины (`reason`):
    * `resolved` — норма найдена в базе, реквизит взят из неё;
    * `resolved_points` — найдена восстановленная нумерация пунктов;
    * `act_without_articles` — в акте нет ни статей, ни пунктов: сработала
      запасная политика;
    * `no_base`, `act_not_found`, `article_not_found`, `body_not_found`,
      `point_not_found`, `parts_not_found`, `render_failed` — реквизит не
      подтвердился, напечатана запасная строка.
    """
    ref = LAW_REFS.get(key)
    if ref is None:
        return {"ok": False, "value": "", "reason": "unknown_key", "key": key}
    base = base if base is not None else load_base()
    info = {"key": key, "meaning": ref.meaning, "ok": False, "value": "",
            "_base": base,
            "reason": "", "act": "", "parsed_at": "", "groups": {},
            "policy": NO_NUMBERING_POLICY}
    if not base:
        info["reason"] = "no_base"
        info["value"] = _render_fallback(ref, base)
        return info
    act = base.find(ref.act)
    if act is None:
        info["reason"] = "act_not_found"
        info["value"] = _render_fallback(ref, base)
        return info
    info["act"] = act.title
    info["parsed_at"] = act.parsed_at

    # 1. Акт со статьями: ищем статью, затем часть/пункт/срок в её теле.
    if act.has_articles and (ref.article_num or ref.article_title):
        article = act.article(num=ref.article_num, title=ref.article_title)
        if article is None:
            info["reason"] = "article_not_found"
            info["value"] = _render_fallback(ref, base)
            return info
        groups = {"num": article.num}
        if ref.body:
            match = re.search(ref.body, article.body, re.I | re.S)
            if match is None:
                info["reason"] = "body_not_found"
                info["value"] = _render_fallback(ref, base)
                return info
            groups.update({name: value
                           for name, value in match.groupdict().items()
                           if value is not None})
        if ref.sub_articles:
            present = [sub for sub in ref.sub_articles
                       if act.article(num=sub) is not None]
            groups["subs_note"] = (f" ({present[0]}–{present[-1]})"
                                   if len(present) == len(ref.sub_articles)
                                   else "")
        if ref.parts:
            present = [part for part in ref.parts if article.has_part(part)]
            if not present:
                info["reason"] = "parts_not_found"
                info["value"] = _render_fallback(ref, base)
                return info
            groups["list"] = _russian_list(tuple(present))
            groups["missing"] = ",".join(part for part in ref.parts
                                         if part not in present)
        return _finish(ref, info, groups, "resolved")

    # 2. Акт без нумерованных статей: восстановленная нумерация пунктов.
    if ref.point_body:
        point = act.find_point(ref.point_body, ref.chapter)
        if point is not None:
            groups = {"point": point.ordinal, "chapter": point.chapter,
                      "chapter_title": point.chapter_title,
                      "expected_chapter": ref.chapter,
                      "num": ""}
            value = _render(ref, groups, info)
            if value:
                info["value"] = _apply_carrier(ref, value, base)
                info["reason"] = ("resolved_points"
                                  if _norm(point.chapter) == _norm(ref.chapter)
                                  or not ref.chapter else "resolved_points")
                info["ok"] = True
                return info
        info["reason"] = "point_not_found"
        info["value"] = _no_numbering_value(ref, base, act, "")
        info["ok"] = bool(info["value"])
        return info

    # 3. Ни статей, ни признака пункта: запасная политика.
    marker = ""
    if ref.body:
        found = re.search(ref.body, act.text, re.I | re.S)
        marker = found.group(0)[:80] if found else ""
    info["reason"] = "act_without_articles"
    info["value"] = _no_numbering_value(ref, base, act, marker)
    info["ok"] = bool(info["value"])
    return info


class _Groups(dict):
    """Группы подстановки, которые не теряют неизвестные плейсхолдеры.

    В шаблонах встречается `{carrier}` — его подставляет `_apply_carrier` уже
    после подстановки номеров, поэтому `format_map` обязан оставить его как
    есть, а не упасть с KeyError (так в первой попытке потерялась ссылка
    `refusal_grounds`).
    """

    def __missing__(self, key):
        return "{" + key + "}"


def _render(ref: LawRef, groups: dict, info: dict) -> str:
    """Подставить группы в шаблон `render` (пусто — если не хватило данных)."""
    try:
        return ref.render.format_map(_Groups(groups))
    except (KeyError, IndexError, ValueError) as error:
        info["reason"] = f"render_failed:{error}"
        return ""


def _finish(ref: LawRef, info: dict, groups: dict, reason: str) -> dict:
    value = _render(ref, groups, info)
    if not value:
        info["value"] = _render_fallback(ref, info.get("_base"))
        return info
    info["groups"] = groups
    info["value"] = _apply_carrier(ref, value, info.get("_base"))
    info["ok"] = True
    info["reason"] = reason
    return info


def _apply_carrier(ref: LawRef, value: str, base) -> str:
    """Подставить ссылку-носитель, если шаблон её запрашивает.

    `{carrier}` — полный реквизит носителя («пунктом 2 статьи 10.4 Устава …»),
    `{value}` в шаблоне — уже собранный текст этой ссылки. Так ссылка на акт
    без номеров получает проверяемый реквизит из акта, где номера есть.
    """
    if "{carrier}" not in value and "{value}" not in ref.render:
        return value
    carrier_text = law_ref(ref.carrier, base) if ref.carrier else ""
    if "{carrier}" in value:
        value = value.replace("{carrier}", carrier_text)
    return value


def _render_fallback(ref: LawRef, base: LawBase | None = None) -> str:
    """Запасная строка: носитель нормы подставляется и в неё."""
    text = ref.fallback
    if "{carrier_num}" in text and ref.carrier:
        carrier = explain(ref.carrier, base)
        number = str((carrier.get("groups") or {}).get("num") or "")
        text = text.replace("{carrier_num}", number or _fallback_num(ref.carrier))
    if "{carrier}" in text and ref.carrier:
        text = text.replace("{carrier}", law_ref(ref.carrier, base))
    return text


def _fallback_num(key: str) -> str:
    """Номер статьи из fallback-строки ссылки-носителя (если базы нет)."""
    ref = LAW_REFS.get(key)
    if ref is None:
        return ""
    match = re.search(r"стать[ия][^\d]{0,12}(\d+(?:\.\d+)?)", ref.fallback, re.I)
    return match.group(1) if match else ""


def _no_numbering_value(ref: LawRef, base: LawBase, act: Act,
                        marker: str) -> str:
    """Акт без статей и пунктов: запасные политики `NO_NUMBERING_POLICY`."""
    policy = NO_NUMBERING_POLICY
    if policy in (NO_NUMBERING_POINTS, NO_NUMBERING_CHAPTER) and marker:
        chapter = act.chapter_of(marker)
        if chapter is not None:
            return f"глава {chapter.roman} {_act_short(act)}"
    if policy == NO_NUMBERING_CARRIER and ref.carrier:
        carrier = explain(ref.carrier, base)
        carrier_text = str(carrier.get("value") or "")
        name = ref.no_numbering or REG_NOM_SHORT
        return f"{name} и {carrier_text}" if carrier_text else name
    if ref.carrier and "{carrier}" in ref.render:
        carrier_text = law_ref(ref.carrier, base)
        name = ref.no_numbering or REG_NOM_SHORT
        return f"{name} и {carrier_text}" if carrier_text else name
    return ref.no_numbering or REG_NOM_SHORT


def _act_short(act: Act) -> str:
    """Короткое название акта для запасных строк."""
    title = str(act.title or "")
    if "Регламент подачи обращений" in title:
        return REG_GEN_SHORT
    return title


def law_ref(key: str, base: LawBase | None = None) -> str:
    """Реквизит нормы из действующей базы (или запасная строка, если её нет)."""
    base = base if base is not None else load_base()
    info = explain(key, base)
    value = str(info.get("value") or "")
    if diag is not None:
        try:
            event = "law.ref.resolved" if info.get("ok") else "law.ref.fallback"
            diag.event(event, key=key, reason=str(info.get("reason") or ""),
                       act=str(info.get("act") or "")[:80], chars=len(value))
        except Exception:
            pass
    return value


def law_fact(key: str, group: str, default: str = "",
             base: LawBase | None = None) -> str:
    """Число из нормы: срок в часах, номер пункта — что добыл `body`-regex."""
    info = explain(key, base)
    value = str((info.get("groups") or {}).get(group) or "")
    if value:
        return value
    match = re.search(rf"{re.escape(str(group))}\D{{0,12}}(\d+)",
                      str(info.get("value") or ""))
    if match:
        return match.group(1)
    return str(default or "")


def preamble_basis(base: LawBase | None = None) -> tuple:
    """Три строки вводной: Конституция, Закон об ОГП, порядок обращений.

    Третья строка — составная: глава II Регламента подачи обращений (порядок
    подачи и рассмотрения) и статья 10.6 Устава ОГП (приём, регистрация,
    предварительное изучение).
    """
    base = base if base is not None else load_base()
    return (law_ref("preamble_constitution", base),
            law_ref("preamble_gov_law", base),
            law_ref("preamble_reglament", base) + " и "
            + law_ref("preamble_charter", base))


# --------------------------------------------------------------------------- #
#  Заявки в чат: реквизиты норм для запроса к ИИ
# --------------------------------------------------------------------------- #

def _part_of(key: str, base: LawBase | None = None) -> tuple:
    """(номер части, номер статьи) из базы; ('', '') — если не разрешилось."""
    groups = explain(key, base).get("groups") or {}
    return str(groups.get("part") or ""), str(groups.get("num") or "")


def _law_parts(keys: tuple, base: LawBase | None = None) -> str:
    """Диапазон частей одной статьи: «ч. 3–5 ст. 8 Закона об ОГП»."""
    parts, number = [], ""
    for key in keys:
        part, article = _part_of(key, base)
        if not part or not article:
            return ""
        parts.append(part)
        number = article
    span = parts[0] if len(parts) == 1 else f"{parts[0]}–{parts[-1]}"
    return f"ч. {span} ст. {number} " + GOV_LAW_ABBR


def _law_point(key: str, point: str, base: LawBase | None = None) -> str:
    """Часть статьи с пунктом: «ч. 6 п. «а» ст. 8 Закона об ОГП»."""
    part, number = _part_of(key, base)
    if not part or not number:
        return ""
    return f"ч. {part} п. «{point}» ст. {number} " + GOV_LAW_ABBR


def _compose_intake(base) -> str:
    form = _law_parts(("gov_law_form", "gov_law_required",
                       "gov_law_form_details"), base)
    primary = law_ref("charter_deadline_primary_short", base)
    hours = law_fact("deadline_primary", "hours", "", base)
    if not form or not primary or not hours:
        return ""
    return (f"{form} — форма обращения и обязательные сведения; "
            f"{law_ref('reglament_form_short', base)} — что указывается в "
            f"обращении; {law_ref('charter_appeals_short', base)}"
            f" — приём, регистрация и предварительное изучение; {primary} — не "
            f"более {hours} часов")


def _compose_intake_short(base) -> str:
    """Все реквизиты этапа 1 — одной короткой строкой (для заявки в чат).

    Заявка этапа 1 и без того длинная, а `is_own_request` отличает её от ответа
    ИИ в том числе по длине, поэтому подробные составы (`intake`, `refuse`,
    `redirect`, `stop`, `appeal`) здесь сжаты до перечня реквизитов: форма и
    сроки, четыре решения, основания отказа, переадресация, прекращение,
    обжалование. Смысл тот же, знаков втрое меньше.
    """
    form = _law_parts(("gov_law_form", "gov_law_required",
                       "gov_law_form_details"), base)
    part, number = _part_of("gov_law_decisions", base)
    refusal = _law_parts(("gov_law_refusal_only", "gov_law_refusal_no_other"),
                         base)
    redirect = _law_parts(("gov_law_redirect", "gov_law_redirect_body",
                           "gov_law_redirect_limit", "gov_law_redirect_appeal"),
                          base)
    stop = _law_parts(("gov_law_stop", "gov_law_stop_reconsider"), base)
    appeal = _law_parts(("gov_law_appeal_short", "gov_law_appeal_rule_short"),
                        base)
    primary = law_ref("charter_deadline_primary_short", base)
    full = law_ref("charter_deadline_full_short", base)
    hours_primary = law_fact("deadline_primary", "hours", "", base)
    hours_full = law_fact("deadline_full", "hours", "", base)
    code = law_ref("procedure_appeal_short", base)
    reg_refusal = law_ref("reglament_refusal_short", base)
    reg_appeal = law_ref("reglament_appeal_short", base)
    reg_stop = law_ref("reglament_stop_short", base)
    reg_form = law_ref("reglament_form_short", base)
    reg_deadline = law_ref("reglament_deadline_short", base)
    if not all((form, part, number, refusal, redirect, stop, appeal, primary,
                full, hours_primary, hours_full, code, reg_refusal, reg_appeal,
                reg_stop, reg_form, reg_deadline)):
        return ""
    return (f"форма обращения — {form} и {reg_form}; "
            f"сроки — {primary} (не более {hours_primary} часов), {full} "
            f"(не более {hours_full} часов) и {reg_deadline}; "
            f"четыре решения (этап 1) — "
            f"ч. {part} ст. {number} {GOV_LAW_ABBR}; основания отказа — "
            f"{refusal} и {reg_refusal}; переадресация — {redirect}; "
            f"прекращение — {stop} и {reg_stop}; обжалование — {appeal}, "
            f"{code} и {reg_appeal}")


def _compose_decisions(base) -> str:
    part, number = _part_of("gov_law_decisions", base)
    if not part:
        return ""
    return (f"ч. {part} ст. {number} " + GOV_LAW_ABBR + ": а) принятие "
            "обращения к рассмотрению; б) отказ в рассмотрении; в) "
            "переадресация по подведомственности; г) прекращение производства")


def _compose_accept(base) -> str:
    point = _law_point("gov_law_decisions", "а", base)
    primary = law_ref("charter_deadline_primary_short", base)
    hours = law_fact("deadline_primary", "hours", "", base)
    if not point or not primary or not hours:
        return ""
    return (f"{point} — принятие обращения к рассмотрению; "
            f"{law_ref('reglament_accept', base)} — после предварительного "
            f"изучения обращение принимается либо мотивированно отклоняется; "
            f"{law_ref('charter_appeals_short', base)} — приём и "
            f"предварительное изучение; {primary} — не более {hours} часов")


def _compose_refuse(base) -> str:
    point = _law_point("gov_law_decisions", "б", base)
    grounds = _law_parts(("gov_law_refusal_only", "gov_law_refusal_no_other"),
                         base)
    if not point or not grounds:
        return ""
    return (f"{point} — отказ в рассмотрении; {grounds} — основания отказа "
            f"только по Закону, Процессуальному кодексу и внутреннему "
            f"регламенту, иные не допускаются; "
            f"{law_ref('reglament_refusal_short', base)} — когда отказ "
            f"допускается; {law_ref('charter_refusal_short', base)} — в отказе "
            "обязательны обстоятельства, основание, мотивировка и порядок "
            "обжалования")


def _compose_defects(base) -> str:
    point = _law_point("gov_law_decisions", "б", base)
    primary = law_ref("charter_deadline_primary_short", base)
    hours = law_fact("deadline_primary", "hours", "", base)
    if not point or not primary or not hours:
        return ""
    return (f"{point} — отказ в рассмотрении; {REG_NOM_SHORT} — до принятия "
            f"обращение можно исправлять и дополнять "
            f"({law_ref('reglament_amend', base)}); {primary} — не более "
            f"{hours} часов")


def _compose_redirect(base) -> str:
    point = _law_point("gov_law_decisions", "в", base)
    rule = _law_parts(("gov_law_redirect", "gov_law_redirect_body",
                       "gov_law_redirect_limit", "gov_law_redirect_appeal"),
                      base)
    if not point or not rule:
        return ""
    return (f"{point} — переадресация по подведомственности; {rule} — когда "
            "переадресация обязательна, куда направляется обращение против "
            "сотрудника госоргана, что она не допускается лицу, чьи действия "
            "обжалуются, и что право на обжалование сохраняется")


def _compose_stop(base) -> str:
    point = _law_point("gov_law_decisions", "г", base)
    rule = _law_parts(("gov_law_stop", "gov_law_stop_reconsider"), base)
    if not point or not rule:
        return ""
    return (f"{point} — прекращение производства; {rule} — случаи прекращения "
            f"(переадресация, отзыв обращения, утрата предмета) и возможность "
            f"пересмотра при новых обстоятельствах; "
            f"{law_ref('reglament_stop_short', base)} — рассмотрение "
            "прекращается при отзыве обращения или утрате его предмета")


def _compose_appeal(base) -> str:
    rule = _law_parts(("gov_law_appeal_short", "gov_law_appeal_rule_short"),
                      base)
    if not rule:
        return ""
    return (f"{rule} — кому обжалуется решение (вышестоящему прокурору, "
            f"Генеральному прокурору, его заместителю либо в суд) и что сроки "
            f"и порядок определяет процессуальный кодекс; "
            f"{law_ref('procedure_appeal_short', base)} — право на обжалование "
            f"действий и решений; {law_ref('reglament_appeal_short', base)} — "
            "решения, действия и бездействие ОГП обжалуются уполномоченному "
            "прокурору или в суд")


def _compose_merits(base) -> str:
    full = law_ref("charter_deadline_full_short", base)
    hours = law_fact("deadline_full", "hours", "", base)
    measures = law_ref("gov_law_measures", base)
    if not full or not hours or not measures:
        return ""
    return (f"{full} — не более {hours} часов на рассмотрение по существу; "
            f"{measures} — прокурор принимает меры по привлечению к "
            f"ответственности; {law_ref('reglament_final_short', base)} — "
            "итоговое решение содержит обстоятельства, оценку доказательств, "
            "правовое обоснование, принятые меры и порядок обжалования")


def _compose_sanctions(base) -> str:
    reactions = law_ref("gov_law_reactions", base)
    case = law_ref("gov_law_case", base)
    penalty = law_ref("ethics_penalty", base)
    if not reactions or not case or not penalty:
        return ""
    return (f"{reactions} — предостережение, протест, представление; "
            f"{case} — возбуждение производств и привлечение к "
            f"ответственности; {penalty} — штраф от 10 000 до 50 000 $ в казну "
            "правительства")


def _compose_form(base) -> str:
    form = _law_parts(("gov_law_form", "gov_law_required",
                       "gov_law_form_details"), base)
    if not form:
        return ""
    return (f"{form} — порядок и форма подачи, обязательные сведения "
            "(заявитель, предмет обращения, обстоятельства, чьи действия "
            f"обжалуются); {law_ref('reglament_form_short', base)} — что "
            "указывается в обращении: имя и фамилия, номер ID-карты и копия "
            "документа, телефон и почта, обстоятельства и просьба, сведения о "
            "лице или органе, доказательства, данные представителя")


def _compose_video(base) -> str:
    value = law_ref("gov_law_video", base)
    return f"{value} — фото-, видео- и аудиофиксация" if value else ""


def _compose_demand(base) -> str:
    value = law_ref("gov_law_demand", base)
    return f"{value} — истребование документов и сведений" if value else ""


def _compose_summon(base) -> str:
    value = law_ref("gov_law_summon", base)
    return f"{value} — вызов должностных лиц и граждан" if value else ""


def _compose_court_case(base) -> str:
    value = law_ref("gov_law_court_case", base)
    return f"{value} — полномочия при направлении уголовных дел в суд" if value else ""


def _compose_notice(base) -> str:
    value = law_ref("gov_law_notice", base)
    return f"{value} — уведомления и запрос информации по обращениям" if value else ""


#: Вид заявки → как собрать её реквизиты из базы.
_REQUEST_COMPOSERS: dict = {
    "intake": _compose_intake,
    "intake_short": _compose_intake_short,
    "decisions": _compose_decisions,
    "accept": _compose_accept,
    "refuse": _compose_refuse,
    "defects": _compose_defects,
    "redirect": _compose_redirect,
    "stop": _compose_stop,
    "appeal": _compose_appeal,
    "merits": _compose_merits,
    "sanctions": _compose_sanctions,
    "form": _compose_form,
    "video": _compose_video,
    "demand": _compose_demand,
    "summon": _compose_summon,
    "court_case": _compose_court_case,
    "notice": _compose_notice,
}

#: Запасные строки заявок: печатаются, если базы рядом нет или норма в ней не
#: найдена. Реквизиты — те же, что подтверждены снимком от 30.11.2026, поэтому
#: заявка остаётся рабочей без папки `data/law_base/`.
REQUEST_FALLBACK: dict = {
    "intake": ("ч. 3–5 ст. 8 Закона об ОГП — форма обращения и обязательные "
               "сведения; п. 2 гл. II Регламента подачи обращений — что "
               "указывается в обращении; ст. 10.6 Устава ОГП — приём, "
               "регистрация и предварительное изучение; п. 1 ст. 10.2 Устава "
               "ОГП — не более 24 часов"),
    "intake_short": ("форма обращения — ч. 3–5 ст. 8 Закона об ОГП и п. 2 гл. II "
                     "Регламента подачи обращений; сроки — п. 1 ст. 10.2 "
                     "Устава ОГП (не более 24 часов), п. 2 ст. 10.2 Устава "
                     "ОГП (не более 72 часов) и п. 4 гл. I Регламента подачи "
                     "обращений; четыре решения (этап 1) — ч. 6 "
                     "ст. 8 Закона об ОГП; основания отказа — ч. 7–8 ст. 8 "
                     "Закона об ОГП и п. 1 гл. III Регламента подачи обращений; "
                     "переадресация — ч. 9–12 ст. 8 Закона об ОГП; прекращение "
                     "— ч. 13–14 ст. 8 Закона об ОГП и п. 4 гл. III Регламента подачи "
                     "обращений; обжалование — ч. 15–16 ст. 8 Закона об ОГП, "
                     "ст. 9 Процессуального кодекса и п. 6 гл. III Регламента "
                     "подачи обращений"),
    "decisions": ("ч. 6 ст. 8 Закона об ОГП: а) принятие обращения к "
                  "рассмотрению; б) отказ в рассмотрении; в) переадресация по "
                  "подведомственности; г) прекращение производства"),
    "accept": ("ч. 6 п. «а» ст. 8 Закона об ОГП — принятие обращения к "
               "рассмотрению; п. 4 гл. II Регламента подачи обращений — после "
               "предварительного изучения обращение принимается либо "
               "мотивированно отклоняется; ст. 10.6 Устава ОГП — приём и "
               "предварительное изучение; п. 1 ст. 10.2 Устава ОГП — не более "
               "24 часов"),
    "refuse": ("ч. 6 п. «б» ст. 8 Закона об ОГП — отказ в рассмотрении; "
               "ч. 7–8 ст. 8 Закона об ОГП — основания отказа только по "
               "Закону, Процессуальному кодексу и внутреннему регламенту, "
               "иные не допускаются; п. 1 гл. III Регламента подачи обращений "
               "— когда отказ допускается; п. 2 ст. 10.4 Устава ОГП — в отказе "
               "обязательны обстоятельства, основание, мотивировка и порядок "
               "обжалования"),
    "defects": ("ч. 6 п. «б» ст. 8 Закона об ОГП — отказ в рассмотрении; "
                "Регламент подачи обращений — до принятия обращение можно "
                "исправлять и дополнять (п. 5 гл. II); п. 1 ст. 10.2 Устава "
                "ОГП — не более 24 часов"),
    "redirect": ("ч. 6 п. «в» ст. 8 Закона об ОГП — переадресация по "
                 "подведомственности; ч. 9–12 ст. 8 Закона об ОГП — когда "
                 "переадресация обязательна, куда направляется обращение "
                 "против сотрудника госоргана, что она не допускается лицу, "
                 "чьи действия обжалуются, и что право на обжалование "
                 "сохраняется"),
    "stop": ("ч. 6 п. «г» ст. 8 Закона об ОГП — прекращение производства; "
             "ч. 13–14 ст. 8 Закона об ОГП — случаи прекращения "
             "(переадресация, отзыв обращения, утрата предмета) и возможность "
             "пересмотра при новых обстоятельствах; п. 4 гл. III Регламента "
             "подачи обращений — рассмотрение прекращается при отзыве "
             "обращения или утрате его предмета"),
    "appeal": ("ч. 15–16 ст. 8 Закона об ОГП — кому обжалуется решение "
               "(вышестоящему прокурору, Генеральному прокурору, его "
               "заместителю либо в суд) и что сроки и порядок определяет "
               "процессуальный кодекс; ст. 9 Процессуального кодекса — право "
               "на обжалование действий и решений; п. 6 гл. III Регламента "
               "подачи обращений — решения, действия и бездействие ОГП "
               "обжалуются уполномоченному прокурору или в суд"),
    "merits": ("п. 2 ст. 10.2 Устава ОГП — не более 72 часов на рассмотрение "
               "по существу; ч. 17 ст. 8 Закона об ОГП — прокурор принимает "
               "меры по привлечению к ответственности; п. 5 гл. III Регламента "
               "подачи обращений — итоговое решение содержит обстоятельства, "
               "оценку доказательств, правовое обоснование, принятые меры и "
               "порядок обжалования"),
    "sanctions": ("ст. 9 Закона об ОГП (9.1–9.3) — предостережение, протест, "
                  "представление; ст. 33 Закона об ОГП — возбуждение "
                  "производств и привлечение к ответственности; ст. 28 "
                  "Этического кодекса — штраф от 10 000 до 50 000 $ в казну "
                  "правительства"),
    "form": ("ч. 3–5 ст. 8 Закона об ОГП — порядок и форма подачи, "
             "обязательные сведения (заявитель, предмет обращения, "
             "обстоятельства, чьи действия обжалуются); п. 2 гл. II Регламента "
             "подачи обращений — что указывается в обращении: имя и фамилия, "
             "номер ID-карты и копия документа, телефон и почта, "
             "обстоятельства и просьба, сведения о лице или органе, "
             "доказательства, данные представителя"),
    "video": "ст. 29 Закона об ОГП — фото-, видео- и аудиофиксация",
    "demand": "ст. 20 Закона об ОГП — истребование документов и сведений",
    "summon": "ст. 21 Закона об ОГП — вызов должностных лиц и граждан",
    "court_case": ("ст. 23 Закона об ОГП — полномочия при направлении "
                   "уголовных дел в суд"),
    "notice": ("ст. 32 Закона об ОГП — уведомления и запрос информации по "
               "обращениям"),
}


def request_basis(kind: str, base: LawBase | None = None) -> str:
    """Реквизиты норм для заявки в чат: «ч. 6 п. «а» ст. 8 Закона об ОГП; …».

    Заявка уходит ИИ, поэтому реквизиты пишутся коротко и служебно — так же,
    как их печатает прокурор в плане. Если базы рядом нет, возвращается
    запасная строка (`REQUEST_FALLBACK`): заявка остаётся рабочей, а клиент
    пишет в диагностику `law.request.basis reason=fallback`.
    """
    base = base if base is not None else load_base()
    composer = _REQUEST_COMPOSERS.get(kind)
    value = ""
    if composer is not None:
        try:
            value = composer(base)
        except Exception:
            value = ""
    if not value:
        value = REQUEST_FALLBACK.get(kind, "")
        reason = "fallback"
    else:
        reason = "resolved"
    if diag is not None and value:
        try:
            diag.event("law.request.basis", kind=kind, reason=reason,
                       chars=len(value))
        except Exception:
            pass
    return value


#: Слова, по которым `check_gov_document` узнаёт, что порядок обжалования
#: подкреплён нормой. v74: реквизиты берутся из базы, поэтому список шире
#: прежнего «регламент/статьи 27» — годятся Закон об ОГП, Устав ОГП,
#: Процессуальный кодекс, Регламент с восстановленной нумерацией пунктов глав.
APPEAL_NORM_MARKS = ("регламент", "процессуальн", "кодекс", "устав",
                     "закон «о деятельности офиса", "закон о деятельности офиса",
                     "конституц", "стать", "часть", "пункт", "глав", "ст. ",
                     "ч. ", "п. ", "гл. ")


# --------------------------------------------------------------------------- #
#  Самопроверка
# --------------------------------------------------------------------------- #

def base_status(base: LawBase | None = None) -> dict:
    """Что за снимок прочитан: сколько актов, какой даты, какая политика."""
    base = base if base is not None else load_base()
    return {"acts": base.count, "parsed_at": base.parsed_at,
            "folder": str(base.folder or ""), "policy": NO_NUMBERING_POLICY,
            "refs": len(LAW_REFS), "found": bool(base),
            "searched": list(base.searched)}


def missing_refs(base: LawBase | None = None) -> list:
    """Ссылки, которые НЕ подтвердились базой (печатают запасную строку)."""
    base = base if base is not None else load_base()
    return [key for key in LAW_REFS if not explain(key, base).get("ok")]


def points_map(base: LawBase | None = None) -> dict:
    """Восстановленная нумерация Регламента: «III» → [(1, текст…), …].

    Нужна, чтобы пользователь мог глазами сверить, правильно ли клиент
    посчитал пункты: номер в ссылке обязан совпасть с номером здесь.
    """
    base = base if base is not None else load_base()
    act = base.find("Регламент подачи обращений")
    if act is None:
        return {}
    return {chapter.roman: [(point.ordinal, point.text)
                            for point in chapter.points]
            for chapter in act.chapters}
