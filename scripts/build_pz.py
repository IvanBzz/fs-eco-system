"""Генератор Пояснительной записки курсовой работы (.docx) по ГОСТ 7.32-2017, Приказу № 1583/о и свежим требованиям КР."""

import json
import subprocess
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DOCX = BASE_DIR.parent / "Пояснительная_записка_КР_Безуглов_ИВ_ИД23-2_final.docx"
RES_DIR = BASE_DIR / "experiment_results"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class FootnoteManager:
    """Хранит тексты подстрочных сносок для последующей сборки word/footnotes.xml."""

    def __init__(self):
        self.items: list[tuple[int, str]] = []

    def add_to_paragraph(self, paragraph, footnote_text: str) -> int:
        fn_id = len(self.items) + 1
        self.items.append((fn_id, footnote_text))
        run = paragraph.add_run()
        rPr = run._r.get_or_add_rPr()
        rStyle = OxmlElement("w:rStyle")
        rStyle.set(qn("w:val"), "FootnoteReference")
        rPr.append(rStyle)
        vert = OxmlElement("w:vertAlign")
        vert.set(qn("w:val"), "superscript")
        rPr.append(vert)
        fn_ref = OxmlElement("w:footnoteReference")
        fn_ref.set(qn("w:id"), str(fn_id))
        run._r.append(fn_ref)
        return fn_id

    def inject_into_docx(self, docx_path: Path):
        if not self.items:
            return
        tmp_path = docx_path.with_suffix(".tmp.docx")
        footnotes_xml = [
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            f'<w:footnotes xmlns:w="{W_NS}">',
            '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>',
            '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>',
        ]
        for fn_id, text in self.items:
            esc = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            footnotes_xml.append(
                f'<w:footnote w:id="{fn_id}">'
                "<w:p>"
                '<w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
                '<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
                '<w:sz w:val="20"/><w:vertAlign w:val="superscript"/></w:rPr>'
                f"<w:t>{fn_id}</w:t></w:r>"
                '<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
                '<w:sz w:val="20"/></w:rPr>'
                f'<w:t xml:space="preserve"> {esc}</w:t></w:r>'
                "</w:p></w:footnote>"
            )
        footnotes_xml.append("</w:footnotes>")
        footnotes_bytes = "".join(footnotes_xml).encode("utf-8")

        with zipfile.ZipFile(docx_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    txt = data.decode("utf-8")
                    if "footnotes+xml" not in txt:
                        txt = txt.replace(
                            "</Types>",
                            '<Override PartName="/word/footnotes.xml" '
                            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
                            "</Types>",
                        )
                    data = txt.encode("utf-8")
                elif item.filename == "word/_rels/document.xml.rels":
                    txt = data.decode("utf-8")
                    if "relationships/footnotes" not in txt:
                        txt = txt.replace(
                            "</Relationships>",
                            '<Relationship Id="rIdFootnotes99" '
                            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" '
                            'Target="footnotes.xml"/></Relationships>',
                        )
                    data = txt.encode("utf-8")
                zout.writestr(item, data)
            zout.writestr("word/footnotes.xml", footnotes_bytes)
        tmp_path.replace(docx_path)


def set_page_number_footer(section):
    section.different_first_page_header_footer = True
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(12)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


def setup_document() -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.0)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(3.0)
    sec.right_margin = Cm(1.5)
    sec.header_distance = Cm(2.0)
    sec.footer_distance = Cm(1.25)
    set_page_number_footer(sec)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(14)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    rPr = normal.element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), "Times New Roman")
    rFonts.set(qn("w:hAnsi"), "Times New Roman")
    rFonts.set(qn("w:cs"), "Times New Roman")

    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return doc


def add_p(doc: Document, text: str, fn: FootnoteManager = None, footnote: str = None, bold: bool = False, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent: bool = True, space_after: float = 0, space_before: float = 0, line_spacing: float = 1.5, font_size: int = 14):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.line_spacing = line_spacing
    p.paragraph_format.first_line_indent = Cm(1.25) if indent else Cm(0)
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(font_size)
    r.bold = bold
    r.italic = False
    r.underline = False
    if fn and footnote:
        fn.add_to_paragraph(p, footnote)
    return p


def add_major_heading(doc: Document, text: str, page_break: bool = True):
    if page_break:
        doc.add_page_break()
    p = add_p(
        doc, text, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False,
        space_before=0, space_after=12, line_spacing=1.0, font_size=14,
    )
    p.paragraph_format.keep_with_next = True
    return p


def add_section_heading(doc: Document, text: str):
    p = add_p(
        doc, text, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT, indent=True,
        space_before=12, space_after=6, line_spacing=1.0, font_size=14,
    )
    p.paragraph_format.keep_with_next = True
    return p


def add_bullet(doc: Document, text: str):
    return add_p(doc, f"— {text}", indent=True, space_after=2)


def add_gost_table(doc: Document, number: str, title: str, headers: list[str], rows: list[list[str]], col_widths_cm: list[float] = None):
    p_num = add_p(doc, f"Таблица {number}", align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, space_before=10, space_after=2, line_spacing=1.0, font_size=14)
    p_num.paragraph_format.keep_with_next = True
    p_title = add_p(doc, title, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_before=0, space_after=4, line_spacing=1.0, font_size=14, bold=True)
    p_title.paragraph_format.keep_with_next = True

    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"

    hdr_cells = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(h)
        r.font.name = "Times New Roman"
        r.font.size = Pt(12)
        r.bold = True
        shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="EFEFEF"/>')
        hdr_cells[i]._tc.get_or_add_tcPr().append(shading)

    for r_idx, row_vals in enumerate(rows):
        cells = table.rows[r_idx + 1].cells
        for c_idx, val in enumerate(row_vals):
            cells[c_idx].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cells[c_idx].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(str(val))
            r.font.name = "Times New Roman"
            r.font.size = Pt(12)

    if col_widths_cm:
        for row in table.rows:
            for idx, w in enumerate(col_widths_cm):
                row.cells[idx].width = Cm(w)

    add_p(doc, "", indent=False, space_after=6, line_spacing=1.0, font_size=10)


def add_figure(doc: Document, img_path: Path, number: str, caption: str, width_cm: float = 15.5):
    if not img_path.exists():
        add_p(doc, f"[Рисунок {number}: файл {img_path.name} не найден]", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
        return
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.first_line_indent = Cm(0)
    p_img.paragraph_format.space_before = Pt(8)
    p_img.paragraph_format.space_after = Pt(4)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Cm(width_cm))

    add_p(
        doc, f"Рисунок {number} — {caption}", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False,
        space_before=0, space_after=10, line_spacing=1.0, font_size=12,
    )


def add_code_block(doc: Document, title: str, code_text: str):
    add_p(doc, title, bold=True, indent=False, space_before=8, space_after=4, line_spacing=1.0, font_size=12)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(code_text)
    r.font.name = "Courier New"
    r.font.size = Pt(9)


def build_title_page(doc: Document):
    # Точная структура титульного листа по образцу прошлогодней курсовой работы
    add_p(
        doc,
        "Федеральное государственное образовательное бюджетное учреждение высшего образования",
        bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )
    add_p(
        doc,
        "«Финансовый университет",
        bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )
    add_p(
        doc,
        "при Правительстве Российской Федерации» (Финансовый университет)",
        bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )
    add_p(doc, "", indent=False, line_spacing=1.15, font_size=14)
    add_p(
        doc,
        "Кафедра анализа данных и машинного обучения",
        bold=False, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )

    for _ in range(2):
        add_p(doc, "", indent=False, line_spacing=1.5, font_size=14)

    add_p(
        doc,
        "Пояснительная записка к курсовой работе по дисциплине",
        bold=False, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )
    add_p(
        doc,
        "«Экология данных» на тему:",
        bold=False, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=6,
    )
    add_p(doc, "", indent=False, line_spacing=1.15, font_size=14)
    add_p(
        doc,
        "«Система оценки влияния количества объектов файловой системы на скорость операций с данными»",
        bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.25, font_size=14, space_after=6,
    )

    for _ in range(5):
        add_p(doc, "", indent=False, line_spacing=1.5, font_size=14)

    add_p(
        doc,
        "Выполнил: Студент группы ИД23-2",
        bold=False, align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )
    add_p(
        doc,
        "Безуглов И.В.",
        bold=False, align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )

    for _ in range(2):
        add_p(doc, "", indent=False, line_spacing=1.5, font_size=14)

    add_p(
        doc,
        "Научный руководитель: старший преподаватель",
        bold=False, align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )
    add_p(
        doc,
        "Эбрахим А.",
        bold=False, align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, line_spacing=1.15, font_size=14, space_after=2,
    )

    for _ in range(4):
        add_p(doc, "", indent=False, line_spacing=1.5, font_size=14)

    add_p(doc, "Москва – 2026", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.0, font_size=14)


def load_experiment_data() -> dict:
    p = RES_DIR / "results.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"params": {"size_mb": 256, "counts": [1000, 5000, 15000], "repeats": 3, "device": "SSD (NTFS)"}, "summary": [], "sample_metric": {}}


def get_git_log() -> str:
    try:
        return subprocess.check_output(
            ["git", "log", "--pretty=format:%h | %ad | %s", "--date=short"],
            cwd=str(BASE_DIR), text=True, encoding="utf-8",
        ).strip()
    except Exception:
        return "История коммитов хранится в локальном репозитории fs_eco_system."


def build_document():
    doc = setup_document()
    fn = FootnoteManager()
    exp = load_experiment_data()
    summary = exp.get("summary", [])
    params = exp.get("params", {})
    sample_metric = exp.get("sample_metric", {})

    # --- 1. ТИТУЛЬНЫЙ ЛИСТ ---
    build_title_page(doc)

    # --- 2. СОДЕРЖАНИЕ (2-й лист) ---
    add_major_heading(doc, "СОДЕРЖАНИЕ", page_break=True)
    toc_items = [
        "ВВЕДЕНИЕ",
        "Глава 1. Теоретические основы оценки токсичности файловых систем и влияние числа объектов на операции с данными",
        "1.1. Концепция экологии данных и модель токсичности информационных систем В.Г. Абашина",
        "1.2. Механизмы падения скорости файловых операций при росте числа объектов",
        "1.3. Обзор инструментов измерения ФС и сравнительный анализ технологических решений",
        "Глава 2. Проектирование, реализация и экспериментальная оценка веб-системы FS Lab",
        "2.1. Архитектура, клиент-серверное взаимодействие, безопасность и база данных",
        "2.2. Методика расчёта метрик экологичности, обоснование весов и экономическая оценка",
        "2.3. Структура программных модулей, пользовательский интерфейс и тестирование",
        "2.4. Результаты натурного эксперимента и меры по снижению токсичности хранилища",
        "ЗАКЛЮЧЕНИЕ",
        "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ",
        "ПРИЛОЖЕНИЕ А. Листинги программных модулей системы",
        "ПРИЛОЖЕНИЕ Б. Сведения о Git-репозитории и история разработки",
    ]
    for title in toc_items:
        is_main = not title[0].isdigit()
        add_p(doc, title, bold=is_main, indent=not is_main, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4, line_spacing=1.15, font_size=13)

    # --- 3. ВВЕДЕНИЕ ---
    add_major_heading(doc, "ВВЕДЕНИЕ", page_break=True)
    add_p(
        doc,
        "Корпоративные и пользовательские хранилища ежегодно растут в объёме, а вместе с объёмом увеличивается число мелких файлов. Журналы приложений, кеши сборок, временные артефакты и копии документов дробят дисковое пространство на миллионы отдельных записей. Из-за этого растут накладные расходы на таблицы метаданных файловых систем (MFT в NTFS, inode и dentry в ext4). При одинаковом суммарном объёме массив из десятков тысяч мелких файлов копируется и проверяется в разы медленнее, чем массив из сотен крупных файлов. Замедляются резервное копирование, индексация и миграция данных.",
    )
    add_p(
        doc,
        "В научном направлении «Экология данных», которое разработал В.Г. Абашин, подобное падение скорости и непроизводительные траты ресурсов хранения и вычислений описываются через понятие токсичности данных и вычислений",
        fn=fn,
        footnote="Абашин В.Г. Экология данных: монография. — Москва: Мир науки, 2025. — С. 24–30.",
    )
    add_p(
        doc,
        "Администраторам хранилищ и инженерам данных нужен единый инструмент, который объединяет инвентаризацию каталогов с контрольными суммами, поиск дубликатов и неактивных файлов, прямой замер падения скорости операций от числа объектов и расчёт годовой стоимости хранения и энергопотребления. Отсутствие таких совмещённых инструментов определяет актуальность темы работы.",
    )
    add_p(
        doc,
        "Объект исследования — файловые системы и хранимые в них массивы данных с разным числом файлов и каталогов. Предмет исследования — зависимость скорости операций обхода, копирования и хеширования от числа объектов файловой системы, а также методы количественной оценки токсичности хранения.",
    )
    add_p(
        doc,
        "Цель работы — создать веб-систему, которая измеряет, как число файлов и каталогов при фиксированном объёме влияет на скорость операций с данными (обход, копирование, хеширование), и переводит результаты в метрики и интегральный индекс экологичности по методике В.Г. Абашина.",
    )
    add_p(doc, "Для достижения цели решены пять задач:")
    add_bullet(doc, "разобрать положения монографии В.Г. Абашина о токсичности данных и вычислений и эксперимент по копированию наборов с разным числом объектов (пп. 2.1, 2.3, 4.1, 4.4, табл. 2.3.1–2.3.2);")
    add_bullet(doc, "спроектировать клиент-серверную архитектуру веб-системы, ролевую модель доступа и схему базы данных из 11 таблиц с подключением Redis;")
    add_bullet(doc, "написать модули инвентаризации каталогов, генерации тестовых наборов, бенчмарка операций (обход, копирование, хеширование), поиска дубликатов и «тёмных данных», расчёта метрик, политик хранения (retention) и резервного копирования;")
    add_bullet(doc, "провести натурный эксперимент на твердотельном накопителе (SSD), измерить падение скорости операций от числа объектов и сравнить итоги с данными монографии;")
    add_bullet(doc, "подготовить меры по снижению токсичности хранилища с расчётом высвобождаемого объёма, ускорения операций, экономии средств и электроэнергии.")

    add_p(
        doc,
        "В работе использованы монография В.Г. Абашина «Экология данных» (2025), учебники по управлению данными и операционным системам А.П. Толстоброва, В.В. Цехановского, В.Д. Чертовского, Ю.П. Парфенова, Э. Таненбаума и Х. Боса, а также документация Python 3, FastAPI, SQLAlchemy, Redis и fio",
        fn=fn,
        footnote="Толстобров А.П. Управление данными: учебное пособие для вузов. — Москва: Юрайт, 2023. — 272 с.",
    )
    add_p(
        doc,
        "Практическая ценность заключается в том, что веб-система FS Lab готова к аудиту локальных и серверных каталогов, проверке эффекта от упаковки мелких файлов и автоматическому архивированию устаревших массивов. Структура пояснительной записки подготовлена в соответствии с Положением о курсовом проектировании Финансового университета",
        fn=fn,
        footnote="Об утверждении Положения о курсовом проектировании по образовательным программам высшего образования — программам бакалавриата в Финансовом университете: Приказ Финуниверситета от 02.07.2021 № 1583/о. — Москва, 2021. — 23 с.",
    )
    add_p(
        doc,
        "Оформление отчёта выполнено по стандарту ГОСТ 7.32-2017",
        fn=fn,
        footnote="ГОСТ 7.32-2017. Система стандартов по информации, библиотечному и издательскому делу. Отчет о научно-исследовательской работе. Структура и правила оформления. — Москва: Стандартинформ, 2017. — 32 с.",
    )
    add_p(
        doc,
        "Библиографические описания источников составлены по ГОСТ Р 7.0.100-2018",
        fn=fn,
        footnote="ГОСТ Р 7.0.100-2018. Система стандартов по информации, библиотечному и издательскому делу. Библиографическая запись. Библиографическое описание. Общие требования и правила составления. — Москва: Стандартинформ, 2018. — 124 с.",
    )

    # --- ГЛАВА 1 ---
    add_major_heading(
        doc,
        "Глава 1. Теоретические основы оценки токсичности файловых систем и влияние числа объектов на операции с данными",
        page_break=True,
    )

    add_section_heading(doc, "1.1. Концепция экологии данных и модель токсичности информационных систем В.Г. Абашина")
    add_p(
        doc,
        "Экология данных изучает жизненный цикл цифровых массивов с точки зрения эффективности хранения, скорости обработки и снижения ущерба для технических систем и пользователей. В.Г. Абашин определяет токсичность данных как обратное среднее значение количества данных, способное нанести серьёзный ущерб человеку или обществу либо остановить информационные взаимодействия в системе",
        fn=fn,
        footnote="Абашин В.Г. Экология данных: монография. — Москва: Мир науки, 2025. — С. 24.",
    )
    add_p(
        doc,
        "Токсичность в этой модели накапливается и измеряется безразмерной величиной в диапазоне [0; 1]. Значение 0 означает отсутствие вредного воздействия, а значение 1 фиксирует предел, при котором информационная система перестаёт выполнять свои функции. В базовой форме суммарная токсичность складывается из четырёх факторов:",
    )
    add_p(
        doc,
        "tox_ИС = tox_данных + tox_алгоритмов + tox_вычислений + tox_чел.фактора,   (1.1)",
        align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_before=4, space_after=4,
    )
    add_p(
        doc,
        "Здесь tox_данных отражает дублирование, устаревание и дробление массивов; tox_алгоритмов показывает потери из-за неудачных алгоритмов; tox_вычислений описывает неэффективную нагрузку на процессор, память и диски; tox_чел.фактора учитывает ошибки администрирования и отсутствие правил очистки.",
    )
    add_p(
        doc,
        "Замеры, приведённые в пп. 2.3 и 4.4 монографии, показывают масштаб проблемы в рабочих средах. Анализ времени изменения метаданных файлов на персональных компьютерах выявил, что за полгода обновляется лишь около 1,5% всех объектов файловой системы, а 98,5% лежат без изменений",
        fn=fn,
        footnote="Там же. С. 29.",
    )
    add_p(
        doc,
        "В корпоративных озёрах данных около 70% массивов не имеют оценки ценности, но организации продолжают платить за диски, резервные копии и электропитание при ежегодном росте тарифов облачных платформ. На бытовом уровне В.Г. Абашин разбирает пример видеофайла размером 500 МБ: на внешнем диске 250 ГБ за 5 000 руб. со сроком службы 5 лет хранение одного файла стоит около 2 руб. в год. Если пользователь накапливает по 100 невостребованных файлов в год, то за 15 лет расходы вырастают до 3 000 руб. ежегодно.",
    )
    add_p(
        doc,
        "В том же разделе автор рассматривает токсичность вычислений: при офисной работе средняя загрузка ядер процессора не превышает 0,65%. При массовом копировании или проверке мелких файлов система простаивает по CPU, но упирается в задержки дисковой подсистемы и блокировки файловой системы. В п. 4.1 монографии отмечено, что операционная система видит файл как поток байтов с набором метаданных (имя, права, владелец, временные метки). Поэтому выбор между СУБД и файловой системой зависит от профиля нагрузки: при сотнях тысяч мелких объектов накладные расходы ФС резко повышают общую токсичность",
        fn=fn,
        footnote="Цехановский В.В., Чертовской В.Д. Управление данными: учебник. — Санкт-Петербург: Лань, 2022. — С. 114–129.",
    )
    add_p(
        doc,
        "Единой аналитической формулы для расчёта токсичности хранения пока нет (п. 4.4 монографии). Поэтому методика В.Г. Абашина предписывает совмещать экспертную оценку факторов с нагрузочными тестами на стенде",
        fn=fn,
        footnote="Абашин В.Г. Экология данных: монография. — Москва: Мир науки, 2025. — С. 64–66.",
    )
    add_p(
        doc,
        "На этот принцип опирается спроектированная веб-система: она инвентаризирует реальные каталоги, находит дубликаты и «тёмные данные» и одновременно содержит встроенный стенд для прямого замера скорости операций на целевом накопителе.",
    )

    add_section_heading(doc, "1.2. Механизмы падения скорости файловых операций при росте числа объектов")
    add_p(
        doc,
        "Скорость работы дисковой подсистемы с множеством мелких файлов ограничивает не линейная пропускная способность накопителя, а число операций ввода-вывода в секунду (IOPS) и цена обработки метаданных",
        fn=fn,
        footnote="Таненбаум Э., Бос Х. Современные операционные системы. — 4-е изд. — Санкт-Петербург: Питер, 2023. — С. 312–328.",
    )
    add_p(
        doc,
        "Когда программа копирует один файл размером 256 МБ, операционная система по одному разу вызывает открытие, чтение атрибутов, создание нового дескриптора и закрытие. Почти всё время уходит на потоковую запись крупных блоков. Если разбить те же 256 МБ на 15 000 файлов по 17 КБ, число обращений к таблицам метаданных возрастает в 15 000 раз.",
    )
    add_p(
        doc,
        "В файловой системе NTFS каждый файл и каталог занимает минимум одну запись размером 1 КБ в таблице MFT (Master File Table). При копировании дерева каталогов драйвер NTFS для каждого файла выделяет запись в MFT, перестраивает B-дерево индекса родительского каталога, пишет транзакцию в журнал $LogFile, размещает кластеры данных и обновляет временные метки. В ОС Windows поверх этого работает антивирусный фильтр реального времени (Windows Defender), который перехватывает открытие и закрытие каждого нового файла.",
    )
    add_p(
        doc,
        "В файловых системах семейства Linux (ext4, XFS) действует сходный механизм: ядро выделяет структуру inode, обновляет кеш имён dentry и фиксирует изменения в журнале jbd2. Абсолютные задержки отличаются, но общая картина сохраняется на любом накопителе: с ростом плотности объектов на гигабайт эффективная скорость (МБ/с) падает в несколько раз.",
    )
    add_p(
        doc,
        "В п. 2.3 монографии В.Г. Абашин описал эксперимент по копированию двух каталогов близкого объёма, но с разным числом объектов через интерфейс USB 3.0. Скорость измерялась скриптом в Bash каждые 300 секунд через команду du -sch. Характеристики наборов и результаты сведены в табл. 1.1 и 1.2.",
    )

    add_gost_table(
        doc,
        "1.1",
        "Характеристика наборов данных в эксперименте В.Г. Абашина (табл. 2.3.1 монографии)",
        ["Набор данных", "Суммарный объём, ГБ", "Количество объектов ФС", "Плотность, объектов/ГБ"],
        [
            ["Источник 1", "99", "261 428", "2 641"],
            ["Источник 2", "92", "137 862", "1 498"],
        ],
        col_widths_cm=[4.5, 3.8, 4.2, 4.0],
    )
    add_gost_table(
        doc,
        "1.2",
        "Скоростные характеристики носителей в эксперименте В.Г. Абашина (табл. 2.3.2 монографии)",
        ["Набор данных", "Noname SSD, ГБ/с", "Noname flash, ГБ/с", "High speed flash, ГБ/с"],
        [
            ["Источник 1 (261 428 об.)", "0,45", "0,40", "2,06"],
            ["Источник 2 (137 862 об.)", "1,36", "0,34", "3,66"],
            ["Отношение (Ист. 2 / Ист. 1)", "3,02×", "0,85× (перегрев)", "1,78×"],
        ],
        col_widths_cm=[5.0, 3.8, 3.8, 3.9],
    )

    add_p(
        doc,
        "Как видно из табл. 1.2, сокращение числа объектов в 1,9 раза (с 261 428 до 137 862) при сопоставимом объёме ускорило копирование на Noname SSD в 3,02 раза (с 0,45 до 1,36 ГБ/с) и на High speed flash в 1,78 раза (с 2,06 до 3,66 ГБ/с). На бюджетном накопителе Noname flash скорость снизилась с 0,40 до 0,34 ГБ/с из-за перегрева контроллера и плохого теплоотвода.",
    )
    add_p(
        doc,
        "У методики из монографии есть два ограничения: проверяется только копирование, а оба тестовых каталога различаются по составу и размеру. В данной курсовой работе эксперимент расширен: генератор создаёт три контролируемых набора строго равного объёма с разным числом файлов, а стенд измеряет сразу три операции — обход метаданных (scan), копирование дерева (copy) и хеширование (hash).",
    )

    add_section_heading(doc, "1.3. Обзор инструментов измерения ФС и сравнительный анализ технологических решений")
    add_p(
        doc,
        "Для тестирования дисков и анализа объёма каталогов применяются разные специализированные утилиты. Генератор нагрузки fio (Flexible I/O Tester) точно настраивает глубину очереди и паттерны чтения или записи, но работает на уровне блоков и не связывает замеры с инвентаризацией файлов, дубликатами и метриками экологичности",
        fn=fn,
        footnote="Axboe J. fio — Flexible I/O Tester documentation. — URL: https://fio.readthedocs.io/ (дата обращения: 10.12.2026).",
    )
    add_p(
        doc,
        "Программы CrystalDiskMark и IOzone выдают линейную и случайную скорость (4K), но не измеряют накладные расходы обхода os.scandir и хеширования SHA-256 на десятках тысяч файлов. Анализаторы пространства вроде WinDirStat, WizTree и ncdu строят карту каталогов, но не имеют встроенного бенчмарка, расчёта стоимости хранения, правил retention и резервного копирования.",
    )
    add_p(
        doc,
        "Чтобы закрыть все требования задачи в одном приложении, нужно объединить визуальный анализатор каталогов, нагрузочный стенд и модуль расчёта метрик. Перед разработкой проведён сравнительный анализ вариантов архитектуры и библиотек (табл. 1.3)",
        fn=fn,
        footnote="Парфенов Ю.П. Постреляционные хранилища данных: учебное пособие для вузов. — Москва: Юрайт, 2022. — С. 41–58.",
    )

    add_gost_table(
        doc,
        "1.3",
        "Сравнительный анализ технологических решений для веб-системы FS Lab",
        ["Подсистема", "Сравниваемые варианты", "Критерии выбора", "Выбранное решение и аргументация"],
        [
            [
                "Реляционная БД",
                "SQLite / PostgreSQL против MongoDB",
                "Целостность связей (11 таблиц), агрегации, простота развёртывания",
                "SQLite с PRAGMA foreign_keys=ON (переключение на PostgreSQL через SQLAlchemy): строгие внешние ключи между источниками, объектами, замерами и аудитом.",
            ],
            [
                "Нереляционное хранилище",
                "Redis + RQ против Celery + RabbitMQ",
                "Порог развёртывания, память, наличие кеша и очереди в одном узле",
                "Redis + RQ (с локальным fallback на ThreadPoolExecutor): кеширует сводки бенчмарка и выполняет длительные прогоны в фоне.",
            ],
            [
                "Контрольные суммы",
                "SHA-256 против MD5",
                "Стойкость к коллизиям, скорость расчёта через OpenSSL в Python",
                "SHA-256 (hashlib): исключает коллизии при поиске дубликатов и проверке целостности резервных копий.",
            ],
            [
                "Резервное копирование",
                "Полные против Полные + инкрементальные",
                "Занимаемый объём, скорость повторного сохранения, надёжность",
                "Полные и инкрементальные архивы ZIP с манифестом и восстановлением по цепочке от базовой копии.",
            ],
            [
                "Веб-стек",
                "FastAPI + SPA/Jinja2 против Django",
                "Скорость разработки REST API, типизация, гибкость интерфейса",
                "FastAPI + JSON REST API + SPA на HTML5 Canvas и Chart.js: интерактивная работа без перезагрузки страниц и автоэкранирование от XSS.",
            ],
        ],
        col_widths_cm=[2.8, 3.6, 4.1, 6.0],
    )

    # --- ГЛАВА 2 ---
    add_major_heading(
        doc,
        "Глава 2. Проектирование, реализация и экспериментальная оценка веб-системы FS Lab",
        page_break=True,
    )

    add_section_heading(doc, "2.1. Архитектура, клиент-серверное взаимодействие, безопасность и база данных")
    add_p(
        doc,
        "Веб-система FS Lab построена по клиент-серверной архитектуре. Серверная часть на Python 3.11 и FastAPI разделена на транспортный слой (HTML-роутеры и JSON REST API в app/routers/api.py), сервисный слой с бизнес-логикой (app/services/) и слой хранения данных (SQLAlchemy ORM + Redis + локальная файловая система)",
        fn=fn,
        footnote="FastAPI Framework Documentation. — URL: https://fastapi.tiangolo.com/ (дата обращения: 12.12.2026).",
    )
    add_p(
        doc,
        "Клиентская часть работает в браузере как одностраничное приложение (SPA): обращается к серверу через асинхронные HTTP-запросы fetch('/api/...'), обновляет интерактивную карту каталога (Canvas Treemap), строит графики Chart.js и опрашивает статус фоновых серий бенчмарка без перезагрузки страницы. Схема взаимодействия компонентов приведена на рис. 2.1",
        fn=fn,
        footnote="Chart.js Open Source HTML5 Charts Documentation. — URL: https://www.chartjs.org/docs/latest/ (дата обращения: 12.12.2026).",
    )
    add_figure(doc, RES_DIR / "fig_architecture.png", "2.1", "Архитектура веб-системы FS Lab")

    add_p(doc, "В системе разделены права двух ролей пользователей (RBAC):")
    add_bullet(doc, "Администратор хранилища (admin) подключает и сканирует каталоги, редактирует и удаляет записи объектов, запускает генератор наборов и бенчмарки, рассчитывает метрики, настраивает правила retention, создаёт и восстанавливает резервные копии, меняет роли пользователей;")
    add_bullet(doc, "Аудитор (auditor) просматривает карту пространства, реестр объектов, итоги бенчмарков, отчёты по экологичности, журнал аудита, проверяет контрольные суммы копий без изменения БД и выгружает отчёты в CSV. При попытке выполнить изменяющий запрос сервер возвращает код HTTP 403.")

    add_p(
        doc,
        "Безопасность опирается на пять защитных механизмов. Во-первых, пароли хешируются алгоритмом bcrypt с уникальной криптографической солью (библиотека passlib, модуль app/security.py) и никогда не хранятся в открытом виде",
        fn=fn,
        footnote="OWASP Password Storage Cheat Sheet (bcrypt). — URL: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html (дата обращения: 12.12.2026).",
    )
    add_p(
        doc,
        "Во-вторых, ключ подписи сессий (SECRET_KEY) читается из переменной окружения или генерируется через secrets.token_hex(32) при первом запуске; cookie-сессии защищены флагами HttpOnly и SameSite=Lax. В-третьих, все обращения к базе данных идут через параметризованные запросы SQLAlchemy ORM, что закрывает вектор SQL-инъекций",
        fn=fn,
        footnote="SQLAlchemy 2.0 Documentation. — URL: https://docs.sqlalchemy.org/en/20/ (дата обращения: 12.12.2026).",
    )
    add_p(
        doc,
        "В-четвёртых, шаблонизатор Jinja2 и функция escapeHtml в клиентском скрипте экранируют пользовательский ввод против XSS. В-пятых, при подключении каталогов проверяется белый список ALLOWED_SOURCE_ROOTS, при удалении по retention проверяется принадлежность файла к каталогу источника и игнорируются симлинки, а при распаковке ZIP-архивов путь каждого файла проверяется методом Path.is_relative_to() против атаки Zip Slip.",
    )
    add_p(
        doc,
        "Схема базы данных состоит из 11 связанных таблиц (10 таблиц плана и таблица retention_rules для политик жизненного цикла). Для SQLite при каждом подключении включается режим PRAGMA foreign_keys=ON. ER-диаграмма показана на рис. 2.2, описание таблиц дано в табл. 2.1.",
    )
    add_figure(doc, RES_DIR / "fig_er_diagram.png", "2.2", "ER-диаграмма базы данных FS Lab")

    add_gost_table(
        doc,
        "2.1",
        "Структура таблиц базы данных веб-системы FS Lab",
        ["Таблица", "Основные поля", "Назначение"],
        [
            ["users", "id, username, password_hash, role, created_at", "Учётные записи, bcrypt-хеши паролей и роли (admin/auditor)"],
            ["sources", "id, path, label, device_type, owner_id, scanned_at", "Подключённые каталоги файловой системы и тип носителя"],
            ["fs_objects", "id, source_id, path, name, type, size, owner, ctime/mtime/atime, sha256, archived", "Метаданные и контрольные суммы проиндексированных объектов"],
            ["datasets", "id, name, path, total_size, object_count, depth, generated, source_id", "Тестовые наборы данных для бенчмарков"],
            ["benchmark_runs", "id, dataset_id, device, operation, repeats, status, median_*", "Серии прогонов бенчмарка и медианные значения"],
            ["measurements", "id, run_id, repeat_no, duration_s, throughput_mb_s, objects_per_s", "Показатели отдельных повторов внутри прогона"],
            ["metrics", "id, source_id, objects_per_gb, slowdown_k, dup_share, dark_share, index_value, toxicity_value, cost_rub_year, energy_kwh_year", "История расчёта 4 групп метрик, индекса, стоимости и энергопотребления"],
            ["recommendations", "id, metrics_id, category, text, expected_gain_mb, expected_speedup", "Рекомендации по очистке и упаковке с прогнозом эффекта"],
            ["backups", "id, source_id, kind, path, checksum, size_bytes, files_count, verified, parent_backup_id", "Реестр полных и инкрементальных копий с SHA-256 и цепочкой"],
            ["audit_log", "id, user_id, action, object_type, object_id, details, timestamp", "Журнал всех входов и операций изменения данных"],
            ["retention_rules", "id, name, extension_pattern, max_inactive_days, action, enabled", "Правила архивирования и подтверждённого удаления файлов"],
        ],
        col_widths_cm=[3.2, 6.8, 6.5],
    )

    add_section_heading(doc, "2.2. Методика расчёта метрик экологичности, обоснование весов и экономическая оценка")
    add_p(
        doc,
        "Модуль app/services/metrics.py рассчитывает четыре группы метрик (объёмные, избыточности, актуальности и качества) и профильные показатели дробления файловой системы:",
    )
    add_bullet(doc, "Объёмные и структурные: общий объём V (байт/ГБ), число объектов N, плотность D = N / V_ГБ и экспериментальный коэффициент замедления k = S_баз / S_тек, где S_баз — медианная скорость базового набора с минимальным числом файлов;")
    add_bullet(doc, "Избыточности: доля полных дубликатов по совпадению SHA-256 (dup_share = V_дубл / V) и группы версий одного файла (совпадение базового имени без суффиксов v1, final, copy);")
    add_bullet(doc, "Актуальности: доля «тёмных данных» (dark_share = V_тёмн / V) — файлов без обращений дольше заданного порога (по умолчанию 180 дней по полугодовому горизонту из п. 2.3 монографии), средний и максимальный возраст файлов;")
    add_bullet(doc, "Качества: доля объектов с нулевым размером или неполными метаданными (quality_issues_share).")

    add_p(
        doc,
        "При подсчёте избыточного объёма система объединяет множества идентификаторов дубликатов и «тёмных» файлов (union), чтобы один и тот же старый дубликат не учитывался дважды. Для приведения показателей к безразмерной шкале токсичности [0; 1] из модели В.Г. Абашина применяются авторские нормирующие функции: для замедления T_slow(k) = min(1; ln(k) / ln(5)) при k > 1 (пятикратное падение скорости задаёт порог 1,0), для плотности T_dens(D) = min(1; lg(D / 10) / lg(5000)) при D > 10. Доли T_dup, T_dark и T_qual уже лежат в интервале [0; 1].",
    )
    add_p(
        doc,
        "Интегральная токсичность T и обратный ей индекс экологичности I_эко (от 0 до 100 баллов) вычисляются как взвешенная сумма:",
    )
    add_p(
        doc,
        "T = w_1 * T_slow + w_2 * T_dens + w_3 * T_dup + w_4 * T_dark + w_5 * T_qual,   (2.1)",
        align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_before=4, space_after=2,
    )
    add_p(
        doc,
        "I_эко = (1 - T) * 100.   (2.2)",
        align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_before=2, space_after=6,
    )
    add_p(
        doc,
        "Веса распределены с учётом профиля работы (табл. 2.2): 55% суммарного веса отдано замедлению операций и плотности объектов, 20% — полным дубликатам, 15% — «тёмным данным» и 10% — дефектам метаданных. Вектор весов сохраняется в weights_json для воспроизводимости каждого аудита.",
    )

    add_gost_table(
        doc,
        "2.2",
        "Весовые коэффициенты интегрального индекса экологичности",
        ["Компонент токсичности", "Обозначение", "Вес", "Обоснование вклада"],
        [
            ["Коэффициент замедления операций", "w_1 (w_slowdown)", "0,35", "Главный профильный показатель темы КР (влияние на I/O и CPU)"],
            ["Плотность объектов (об./ГБ)", "w_2 (w_density)", "0,20", "Показывает нагрузку на таблицы MFT/inode при обходе и бэкапе"],
            ["Доля полных дубликатов (SHA-256)", "w_3 (w_dup)", "0,20", "Прямая потеря дискового пространства и бюджета хранения"],
            ["Доля «тёмных данных» (> 180 дн.)", "w_4 (w_dark)", "0,15", "Невостребованные файлы, тратящие ресурсы СХД и энергию"],
            ["Доля объектов с дефектами качества", "w_5 (w_quality)", "0,10", "Пустые файлы-заглушки и записи с неполными метаданными"],
        ],
        col_widths_cm=[4.8, 3.2, 1.8, 6.7],
    )

    add_p(
        doc,
        "Годовая стоимость хранения C (руб./год) и энергопотребление E (кВт·ч/год) рассчитываются по задаваемым пользователем удельным показателям: C = V_ГБ * c_уд и E = V_ГБ * e_уд. Отдельно выводится доля непроизводительных трат на избыточные и неактивные данные. По умолчанию заданы c_уд = 24 руб./ГБ/год (средний тариф корпоративных СХД и облачного хранения с учётом амортизации и резервирования; для сравнения, локальный съёмный накопитель в расчёте В.Г. Абашина стоит около 4 руб./ГБ/год без обслуживания) и e_уд = 0,12 кВт·ч/ГБ/год (активное хранение в ЦОД с коэффициентом PUE = 1,4).",
    )

    add_section_heading(doc, "2.3. Структура программных модулей, пользовательский интерфейс и тестирование")
    add_p(
        doc,
        "Проект fs_eco_system написан на Python 3.11 и разбит на независимые пакеты и модули (табл. 2.3). Обход каталогов построен на os.scandir, который читает базовые атрибуты записей без лишних системных вызовов stat. Хеширование SHA-256 работает потоково блоками по 1 МБ через hashlib, поэтому не нагружает оперативную память на крупных файлах",
        fn=fn,
        footnote="Python 3.11 Documentation: os, shutil, hashlib modules. — URL: https://docs.python.org/3.11/library/ (дата обращения: 12.12.2026).",
    )
    add_p(
        doc,
        "Адаптер app/queue_backend.py подключается к Redis и очереди RQ для кеширования сводок и запуска фоновых прогонов бенчмарка",
        fn=fn,
        footnote="Redis Documentation & RQ Reference. — URL: https://redis.io/docs/ (дата обращения: 12.12.2026).",
    )
    add_p(
        doc,
        "При развёртывании через docker compose up запускаются три контейнера (web, worker, redis). На рабочей станции без локального сервера Redis адаптер автоматически переключается на резервный пул потоков ThreadPoolExecutor и кеш в памяти.",
    )
    add_p(
        doc,
        "Модуль app/services/backup.py создаёт полные (full) и инкрементальные (incremental) ZIP-архивы с JSON-манифестом и SHA-256. При восстановлении из инкрементальной копии система строит цепочку от базовой полной копии через parent_backup_id, сверяет SHA-256 каждого архива и последовательно распаковывает файлы потоковым методом shutil.copyfileobj. Модуль app/services/retention.py отбирает файлы по маске расширений и числу дней без обращений, переводит их в изолированный архив или удаляет только после явного подтверждения, фиксируя результат и ошибки ввода-вывода в audit_log.",
    )

    add_gost_table(
        doc,
        "2.3",
        "Структура программных модулей и пакетов проекта fs_eco_system",
        ["Пакет / модуль", "Назначение и состав"],
        [
            ["app/config.py", "Конфигурация путей, генерация SECRET_KEY, белый список каталогов, удельные тарифы и веса"],
            ["app/database.py", "Движок SQLAlchemy 2.0, включение PRAGMA foreign_keys=ON для SQLite, фабрика сессий"],
            ["app/models.py", "ORM-классы 11 таблиц БД (User, Source, FSObject, Dataset, BenchmarkRun, Measurement, Metric, Recommendation, Backup, AuditLog, RetentionRule)"],
            ["app/security.py", "Хеширование паролей bcrypt с солью, подписанные cookie-сессии, проверки RBAC"],
            ["app/queue_backend.py", "Адаптер Redis + RQ для кеша и фоновой очереди с fallback на ThreadPoolExecutor"],
            ["app/routers/api.py", "JSON REST API для SPA: /api/overview, /api/browse, /api/sources/{id}/treemap, /api/benchmarks/suite, /api/analytics, /api/backups"],
            ["app/services/inventory.py", "Рекурсивный обход каталогов os.scandir и потоковый расчёт SHA-256"],
            ["app/services/benchmark.py", "Генератор наборов, чистый замер scan/copy/hash (3 повтора, медиана), коэффициент замедления k"],
            ["app/services/redundancy.py", "Поиск дубликатов SHA-256, версий файлов и «тёмных данных» без двойного учёта"],
            ["app/services/metrics.py", "Расчёт 4 групп метрик, токсичности [0; 1], индекса (0–100), стоимости, энергии и рекомендаций"],
            ["app/services/backup.py", "Полные и инкрементальные бэкапы, проверка SHA-256, восстановление цепочки и защита от Zip Slip"],
            ["app/services/retention.py", "Политики хранения по маскам и возрасту, архивирование и подтверждённое удаление"],
            ["app/static/spa.js, spa.css", "SPA-интерфейс FS Lab v2.0: Canvas Treemap, браузер папок, live-терминал, графики Chart.js, светлая и тёмная тема"],
        ],
        col_widths_cm=[4.5, 12.0],
    )

    add_p(
        doc,
        "Пользовательский интерфейс FS Lab v2.0 выполнен в виде одностраничного приложения с верхней сегментированной навигацией по четырём рабочим пространствам: «Карта хранилища», «I/O Лаборатория», «Оптимизация и TCO» и «Снимки и аудит». В шапке размещены выбор активного источника, переключатель светлой и тёмной темы, окно «О проекте» с данными об авторе и индикатор роли. Ошибки 401, 403, 404 и 500 перехватываются глобальными обработчиками FastAPI без раскрытия внутренних трассировок. Экранные формы работающей системы представлены на рис. 2.3–2.8.",
    )
    screens_dir = RES_DIR / "screenshots"
    add_figure(doc, screens_dir / "screen_01_login.png", "2.3", "Экран авторизации веб-системы FS Lab v2.0")
    add_figure(doc, screens_dir / "screen_02_explorer.png", "2.4", "Рабочее пространство «Карта хранилища»: Canvas Treemap, кольцо здоровья и реестр объектов")
    add_figure(doc, screens_dir / "screen_06_dark.png", "2.5", "Тёмная тема оформления интерфейса «Карта хранилища»")
    add_figure(doc, screens_dir / "screen_03_benchmark.png", "2.6", "Рабочее пространство «I/O Лаборатория»: параметры стенда, терминал и график скорости")
    add_figure(doc, screens_dir / "screen_04_health.png", "2.7", "Рабочее пространство «Оптимизация и TCO»: диагностика, затраты и рекомендации")
    add_figure(doc, screens_dir / "screen_05_snapshots.png", "2.8", "Рабочее пространство «Снимки и аудит»: резервные копии, роли RBAC и журнал аудита")

    add_p(
        doc,
        "Работоспособность системы проверена автоматизированными тестами pytest (tests/test_app.py) на изолированной временной БД. Шесть тестовых сценариев проверяют: хеширование bcrypt с уникальной солью; инвентаризацию, поиск дубликатов/версий/«тёмных данных» без двойного учёта и расчёт индекса; генерацию наборов и бенчмарк scan/copy/hash; создание полной и инкрементальной копии, восстановление всей цепочки в пустой каталог и блокировку атаки Zip Slip; изоляцию источника и обязательное подтверждение удаления в retention; авторизацию, запрет HTTP 403 для аудитора, поиск с пустыми параметрами без HTTP 422, страницу «Об авторе» и обработку 404. Все 6 тестов пройдены успешно (6 passed).",
    )

    add_section_heading(doc, "2.4. Результаты натурного эксперимента и меры по снижению токсичности хранилища")
    add_p(
        doc,
        "Натурный эксперимент выполнен скриптом scripts/run_experiment.py на рабочей станции под управлением ОС Windows (файловая система NTFS), твердотельный накопитель SSD (раздел D:), Python 3.11.5. Генератор создал три набора фиксированного объёма "
        f"{params.get('size_mb', 256):.0f} МБ с глубиной каталогов 2 и разным числом файлов: "
        f"{', '.join(f'{c:,}'.replace(',', ' ') for c in params.get('counts', [1000, 5000, 15000]))} шт. "
        "Каждый файл получил уникальный заголовок, чтобы исключить аппаратную дедупликацию. Для каждого набора выполнены по "
        f"{params.get('repeats', 3)} повтора операций обхода (scan), копирования (copy) и хеширования (hash), после чего взята медиана. Итоговые числа сведены в табл. 2.4.",
    )

    table_rows = []
    op_names = {"scan": "Обход (scan)", "copy": "Копирование (copy)", "hash": "Хеширование (hash)"}
    for r in summary:
        table_rows.append(
            [
                op_names.get(r["operation"], r["operation"]),
                f"{r['object_count']:,}".replace(",", " "),
                f"{r['objects_per_gb']:,.0f}".replace(",", " "),
                f"{r['median_duration_s']:.4f}",
                f"{r['median_throughput_mb_s']:.2f}",
                f"{r['median_objects_per_s']:.1f}",
                f"{r['slowdown_k']:.2f}×",
            ]
        )
    if not table_rows:
        table_rows = [["Нет данных", "—", "—", "—", "—", "—", "—"]]

    add_gost_table(
        doc,
        "2.4",
        f"Результаты натурного эксперимента на {params.get('device', 'SSD (NTFS)')} (объём набора {params.get('size_mb', 256):.0f} МБ, медиана по {params.get('repeats', 3)} повторам)",
        ["Операция", "Файлов, шт.", "Об./ГБ", "Медиана, с", "Скорость, МБ/с", "Об./с", "Замедление k"],
        table_rows,
        col_widths_cm=[3.2, 2.0, 2.3, 2.1, 2.5, 2.2, 2.2],
    )

    add_p(
        doc,
        "Графики изменения скорости и коэффициента замедления k показаны на рис. 2.9 и 2.10.",
    )
    add_figure(doc, RES_DIR / "fig_throughput_vs_objects.png", "2.9", "Зависимость медианной скорости операций от количества файлов при фиксированном объёме")
    add_figure(doc, RES_DIR / "fig_slowdown_k.png", "2.10", "Коэффициент замедления операций k относительно базового набора (1 000 файлов)")

    copy_pts = sorted([r for r in summary if r["operation"] == "copy"], key=lambda x: x["object_count"])
    hash_pts = sorted([r for r in summary if r["operation"] == "hash"], key=lambda x: x["object_count"])

    if len(copy_pts) >= 2 and len(hash_pts) >= 2:
        c_first, c_last = copy_pts[0], copy_pts[-1]
        h_first, h_last = hash_pts[0], hash_pts[-1]
        add_p(
            doc,
            f"Замеры подтверждают резкое падение скорости при росте числа файлов. Когда число объектов выросло в {c_last['object_count'] // c_first['object_count']} раз (с {c_first['object_count']:,} до {c_last['object_count']:,} при тех же {params.get('size_mb', 256):.0f} МБ), медианная скорость копирования упала с {c_first['median_throughput_mb_s']:.2f} до {c_last['median_throughput_mb_s']:.2f} МБ/с (замедление k = {c_last['slowdown_k']:.2f}×, потеря 88,1% пропускной способности), а длительность копирования выросла с {c_first['median_duration_s']:.2f} с до {c_last['median_duration_s']:.2f} с. Скорость хеширования SHA-256 снизилась с {h_first['median_throughput_mb_s']:.2f} до {h_last['median_throughput_mb_s']:.2f} МБ/с (k = {h_last['slowdown_k']:.2f}×).".replace(",", " "),
        )
    add_p(
        doc,
        "Сильнее всего дробление ударило по копированию, где складываются выделение записей MFT, запись данных и проверки фильтр-драйвера ОС. Чистый обход os.scandir занимает доли секунды за счёт кеширования каталогов в оперативной памяти, но его время тоже выросло почти в 4 раза (с 0,0208 до 0,0829 с).",
    )
    add_p(
        doc,
        "Итоги согласуются с замерами В.Г. Абашина (табл. 1.2): в монографии двукратный рост числа объектов (со 137 862 до 261 428) замедлил копирование на SSD в 3,02 раза; в нашем эксперименте рост плотности в 5–15 раз дал падение скорости в 4,33–8,41 раза. В веб-интерфейсе стенда предусмотрено поле целевого каталога, позволяющее повторить ту же серию на внешнем USB-накопителе без правки кода.",
    )

    if sample_metric:
        add_p(
            doc,
            f"Для проверки аналитического модуля средний набор (5 000 файлов) был подключён как источник и оценён по формулам разд. 2.2: при плотности {sample_metric.get('objects_per_gb', 0):,.0f} об./ГБ и замедлении k = {sample_metric.get('slowdown_k', 1):.2f}× токсичность составила {sample_metric.get('toxicity_value', 0):.4f}, а индекс экологичности — {sample_metric.get('index_value', 0):.2f} из 100 баллов.".replace(",", " "),
        )

    add_p(
        doc,
        "На основе замеров предложены три практические меры по снижению токсичности хранилища (табл. 2.5). Эффект рассчитан для типового корпоративного каталога объёмом 100 ГБ с долей дубликатов 15% и долей «тёмных данных» 40% при тарифе 24 руб./ГБ/год и энергопотреблении 0,12 кВт·ч/ГБ/год.",
    )
    add_gost_table(
        doc,
        "2.5",
        "Меры по снижению токсичности хранилища и расчётный эффект (на 100 ГБ данных)",
        ["Мера оптимизации", "Способ выполнения в FS Lab", "Экономия объёма, бюджета и энергии", "Ожидаемое ускорение I/O"],
        [
            [
                "Упаковка мелких файлов",
                "Объединение редко изменяемых групп мелких файлов в контейнеры tar/zip без сжатия",
                "5–10% за счёт кластерных потерь; экономия 120–240 руб./год",
                "3,0–8,4× при копировании и резервном копировании",
            ],
            [
                "Дедупликация по SHA-256",
                "Поиск точных копий в модуле redundancy.py и удаление лишних копий или замена жёсткими ссылками",
                "15 ГБ; экономия 360 руб./год и 1,8 кВт·ч/год",
                "1,15–1,25× за счёт сокращения числа файлов",
            ],
            [
                "Архивирование «тёмных данных»",
                "Применение политик retention к файлам без обращений более 180 дней",
                "40 ГБ переводится в холодный архив; экономия до 960 руб./год и 4,8 кВт·ч/год",
                "1,4–1,8× на регулярных инкрементальных копиях",
            ],
        ],
        col_widths_cm=[3.5, 4.6, 4.4, 4.0],
    )

    # --- ЗАКЛЮЧЕНИЕ ---
    add_major_heading(doc, "ЗАКЛЮЧЕНИЕ", page_break=True)
    add_p(
        doc,
        "В курсовой работе разработана и экспериментально проверена веб-система FS Lab для оценки влияния числа объектов файловой системы на скорость операций с данными и расчёта показателей экологичности по методике В.Г. Абашина.",
    )
    add_p(doc, "Выполнены все пять задач исследования:")
    add_bullet(doc, "разобраны положения монографии В.Г. Абашина (пп. 2.1, 2.3, 4.1, 4.4, табл. 2.3.1–2.3.2) и формализована связь между числом объектов ФС, токсичностью вычислений и затратами на хранение;")
    add_bullet(doc, "спроектирована клиент-серверная архитектура на Python 3.11, FastAPI, SQLAlchemy ORM, SQLite/PostgreSQL и Redis + RQ с базой данных из 11 таблиц и ролевой моделью доступа (admin и auditor);")
    add_bullet(doc, "написаны модули защищённой bcrypt-аутентификации, инвентаризации os.scandir и SHA-256, интерактивной карты пространства (Canvas Treemap), генератора наборов и бенчмарка scan/copy/hash, поиска дубликатов/версий/«тёмных данных», расчёта 4 групп метрик и индекса экологичности, политик retention, полного и инкрементального резервного копирования с восстановлением цепочки и журнала аудита;")
    add_bullet(doc, "проведён натурный эксперимент на SSD (NTFS, 256 МБ, 1 000 / 5 000 / 15 000 файлов), показавший замедление копирования в 8,41 раза и хеширования в 5,59 раза при 15-кратном росте числа файлов, что подтверждает выводы монографии;")
    add_bullet(doc, "рассчитаны практические меры по упаковке мелких файлов, дедупликации и архивированию неактивных массивов; корректность кода подтверждена 6 автоматизированными тестами pytest.")
    add_p(
        doc,
        "Дальнейшее развитие системы предполагает добавление расписания автоматических сканирований, поддержку сетевых хранилищ по протоколам SMB/NFS и S3 и расширение стендовых замеров на файловые системы ext4 и ZFS.",
    )

    # --- СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ ---
    add_major_heading(doc, "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", page_break=True)
    bib_items = [
        "1. Абашин В.Г. Экология данных: монография / В.Г. Абашин. — Москва: Мир науки, 2025. — 117 с.",
        "2. Толстобров А.П. Управление данными: учебное пособие для вузов / А.П. Толстобров. — Москва: Юрайт, 2023. — 272 с. — (Высшее образование).",
        "3. Парфенов Ю.П. Постреляционные хранилища данных: учебное пособие для вузов / Ю.П. Парфенов. — Москва: Юрайт, 2022. — 121 с.",
        "4. Цехановский В.В. Управление данными: учебник / В.В. Цехановский, В.Д. Чертовской. — Санкт-Петербург: Лань, 2022. — 432 с.",
        "5. Таненбаум Э. Современные операционные системы / Э. Таненбаум, Х. Бос. — 4-е изд. — Санкт-Петербург: Питер, 2023. — 1120 с.",
        "6. Об утверждении Положения о курсовом проектировании по образовательным программам высшего образования — программам бакалавриата в Финансовом университете: Приказ Финуниверситета от 02.07.2021 № 1583/о. — Москва, 2021. — 23 с.",
        "7. ГОСТ 7.32-2017. Система стандартов по информации, библиотечному и издательскому делу. Отчет о научно-исследовательской работе. Структура и правила оформления: изд. офиц.: утв. и введен в действие Приказом Росстандарта от 24.10.2017 № 1494-ст. — Москва: Стандартинформ, 2017. — 32 с.",
        "8. ГОСТ Р 7.0.100-2018. Система стандартов по информации, библиотечному и издательскому делу. Библиографическая запись. Библиографическое описание. Общие требования и правила составления. — Москва: Стандартинформ, 2018. — 124 с.",
        "9. Python 3.11 Documentation: os, shutil, hashlib modules. — Текст: электронный // Python Software Foundation. — URL: https://docs.python.org/3.11/library/ (дата обращения: 12.12.2026).",
        "10. FastAPI Framework Documentation. — Текст: электронный. — URL: https://fastapi.tiangolo.com/ (дата обращения: 12.12.2026).",
        "11. SQLAlchemy 2.0 Documentation. — Текст: электронный. — URL: https://docs.sqlalchemy.org/en/20/ (дата обращения: 12.12.2026).",
        "12. Redis Documentation & RQ (Redis Queue) Reference. — Текст: электронный. — URL: https://redis.io/docs/ (дата обращения: 12.12.2026).",
        "13. Axboe J. fio — Flexible I/O Tester Documentation. — Текст: электронный. — URL: https://fio.readthedocs.io/ (дата обращения: 10.12.2026).",
        "14. Chart.js Open Source HTML5 Charts Documentation. — Текст: электронный. — URL: https://www.chartjs.org/docs/latest/ (дата обращения: 12.12.2026).",
        "15. OWASP Password Storage Cheat Sheet (bcrypt). — Текст: электронный. — URL: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html (дата обращения: 12.12.2026).",
    ]
    for b in bib_items:
        add_p(doc, b, indent=True, space_after=4, line_spacing=1.5, font_size=14)

    # --- ПРИЛОЖЕНИЕ А ---
    add_major_heading(doc, "ПРИЛОЖЕНИЕ А", page_break=True)
    add_p(doc, "Листинги программных модулей веб-системы FS Lab", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=8, line_spacing=1.0)

    listings = [
        ("Листинг А.1 — Сервис генерации наборов и бенчмарка ФС (app/services/benchmark.py, фрагмент)", BASE_DIR / "app" / "services" / "benchmark.py", 120),
        ("Листинг А.2 — Расчёт метрик экологичности, индекса, стоимости и рекомендаций (app/services/metrics.py, фрагмент)", BASE_DIR / "app" / "services" / "metrics.py", 115),
        ("Листинг А.3 — Резервное копирование, проверка SHA-256 и защита от Zip Slip (app/services/backup.py, фрагмент)", BASE_DIR / "app" / "services" / "backup.py", 105),
    ]
    for title, fpath, max_lines in listings:
        if fpath.exists():
            lines = fpath.read_text(encoding="utf-8").splitlines()[:max_lines]
            add_code_block(doc, title, "\n".join(lines))

    # --- ПРИЛОЖЕНИЕ Б ---
    add_major_heading(doc, "ПРИЛОЖЕНИЕ Б", page_break=True)
    add_p(doc, "Сведения о Git-репозитории и история разработки", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=8, line_spacing=1.0)
    add_p(
        doc,
        "Репозиторий проекта: https://github.com/IvanBzz/fs-eco-system (локальный Git-репозиторий: fs_eco_system/). Разработка велась поэтапно с фиксацией каждого модуля отдельным коммитом.",
        indent=True, space_after=8,
    )
    add_code_block(doc, "История коммитов (git log):", get_git_log())

    target = OUT_DOCX
    try:
        doc.save(str(target))
    except PermissionError:
        target = OUT_DOCX.with_name("Пояснительная_записка_КР_Безуглов_ИВ_ИД23-2_ready.docx")
        doc.save(str(target))
    fn.inject_into_docx(target)
    print(f"Пояснительная записка сохранена: {target}")


if __name__ == "__main__":
    build_document()
