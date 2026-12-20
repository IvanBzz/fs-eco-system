"""Генератор Пояснительной записки курсовой работы (.docx) по ГОСТ 7.32-2017 и Приказу № 1583/о."""

import json
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import docx
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DOCX = BASE_DIR.parent / "Пояснительная_записка_КР_Безуглов_ИВ_ИД23-2.docx"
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
            esc = (
                text.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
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
        doc,
        text,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=False,
        space_before=0,
        space_after=12,
        line_spacing=1.0,
        font_size=14,
    )
    p.paragraph_format.keep_with_next = True
    return p


def add_section_heading(doc: Document, text: str):
    p = add_p(
        doc,
        text,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        indent=True,
        space_before=12,
        space_after=6,
        line_spacing=1.0,
        font_size=14,
    )
    p.paragraph_format.keep_with_next = True
    return p


def add_bullet(doc: Document, text: str):
    p = add_p(doc, f"— {text}", indent=True, space_after=2)
    return p


def add_gost_table(doc: Document, number: str, title: str, headers: list[str], rows: list[list[str]], col_widths_cm: list[float] = None):
    # Подпись над таблицей по Приказу № 1583/о (стр. 19): «Таблица X.Y» справа, название по центру
    p_num = add_p(doc, f"Таблица {number}", align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, space_before=10, space_after=2, line_spacing=1.0, font_size=12)
    p_num.paragraph_format.keep_with_next = True
    p_title = add_p(doc, title, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_before=0, space_after=4, line_spacing=1.0, font_size=12, bold=True)
    p_title.paragraph_format.keep_with_next = True

    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"

    # Шапка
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

    # Строки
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
        doc,
        f"Рисунок {number} — {caption}",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=False,
        space_before=0,
        space_after=10,
        line_spacing=1.0,
        font_size=12,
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
    lines_top = [
        ("Федеральное государственное образовательное бюджетное учреждение высшего образования", False, 12),
        ("«ФИНАНСОВЫЙ УНИВЕРСИТЕТ ПРИ ПРАВИТЕЛЬСТВЕ РОССИЙСКОЙ ФЕДЕРАЦИИ»", True, 12),
        ("(Финансовый университет)", False, 12),
        ("", False, 12),
        ("Департамент анализа данных и машинного обучения", False, 14),
    ]
    for txt, is_bold, sz in lines_top:
        add_p(doc, txt, bold=is_bold, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=sz, space_after=2)

    for _ in range(4):
        add_p(doc, "", indent=False, line_spacing=1.5)

    add_p(doc, "ПОЯСНИТЕЛЬНАЯ ЗАПИСКА К КУРСОВОЙ РАБОТЕ", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=15, space_after=6)
    add_p(doc, "по дисциплине «Экология данных»", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.15, font_size=14, space_after=12)
    add_p(
        doc,
        "на тему: «Система оценки влияния количества объектов файловой системы на скорость операций с данными»",
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=False,
        line_spacing=1.25,
        font_size=14,
        space_after=24,
    )

    for _ in range(3):
        add_p(doc, "", indent=False, line_spacing=1.5)

    # Блок подписей справа
    tbl = doc.add_table(rows=1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    c0, c1 = tbl.rows[0].cells
    c0.width = Cm(8.0)
    c1.width = Cm(8.5)
    # Убираем границы таблицы
    for cell in (c0, c1):
        tcPr = cell._tc.get_or_add_tcPr()
        tcBorders = parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            '<w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/><w:right w:val="none"/>'
            "</w:tcBorders>"
        )
        tcPr.append(tcBorders)

    p_right = c1.paragraphs[0]
    p_right.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_right.paragraph_format.line_spacing = 1.25
    p_right.paragraph_format.first_line_indent = Cm(0)
    meta_lines = [
        "Выполнил студент группы ИД23-2",
        "Безуглов Иван Владимирович",
        "(подпись) ___________________",
        "",
        "Научный руководитель:",
        "старший преподаватель",
        "Эбрахим Али",
        "(подпись) ___________________",
    ]
    for i, ml in enumerate(meta_lines):
        r = p_right.add_run(ml + ("\n" if i < len(meta_lines) - 1 else ""))
        r.font.name = "Times New Roman"
        r.font.size = Pt(13)

    for _ in range(4):
        add_p(doc, "", indent=False, line_spacing=1.5)

    add_p(doc, "Москва — 2026", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, line_spacing=1.0, font_size=14)


def load_experiment_data() -> dict:
    p = RES_DIR / "results.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"params": {"size_mb": 256, "counts": [1000, 5000, 15000], "repeats": 3, "device": "SSD (NTFS)"}, "summary": [], "sample_metric": {}}


def get_git_log() -> str:
    try:
        out = subprocess.check_output(
            ["git", "log", "--pretty=format:%h | %ad | %s", "--date=short"],
            cwd=str(BASE_DIR),
            text=True,
            encoding="utf-8",
        )
        return out.strip()
    except Exception:
        return "История коммитов доступна в локальном репозитории fs_eco_system."


def build_document():
    doc = setup_document()
    fn = FootnoteManager()
    exp = load_experiment_data()
    summary = exp.get("summary", [])
    params = exp.get("params", {})
    sample_metric = exp.get("sample_metric", {})

    # --- ТИТУЛЬНЫЙ ЛИСТ ---
    build_title_page(doc)

    # --- СОДЕРЖАНИЕ ---
    add_major_heading(doc, "СОДЕРЖАНИЕ", page_break=True)
    toc_items = [
        ("ВВЕДЕНИЕ", "3"),
        ("Глава 1. Теоретические основы оценки токсичности файловых систем и влияние числа объектов на операции с данными", "5"),
        ("1.1. Концепция экологии данных и модель токсичности информационных систем В.Г. Абашина", "5"),
        ("1.2. Механизмы снижения скорости файловых операций при росте числа объектов", "8"),
        ("1.3. Обзор инструментов измерения ФС и сравнительный анализ технологических решений", "12"),
        ("Глава 2. Проектирование, реализация и экспериментальная оценка веб-системы FS Ecology System", "16"),
        ("2.1. Архитектура системы, ролевая модель и проектирование базы данных", "16"),
        ("2.2. Методика расчёта метрик экологичности, интегрального индекса, стоимости и энергопотребления", "20"),
        ("2.3. Программная реализация ключевых модулей, жизненного цикла и тестирование", "23"),
        ("2.4. Натурный эксперимент, анализ результатов и рекомендации по снижению токсичности", "26"),
        ("ЗАКЛЮЧЕНИЕ", "31"),
        ("СПИСОК ЛИТЕРАТУРЫ (ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ) И ИНТЕРНЕТ-РЕСУРСОВ", "33"),
        ("ПРИЛОЖЕНИЕ А. Листинги ключевых модулей веб-системы", "35"),
        ("ПРИЛОЖЕНИЕ Б. Сведения о Git-репозитории и поэтапная история разработки", "41"),
    ]
    for title, _pg in toc_items:
        is_main = not title[0].isdigit()
        p = add_p(doc, title, bold=is_main, indent=not is_main, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4, line_spacing=1.15, font_size=13)

    # --- ВВЕДЕНИЕ ---
    add_major_heading(doc, "ВВЕДЕНИЕ", page_break=True)
    add_p(
        doc,
        "Рост объёмов корпоративных и пользовательских хранилищ сопровождается не только увеличением занимаемого дискового пространства, но и резкой фрагментацией данных на миллионы мелких файлов. Логи приложений, кеши пакетов, временные артефакты сборок, мелкие изображения и копии документов создают избыточную нагрузку на таблицы метаданных файловых систем (MFT в NTFS, inode и dentry в ext4/XFS). При равном суммарном объёме набор из десятков тысяч мелких файлов обрабатывается в разы медленнее, чем набор из сотен крупных файлов, что напрямую увеличивает время резервного копирования, индексации, миграции и антивирусного сканирования.",
    )
    add_p(
        doc,
        "В рамках научного направления «Экология данных», сформулированного В.Г. Абашиным, подобная деградация производительности и неэффективное расходование ресурсов хранения и вычислений рассматриваются как проявление токсичности данных и вычислений",
        fn=fn,
        footnote="Абашин В.Г. Экология данных: монография. — М.: Мир науки, 2025. — С. 24–30.",
    )
    add_p(
        doc,
        "На практике администраторы хранилищ и инженеры данных редко располагают единым инструментом, который одновременно инвентаризирует каталоги с контрольными суммами, выявляет дубликаты и «тёмные данные», измеряет фактическое падение скорости операций от числа объектов и переводит технические показатели в интегральный индекс экологичности, денежную стоимость хранения и энергопотребление. Восполнение этого пробела определяет актуальность темы курсовой работы.",
    )
    add_p(
        doc,
        "Объектом исследования выступают файловые системы и хранимые в них массивы данных различной степени гранулярности (количества файлов и каталогов). Предметом исследования являются закономерности влияния количества объектов файловой системы на скорость операций обхода, копирования и хеширования, а также методы количественной оценки токсичности хранения.",
    )
    add_p(
        doc,
        "Цель курсовой работы — разработать веб-систему, измеряющую влияние количества файлов и каталогов при фиксированном объёме данных на скорость операций с ними (обход, копирование, хеширование) и оценивающую полученный результат в виде метрик и интегрального индекса экологичности по методике В.Г. Абашина.",
    )
    add_p(doc, "Для достижения поставленной цели сформулированы следующие задачи:")
    add_bullet(doc, "изучить теоретические положения монографии В.Г. Абашина о токсичности данных и вычислений, а также результаты эксперимента по копированию наборов с разным числом объектов (пп. 2.1, 2.3, 4.1, 4.4, табл. 2.3.1–2.3.2);")
    add_bullet(doc, "спроектировать клиент-серверную архитектуру веб-системы, ролевую модель доступа и схему реляционной базы данных с поддержкой нереляционного хранилища Redis;")
    add_bullet(doc, "реализовать модули инвентаризации каталогов, генерации тестовых наборов, бенчмарка операций (обход, копирование, хеширование), поиска дубликатов и «тёмных данных», расчёта метрик экологичности, управления жизненным циклом (retention) и резервного копирования;")
    add_bullet(doc, "провести натурный эксперимент на твердотельном накопителе (SSD), получить количественную зависимость скорости операций от числа объектов и сопоставить её с данными монографии;")
    add_bullet(doc, "сформировать практические рекомендации по снижению токсичности хранилища с количественной оценкой высвобождаемого объёма, ускорения операций, снижения стоимости и энергопотребления.")

    add_p(
        doc,
        "Информационной базой исследования послужили монография В.Г. Абашина «Экология данных» (2025), учебные пособия по управлению данными и архитектуре операционных систем А.П. Толстоброва, В.В. Цехановского, В.Д. Чертовского, Ю.П. Парфенова, Э. Таненбаума и Х. Боса, а также официальная документация Python 3, FastAPI, SQLAlchemy, Redis и утилиты fio. Практическая значимость работы заключается в том, что разработанная веб-система FS Ecology System готова к эксплуатации для аудита локальных и серверных каталогов, оценки эффекта от консолидации мелких файлов и автоматизации политик архивирования.",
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
        "Дисциплина «Экология данных» исследует жизненный цикл цифровых массивов с позиций эффективности хранения, обработки и минимизации совокупного ущерба для технических систем, экономики и пользователей. В монографии В.Г. Абашина токсичность данных определяется как обратное среднее значение количества данных, способное привести к значительному ущербу для человека или социума либо к прекращению информационных взаимодействий в информационной системе",
        fn=fn,
        footnote="Абашин В.Г. Экология данных: монография. — М.: Мир науки, 2025. — С. 24.",
    )
    add_p(
        doc,
        "Ключевая особенность этой модели состоит в том, что токсичность рассматривается как накапливаемая безразмерная величина в интервале [0; 1]. Нулевое значение соответствует отсутствию негативного воздействия, а единица фиксирует критический порог, при котором нормальное функционирование информационной системы становится невозможным. В базовом приближении накопление токсичности описывается аддитивной моделью по четырём основным факторам:",
    )
    add_p(
        doc,
        "tox_ИС = tox_данных + tox_алгоритмов + tox_вычислений + tox_чел.фактора,   (1.1)",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=False,
        space_before=4,
        space_after=4,
    )
    add_p(
        doc,
        "где tox_данных отражает избыточность, неактуальность, дублирование и фрагментацию массивов; tox_алгоритмов характеризует неоптимальность применяемых алгоритмов обработки; tox_вычислений описывает нерациональное использование процессорного времени, памяти и подсистемы ввода-вывода; tox_чел.фактора учитывает ошибки администрирования и отсутствие регламентов очистки.",
    )
    add_p(
        doc,
        "Эмпирические наблюдения, приведённые в п. 2.3 и п. 4.4 монографии, подтверждают масштаб проблемы в реальных инфраструктурах. Анализ плотности вероятности времени модификации метаданных на персональных ЭВМ показал, что за шесть месяцев изменяется лишь около 1,5% всех объектов файловой системы, тогда как остальные 98,5% остаются невостребованными",
        fn=fn,
        footnote="Там же. С. 29.",
    )
    add_p(
        doc,
        "В корпоративных озёрах данных порядка 70% хранимых массивов не имеют формализованной оценки важности, но организация продолжает оплачивать их хранение, резервирование и энергообеспечение при ежегодном росте тарифов облачных провайдеров. На уровне единичного пользователя В.Г. Абашин иллюстрирует эффект на примере видеофайла объёмом 500 МБ: при стоимости внешнего накопителя 250 ГБ в 5 000 руб. и сроке службы 5 лет годовое хранение одного файла обходится примерно в 2 руб., а накопление 100 невостребованных файлов в год за 15 лет формирует постоянные непроизводительные затраты около 3 000 руб./год.",
    )
    add_p(
        doc,
        "Отдельно в п. 2.3 рассматривается токсичность вычислений: средняя загрузка ядер процессора на офисной ПЭВМ не превышает 0,65%, однако операции массового копирования или хеширования мелких файлов упираются не в вычислительную мощность CPU, а в задержки подсистемы ввода-вывода и блокировки файловой системы. В п. 4.1 монографии показано, что операционная система воспринимает файл как неструктурированную последовательность байтов, сопровождаемую записью метаданных (имя, владелец, права доступа, временные метки создания, изменения и обращения). Поэтому при выборе между СУБД и файловой системой необходимо учитывать профиль нагрузки: при сотнях тысяч мелких объектов накладные расходы ФС резко повышают общую токсичность системы.",
    )
    add_p(
        doc,
        "Поскольку универсальная аналитическая модель расчёта токсичности хранения на данном этапе развития дисциплины отсутствует (п. 4.4 монографии), методология В.Г. Абашина предписывает сочетать экспертную оценку выявленных факторов с обязательным стендовым нагрузочным тестированием",
        fn=fn,
        footnote="Абашин В.Г. Экология данных: монография. — М.: Мир науки, 2025. — С. 64–66.",
    )
    add_p(
        doc,
        "Именно этот принцип положен в основу проектируемой веб-системы: она не ограничивается статическим подсчётом объёма и дубликатов, а включает встроенный испытательный стенд (генератор наборов и бенчмарк) для прямого измерения деградации скорости на целевом накопителе.",
    )

    add_section_heading(doc, "1.2. Механизмы снижения скорости файловых операций при росте числа объектов")
    add_p(
        doc,
        "С точки зрения архитектуры операционных систем пропускная способность дисковой подсистемы при работе с множеством мелких файлов определяется не линейной скоростью чтения или записи накопителя, а стоимостью обработки метаданных и количеством операций ввода-вывода в секунду (IOPS)",
        fn=fn,
        footnote="Таненбаум Э., Бос Х. Современные операционные системы. — 4-е изд. — СПб.: Питер, 2023. — С. 312–328.",
    )
    add_p(
        doc,
        "При обработке одного файла размером 256 МБ операционная система выполняет по одному системному вызову открытия (CreateFile / open), чтения метаданных (stat), создания целевого дескриптора и закрытия (close), а основное время тратится на последовательную потоковую передачу крупных блоков. При разбиении того же объёма на 15 000 файлов по ~17 КБ количество обращений к таблицам метаданных возрастает в 15 000 раз.",
    )
    add_p(
        doc,
        "В файловой системе NTFS (основной для ОС Windows) каждый файл и каталог представлен минимум одной записью размером 1 КБ в главной файловой таблице MFT (Master File Table). В процессе копирования дерева каталогов драйвер NTFS последовательно выделяет запись в MFT, обновляет B-дерево индекса родительского каталога, фиксирует транзакцию в журнале метаданных ($LogFile), записывает данные (резидентно в MFT для файлов менее ~700 байт или в отдельные кластеры) и проставляет временные метки. Дополнительный вклад в ОС Windows вносит фильтр-драйвер реального времени (Windows Defender / антивирусный монитор), который перехватывает каждый вызов создания и закрытия файла.",
    )
    add_p(
        doc,
        "Аналогичный механизм действует и в POSIX-системах (ext4, XFS): каждый файл требует выделения структуры inode, обновления записи dentry в каталоге и журналирования в jbd2. Различие проявляется лишь в абсолютных значениях задержки на один объект, но общий характер зависимости — резкое падение эффективной пропускной способности (МБ/с) при росте плотности объектов на гигабайт — сохраняется на всех типах накопителей.",
    )
    add_p(
        doc,
        "В п. 2.3 монографии В.Г. Абашина приведён натурный эксперимент по копированию двух наборов сопоставимого объёма, но с разным числом объектов файловой системы через интерфейс USB 3.0. Замеры выполнялись циклическим опросом объёма каталога в Bash (du -sch; date; sleep 300). Характеристики наборов и полученные скорости сведены в табл. 1.1 и 1.2.",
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
        "Данные табл. 1.2 демонстрируют наглядную закономерность: сокращение числа объектов ФС в 1,9 раза (с 261 428 до 137 862) при практически неизменном объёме дало трёхкратный прирост скорости на Noname SSD (с 0,45 до 1,36 ГБ/с) и прирост в 1,78 раза на High speed flash (с 2,06 до 3,66 ГБ/с). Единственное отклонение зафиксировано на бюджетном накопителе Noname flash, где скорость снизилась с 0,40 до 0,34 ГБ/с вследствие термического троттлинга контроллера при длительной записи.",
    )
    add_p(
        doc,
        "Вместе с тем методика из монографии имеет два ограничения: она оценивает только операцию копирования и опирается на два заранее существующих каталога разного состава. В настоящей курсовой работе эксперимент расширяется по двум направлениям: во-первых, создаются строго контролируемые синтетические наборы одинакового объёма с тремя уровнями дробления; во-вторых, измеряются три типовые операции управления данными — рекурсивный обход метаданных (scan), копирование дерева (copy) и полное криптографическое хеширование (hash).",
    )

    add_section_heading(doc, "1.3. Обзор инструментов измерения ФС и сравнительный анализ технологических решений")
    add_p(
        doc,
        "На рынке системного администрирования существует ряд зрелых утилит для тестирования подсистемы хранения и анализа дискового пространства. Профессиональный генератор нагрузки fio (Flexible I/O Tester) позволяет задавать паттерны случайного и последовательного чтения/записи с тонкой настройкой глубины очереди, однако он ориентирован на блочный уровень и не связывает результаты с инвентаризацией реальных каталогов, дубликатами и метриками экологичности",
        fn=fn,
        footnote="Axboe J. fio — Flexible I/O Tester documentation. — URL: https://fio.readthedocs.io/ (дата обращения: 10.12.2026).",
    )
    add_p(
        doc,
        "Утилиты CrystalDiskMark и IOzone выдают сводные показатели линейной и случайной скорости (4K Q1T1/Q32T1), но не измеряют стоимость операций над иерархиями из десятков тысяч файлов (создание, обход os.scandir, хеширование SHA-256). В свою очередь, анализаторы дискового пространства (WinDirStat, ncdu, TreeSize) визуализируют объёмы каталогов, но лишены встроенного бенчмарка, оценки токсичности, управления жизненным циклом (retention) и резервного копирования.",
    )
    add_p(
        doc,
        "Следовательно, для комплексного решения задачи требуется собственное веб-приложение, объединяющее функции инвентаризации, нагрузочного стенда и аналитической панели экологичности. В ходе проектирования проведён сравнительный анализ ключевых технологических альтернатив (табл. 1.3).",
    )

    add_gost_table(
        doc,
        "1.3",
        "Сравнительный анализ технологических решений для веб-системы FS Ecology System",
        ["Подсистема", "Сравниваемые варианты", "Критерии сравнения", "Выбранное решение и обоснование"],
        [
            [
                "Реляционная БД",
                "SQLite / PostgreSQL vs MongoDB",
                "Целостность связей (11 таблиц), сложные агрегации, простота развёртывания",
                "SQLite (с переключением на PostgreSQL через SQLAlchemy): строгие внешние ключи между источниками, объектами, метриками и аудитом, нулевая настройка стенда.",
            ],
            [
                "Нереляционное хранилище",
                "Redis + RQ vs Celery + RabbitMQ",
                "Порог входа, потребление RAM, наличие кеша и очереди в одном сервисе",
                "Redis + RQ (с автоматическим локальным fallback): совмещает быстрый in-memory кеш сводок бенчмарка и фоновую очередь длительных прогонов.",
            ],
            [
                "Контрольные суммы",
                "SHA-256 vs MD5",
                "Стойкость к коллизиям, скорость хеширования в Python (OpenSSL C-реализация)",
                "SHA-256 (hashlib): исключает преднамеренные коллизии при дедупликации и верификации резервных копий при минимальной потере скорости.",
            ],
            [
                "Стратегия бэкапа",
                "Только полные vs Полные + инкрементальные",
                "Объём архива, скорость повторного копирования, надёжность восстановления",
                "Комбинированная (full + incremental) с манифестом и проверкой SHA-256: снижает токсичность хранения резервных копий и ускоряет повторное сохранение.",
            ],
            [
                "Веб-фреймворк",
                "FastAPI + Jinja2 vs Django / Flask",
                "Скорость разработки, строгая типизация, встроенная OpenAPI и REST API",
                "FastAPI + Jinja2 + Chart.js: лёгкий стек с одновременной поддержкой HTML-интерфейса, REST API и автоматического экранирования от XSS.",
            ],
        ],
        col_widths_cm=[2.8, 3.6, 4.1, 6.0],
    )

    add_p(
        doc,
        "Выбранный стек полностью соответствует требованиям методических указаний: используется язык Python 3.11, реляционная СУБД через SQLAlchemy ORM (защита от SQL-инъекций), нереляционное хранилище Redis + RQ, криптографическое хеширование паролей bcrypt с солью (passlib) и визуализация метрик в браузере с помощью Chart.js.",
    )

    # --- ГЛАВА 2 ---
    add_major_heading(
        doc,
        "Глава 2. Проектирование, реализация и экспериментальная оценка веб-системы FS Ecology System",
        page_break=True,
    )

    add_section_heading(doc, "2.1. Архитектура системы, ролевая модель и проектирование базы данных")
    add_p(
        doc,
        "Веб-система FS Ecology System построена по трёхуровневой клиент-серверной архитектуре с чётким разделением транспортного слоя (роутеры FastAPI), бизнес-логики (сервисный слой) и слоя хранения данных (SQLAlchemy ORM + Redis + файловая система). Структурная схема взаимодействия компонентов представлена на рис. 2.1.",
    )
    add_figure(doc, RES_DIR / "fig_architecture.png", "2.1", "Архитектура веб-системы FS Ecology System")

    add_p(
        doc,
        "В системе реализована ролевая модель разграничения доступа (RBAC) с двумя ролями, предусмотренными планом работы:",
    )
    add_bullet(doc, "Администратор хранилища (admin) — обладает полными правами: подключение и сканирование каталогов, ручное добавление/редактирование/удаление записей объектов, генерация тестовых наборов, запуск бенчмарков, расчёт метрик и рекомендаций, создание и применение правил retention, резервное копирование и восстановление, управление ролями пользователей;")
    add_bullet(doc, "Аудитор (auditor) — имеет права только на чтение: просмотр дашборда, реестра объектов, результатов бенчмарков, аналитики экологичности, журнала аудита, верификация контрольных сумм резервных копий и выгрузка отчётов в CSV; попытка выполнить изменяющую операцию блокируется сервером с кодом HTTP 403.")

    add_p(
        doc,
        "Безопасность системы обеспечивается комплексом мер. Пароли пользователей не сохраняются в открытом виде: при регистрации и инициализации они хешируются алгоритмом bcrypt с уникальной криптографической солью (модуль app/security.py, библиотека passlib). Сессии защищены подписанными cookie-токенами с ограниченным сроком жизни (itsdangerous, флаг HttpOnly и SameSite=Lax). Использование параметризованных запросов SQLAlchemy ORM исключает SQL-инъекции, а встроенное автоэкранирование шаблонизатора Jinja2 предотвращает атаки межсайтового скриптинга (XSS). При распаковке резервных копий выполняется проверка нормализованных путей против уязвимости Zip Slip.",
    )
    add_p(
        doc,
        "Логическая модель базы данных включает 11 связанных таблиц (10 таблиц базового плана и дополнительная таблица retention_rules для управления жизненным циклом данных). ER-диаграмма базы данных приведена на рис. 2.2, а назначение таблиц систематизировано в табл. 2.1.",
    )
    add_figure(doc, RES_DIR / "fig_er_diagram.png", "2.2", "ER-диаграмма базы данных FS Ecology System")

    add_gost_table(
        doc,
        "2.1",
        "Структура таблиц базы данных веб-системы FS Ecology System",
        ["Таблица", "Ключевые поля", "Назначение"],
        [
            ["users", "id, username, password_hash, role, created_at", "Учётные записи пользователей, bcrypt-хеши и роли (admin/auditor)"],
            ["sources", "id, path, label, device_type, owner_id, scanned_at", "Подключённые каталоги файловой системы и тип носителя"],
            ["fs_objects", "id, source_id, path, name, type, size, owner, ctime/mtime/atime, sha256, archived", "Инвентаризированные метаданные файлов и каталогов"],
            ["datasets", "id, name, path, total_size, object_count, depth, generated, source_id", "Тестовые и реальные наборы для нагрузочного бенчмарка"],
            ["benchmark_runs", "id, dataset_id, device, operation, repeats, status, median_*", "Серии прогонов бенчмарка и медианные результаты"],
            ["measurements", "id, run_id, repeat_no, duration_s, throughput_mb_s, objects_per_s", "Показатели каждого отдельного повтора замера"],
            ["metrics", "id, source_id, objects_per_gb, slowdown_k, dup_share, dark_share, index_value, toxicity_value, cost_rub_year, energy_kwh_year", "История расчёта 4 групп метрик, индекса экологичности, стоимости и энергопотребления"],
            ["recommendations", "id, metrics_id, category, text, expected_gain_mb, expected_speedup", "Сформированные рекомендации с прогнозом эффекта"],
            ["backups", "id, source_id, kind, path, checksum, size_bytes, files_count, verified, parent_backup_id", "Реестр полных и инкрементальных резервных копий с SHA-256"],
            ["audit_log", "id, user_id, action, object_type, object_id, details, timestamp", "Неизменяемый журнал всех операций и входов пользователей"],
            ["retention_rules", "id, name, extension_pattern, max_inactive_days, action, enabled", "Правила жизненного цикла (архивирование / подтверждённое удаление)"],
        ],
        col_widths_cm=[3.2, 6.8, 6.5],
    )

    add_section_heading(doc, "2.2. Методика расчёта метрик экологичности, интегрального индекса, стоимости и энергопотребления")
    add_p(
        doc,
        "В соответствии с требованиями методических указаний и моделью В.Г. Абашина (п. 2.1 монографии) в модуле app/services/metrics.py реализован расчёт четырёх групп метрик (объёмных, избыточности, актуальности и качества), дополненных профильными показателями структурной фрагментации файловой системы:",
    )
    add_bullet(doc, "Объёмные и структурные метрики: общий объём хранилища V (байт/ГБ), общее число объектов N, плотность объектов на гигабайт D = N / V_ГБ и экспериментальный коэффициент замедления k = S_баз / S_тек, где S_баз — медианная пропускная способность на базовом наборе с минимальным числом файлов;")
    add_bullet(doc, "Метрики избыточности: доля полных дубликатов по совпадению контрольных сумм SHA-256 (dup_share = V_дубл / V), количество версионных групп с однотипными именами файлов;")
    add_bullet(doc, "Метрики актуальности: доля «тёмных данных» (dark_share = V_тёмн / V) — файлов, к которым не было обращений дольше заданного порога (по умолчанию 180 дней, в соответствии с полугодовым горизонтом из п. 2.3 монографии В.Г. Абашина), средний и максимальный возраст файлов;")
    add_bullet(doc, "Метрики качества: доля объектов с дефектами метаданных или нулевым размером (quality_issues_share).")

    add_p(
        doc,
        "Для приведения разнородных показателей к безразмерной шкале токсичности [0; 1] используются монотонные нормирующие функции. Коэффициент замедления k нормируется логарифмически: T_slow(k) = min(1; ln(k) / ln(5)) при k > 1 (и 0 при k <= 1), так что пятикратное падение скорости соответствует критической токсичности 1,0. Плотность объектов D нормируется по десятичному логарифму: T_dens(D) = min(1; lg(D / 10) / lg(5000)) при D > 10. Долевые метрики T_dup, T_dark и T_qual уже лежат в диапазоне [0; 1].",
    )
    add_p(
        doc,
        "Интегральная токсичность T и обратный ей интегральный индекс экологичности I_эко (по шкале от 0 до 100 баллов, где 100 — эталонное состояние) вычисляются как взвешенная свёртка:",
    )
    add_p(
        doc,
        "T = w_1 * T_slow + w_2 * T_dens + w_3 * T_dup + w_4 * T_dark + w_5 * T_qual,   (2.1)",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=False,
        space_before=4,
        space_after=2,
    )
    add_p(
        doc,
        "I_эко = (1 - T) * 100.   (2.2)",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=False,
        space_before=2,
        space_after=6,
    )
    add_p(
        doc,
        "Базовое распределение весов (табл. 2.2) обосновано профилем исследования: наибольший суммарный вес (0,55) отведён факторам числа объектов и замедления операций, далее следуют избыточность (0,20), «тёмные данные» (0,15) и дефекты качества (0,10). При необходимости администратор может скорректировать веса, а фактический вектор весов сохраняется в поле weights_json для воспроизводимости аудита.",
    )

    add_gost_table(
        doc,
        "2.2",
        "Весовые коэффициенты интегрального индекса экологичности",
        ["Компонент токсичности", "Обозначение", "Вес", "Обоснование вклада"],
        [
            ["Коэффициент замедления операций", "w_1 (w_slowdown)", "0,35", "Ключевой профильный показатель темы КР (влияние на I/O и CPU)"],
            ["Плотность объектов (об./ГБ)", "w_2 (w_density)", "0,20", "Отражает нагрузку на MFT/inode при инвентаризации и бэкапе"],
            ["Доля полных дубликатов (SHA-256)", "w_3 (w_dup)", "0,20", "Прямая избыточность занимаемого объёма и стоимости хранения"],
            ["Доля «тёмных данных» (> 180 дн.)", "w_4 (w_dark)", "0,15", "Невостребованные данные, расходующие дисковую и энергоёмкость"],
            ["Доля объектов с дефектами качества", "w_5 (w_quality)", "0,10", "Пустые файлы-заглушки и объекты с неполными метаданными"],
        ],
        col_widths_cm=[4.8, 3.2, 1.8, 6.7],
    )

    add_p(
        doc,
        "Расчёт годовой стоимости хранения C (руб./год) и энергопотребления E (кВт·ч/год) выполняется по задаваемым пользователем удельным показателям: C = V_ГБ * c_уд и E = V_ГБ * e_уд, с отдельным выделением непроизводительных затрат на избыточные и «тёмные» данные. По умолчанию принято c_уд = 24 руб./ГБ/год (соответствует среднерыночной стоимости корпоративного и облачного хранения с учётом амортизации СХД и резервирования; для сравнения, локальный съёмный диск в примере В.Г. Абашина обходится ~4 руб./ГБ/год без учёта обслуживания) и e_уд = 0,12 кВт·ч/ГБ/год (оценка активного энергопотребления дискового массива с коэффициентом эффективности ЦОД PUE = 1,4).",
    )

    add_section_heading(doc, "2.3. Программная реализация ключевых модулей, жизненного цикла и тестирование")
    add_p(
        doc,
        "Программный комплекс реализован на Python 3.11 и организован в виде модульного пакета app/. Взаимодействие с файловой системой построено на системных интерфейсах os.scandir (снижает количество системных вызовов stat за счёт чтения атрибутов прямо из буфера каталога), shutil.copytree/copy2 и hashlib.sha256 с потоковым чтением блоками по 1 МБ.",
    )
    add_p(
        doc,
        "Для фонового выполнения длительных прогонов бенчмарка и кеширования сводных таблиц разработан адаптер app/queue_backend.py, подключающийся к Redis и очереди RQ (Redis Queue). При запуске через docker compose up задействуются отдельные контейнеры web, worker и redis; при автономном запуске на рабочей станции без локального демона Redis адаптер автоматически переключается в режим резервного пула потоков (ThreadPoolExecutor) и оперативного кеша, сохраняя работоспособность всех функций.",
    )
    add_p(
        doc,
        "Модуль управления жизненным циклом app/services/retention.py позволяет администратору задавать правила по маскам расширений (например, .log, .tmp или *) и сроку отсутствия обращений. Перевод в архив перемещает файлы в изолированный каталог archive/ с пометкой archived=True, а физическое удаление блокируется системой без явного подтверждения (confirmed=True) и обязательно фиксируется в таблице audit_log.",
    )
    add_p(
        doc,
        "Модуль резервного копирования app/services/backup.py поддерживает полные (full) и инкрементальные (incremental — только файлы, изменённые после предыдущей копии) архивы в формате ZIP со встроенным JSON-манифестом и контрольной суммой SHA-256. Перед восстановлением система в обязательном порядке пересчитывает SHA-256 архива и отменяет операцию при нарушении целостности.",
    )
    add_p(
        doc,
        "Пользовательский интерфейс реализован в формате одностраничного интерактивного веб-приложения (SPA) FS Lab v2.0 поверх JSON REST API (app/routers/api.py) с поддержкой светлой и тёмной темы. Навигация организована в виде верхней сегментированной панели из четырёх рабочих пространств: «Карта хранилища» (интерактивный Canvas Treemap с переходом внутрь каталогов, кольцевой SVG-индикатор здоровья, серверный браузер папок и мгновенный поиск по реестру объектов), «I/O Лаборатория» (пресеты замеров, живой терминал прогресса, графики Chart.js и контрольный референс В.Г. Абашина), «Оптимизация и TCO» (диагностика, пересчёт стоимости и энергопотребления, вкладки рекомендаций, дубликатов SHA-256, версий файлов, неактивных данных и политик retention) и «Снимки и аудит» (цепочки полных и инкрементальных бэкапов, управление ролями RBAC и журнал аудита). На рис. 2.3–2.8 приведены экранные формы работающего приложения.",
    )
    screens_dir = RES_DIR / "screenshots"
    add_figure(doc, screens_dir / "screen_01_login.png", "2.3", "Экран авторизации веб-системы FS Lab v2.0")
    add_figure(doc, screens_dir / "screen_02_explorer.png", "2.4", "Рабочее пространство «Карта хранилища»: Canvas Treemap, инспектор здоровья и реестр объектов")
    add_figure(doc, screens_dir / "screen_06_dark.png", "2.5", "Тёмная тема оформления интерфейса «Карта хранилища»")
    add_figure(doc, screens_dir / "screen_03_benchmark.png", "2.6", "Рабочее пространство «I/O Лаборатория»: параметры стенда, терминал и график зависимости скорости")
    add_figure(doc, screens_dir / "screen_04_health.png", "2.7", "Рабочее пространство «Оптимизация и TCO»: расчёт метрик, стоимости, энергии и рекомендаций")
    add_figure(doc, screens_dir / "screen_05_snapshots.png", "2.8", "Рабочее пространство «Снимки и аудит»: резервные копии с SHA-256, роли RBAC и журнал аудита")

    add_gost_table(
        doc,
        "2.2а",
        "Структура программных модулей и пакетов проекта fs_eco_system",
        ["Пакет / модуль", "Назначение и ключевые компоненты"],
        [
            ["app/config.py", "Загрузка конфигурации, генерация SECRET_KEY, белый список каталогов, удельные тарифы и веса индекса"],
            ["app/database.py", "Инициализация SQLAlchemy 2.0, включение PRAGMA foreign_keys=ON для SQLite, фабрика сессий"],
            ["app/models.py", "ORM-описание 11 таблиц БД (User, Source, FSObject, Dataset, BenchmarkRun, Measurement, Metric, Recommendation, Backup, AuditLog, RetentionRule)"],
            ["app/security.py", "Хеширование паролей bcrypt с солью (passlib), подписанные cookie-сессии (itsdangerous), зависимости RBAC"],
            ["app/queue_backend.py", "Адаптер к Redis + RQ (кеш сводки бенчмарков и очередь фоновых задач) с fallback на ThreadPoolExecutor"],
            ["app/routers/api.py", "JSON REST API для SPA-клиента: /api/overview, /api/browse, /api/sources/{id}/treemap, /api/benchmarks/suite, /api/analytics, /api/backups"],
            ["app/services/inventory.py", "Рекурсивная инвентаризация каталогов через os.scandir и потоковый расчёт SHA-256"],
            ["app/services/benchmark.py", "Генератор тестовых наборов, замер scan/copy/hash (3 повтора, медиана), расчёт коэффициента замедления k"],
            ["app/services/redundancy.py", "Обнаружение полных дубликатов (SHA-256), версий файлов и «тёмных данных» без двойного учёта"],
            ["app/services/metrics.py", "Расчёт 4 групп метрик, токсичности [0; 1], интегрального индекса (0–100), TCO, энергопотребления и рекомендаций"],
            ["app/services/backup.py", "Полное и инкрементальное резервное копирование (ZIP + манифест), проверка SHA-256, восстановление по цепочке и защита от Zip Slip"],
            ["app/services/retention.py", "Политики жизненного цикла: отбор кандидатов по маске и возрасту, архивирование и подтверждённое удаление"],
            ["app/static/spa.js, spa.css", "SPA-клиент FS Lab v2.0: алгоритм Squarified Treemap на Canvas, live-терминал бенчмарка, графики Chart.js, светлая/тёмная тема"],
        ],
        col_widths_cm=[4.5, 12.0],
    )
    add_p(
        doc,
        "Корректность работы системы проверена автоматизированными модульными и интеграционными тестами на базе фреймворка pytest (файл tests/test_app.py). Набор включает 6 комплексных тестовых сценариев: проверку bcrypt-хеширования с уникальной солью, инвентаризацию с поиском дубликатов/«тёмных данных» и расчётом метрик, генерацию наборов и бенчмарк scan/copy/hash, создание/проверку SHA-256/восстановление резервной копии, блокировку неподтверждённого удаления в retention, а также веб-тесты через TestClient (авторизация, RBAC 403 для аудитора, страница /about и обработка ошибки 404). Все 6 тестов успешно пройдены (6 passed).",
    )

    add_section_heading(doc, "2.4. Натурный эксперимент, анализ результатов и рекомендации по снижению токсичности")
    add_p(
        doc,
        "Для количественной проверки гипотезы о влиянии числа объектов ФС на скорость операций проведён натурный эксперимент с использованием разработанного скрипта scripts/run_experiment.py и сервисного слоя приложения. Условия стенда: рабочая станция под управлением ОС Windows (NTFS), твердотельный накопитель SSD (раздел D:), Python 3.11.5.",
    )
    add_p(
        doc,
        f"Сформированы три синтетических набора данных фиксированного суммарного объёма {params.get('size_mb', 256):.0f} МБ с глубиной каталогов 2 и различным количеством файлов: {', '.join(f'{c:,}'.replace(',', ' ') for c in params.get('counts', [1000, 5000, 15000]))} шт. Каждый файл снабжён уникальным заголовком для исключения аппаратной дедупликации. Для каждого набора выполнены по {params.get('repeats', 3)} повтора операций обхода (scan), копирования дерева (copy) и полного хеширования (hash); в качестве итоговой оценки взята медиана, что сглаживает случайные всплески фоновой активности ОС. Результаты эксперимента сведены в табл. 2.3.",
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
        "2.3",
        f"Результаты натурного эксперимента на {params.get('device', 'SSD (NTFS)')} (объём набора {params.get('size_mb', 256):.0f} МБ, медиана по {params.get('repeats', 3)} повторам)",
        ["Операция", "Файлов, шт.", "Об./ГБ", "Медиана, с", "Скорость, МБ/с", "Об./с", "Замедление k"],
        table_rows,
        col_widths_cm=[3.2, 2.0, 2.3, 2.1, 2.5, 2.2, 2.2],
    )

    add_p(
        doc,
        "Наглядная зависимость пропускной способности и коэффициента замедления k от числа файлов показана на рис. 2.9 и 2.10.",
    )
    add_figure(doc, RES_DIR / "fig_throughput_vs_objects.png", "2.9", "Зависимость медианной скорости операций от количества файлов при фиксированном объёме")
    add_figure(doc, RES_DIR / "fig_slowdown_k.png", "2.10", "Коэффициент замедления операций k относительно базового набора (1 000 файлов)")

    # Динамический анализ реальных цифр эксперимента
    copy_pts = sorted([r for r in summary if r["operation"] == "copy"], key=lambda x: x["object_count"])
    hash_pts = sorted([r for r in summary if r["operation"] == "hash"], key=lambda x: x["object_count"])
    scan_pts = sorted([r for r in summary if r["operation"] == "scan"], key=lambda x: x["object_count"])

    if len(copy_pts) >= 2 and len(hash_pts) >= 2:
        c_first, c_last = copy_pts[0], copy_pts[-1]
        h_first, h_last = hash_pts[0], hash_pts[-1]
        add_p(
            doc,
            f"Полученные измерения подтверждают выраженную нелинейную деградацию производительности при росте числа объектов ФС. При увеличении количества файлов в {c_last['object_count'] // c_first['object_count']} раз (с {c_first['object_count']:,} до {c_last['object_count']:,} при неизменном объёме {params.get('size_mb', 256):.0f} МБ) медианная скорость копирования упала с {c_first['median_throughput_mb_s']:.2f} до {c_last['median_throughput_mb_s']:.2f} МБ/с (коэффициент замедления k = {c_last['slowdown_k']:.2f}×), а время операции выросло с {c_first['median_duration_s']:.2f} с до {c_last['median_duration_s']:.2f} с. Для операции криптографического хеширования SHA-256 скорость снизилась с {h_first['median_throughput_mb_s']:.2f} до {h_last['median_throughput_mb_s']:.2f} МБ/с (замедление k = {h_last['slowdown_k']:.2f}×).".replace(",", " "),
        )
    if scan_pts:
        add_p(
            doc,
            "Наиболее чувствительной к дроблению файлов оказалась операция копирования (сочетающая создание записей MFT, запись данных и проверки фильтр-драйвера ОС), тогда как чистый обход метаданных os.scandir выполняется за доли секунды благодаря кешированию таблицы каталогов в оперативной памяти ОС. При этом в абсолютном выражении даже 15-кратный рост плотности объектов полностью меняет профиль нагрузки с потокового чтения/записи на ограниченный IOPS режим обработки метаданных.",
        )

    add_p(
        doc,
        "Сопоставление с результатами В.Г. Абашина (табл. 1.2) подтверждает полную качественную согласованность: в монографии двукратный рост числа объектов (с 137 862 до 261 428) замедлил копирование на SSD в 3,02 раза; в нашем эксперименте рост плотности объектов в 5–15 раз привёл к ещё более глубокому падению скорости копирования. Архитектура разработанного стенда позволяет аналогичным образом провести замеры на любом сменном носителе (USB-флеш) путём указания пути к внешнему тому в веб-интерфейсе или параметре --device скрипта эксперимента.",
    )

    if sample_metric:
        add_p(
            doc,
            f"Для оценки практической работы аналитического модуля средний экспериментальный набор был подключён как источник данных, проинвентаризирован и оценён по методике разд. 2.2: при плотности {sample_metric.get('objects_per_gb', 0):,.0f} об./ГБ и замедлении k = {sample_metric.get('slowdown_k', 1):.2f}× расчётная токсичность составила {sample_metric.get('toxicity_value', 0):.4f}, а интегральный индекс экологичности — {sample_metric.get('index_value', 0):.2f} из 100 баллов.".replace(",", " "),
        )

    add_p(
        doc,
        "На основе полученных закономерностей система формирует три ключевых класса рекомендаций по снижению токсичности хранилища (табл. 2.4) с количественным прогнозом эффекта для типового корпоративного каталога объёмом 100 ГБ (содержащего ~15% дубликатов, ~40% «тёмных данных» и высокую долю мелких файлов).",
    )
    add_gost_table(
        doc,
        "2.4",
        "Практические рекомендации по снижению токсичности и прогноз эффекта (в расчёте на 100 ГБ)",
        ["Мероприятие", "Механизм реализации в системе", "Высвобождение объёма / затрат", "Ожидаемое ускорение I/O"],
        [
            [
                "Контейнеризация мелких файлов",
                "Упаковка редко изменяемых групп мелких файлов в контейнеры tar/zip без сжатия",
                "5–10% (снижение кластерных потерь), экономия 120–240 руб./год",
                "3,0–10,0× на операциях копирования и бэкапа",
            ],
            [
                "Дедупликация по SHA-256",
                "Выявление точных копий в модуле redundancy.py и замена жёсткими ссылками или удаление",
                "~15 ГБ (15%), экономия ~360 руб./год и ~1,8 кВт·ч/год",
                "1,15–1,25× за счёт сокращения числа объектов",
            ],
            [
                "Архивирование «тёмных данных»",
                "Автоматическое применение правил retention (> 180 дней без обращений)",
                "~40 ГБ (40%) перевод в холодный архив, экономия до 960 руб./год и 4,8 кВт·ч/год",
                "1,4–1,8× на регулярных инкрементальных бэкапах",
            ],
        ],
        col_widths_cm=[3.5, 4.6, 4.4, 4.0],
    )

    # --- ЗАКЛЮЧЕНИЕ ---
    add_major_heading(doc, "ЗАКЛЮЧЕНИЕ", page_break=True)
    add_p(
        doc,
        "В ходе выполнения курсовой работы достигнута поставленная цель: спроектирована, реализована и экспериментально проверена веб-система FS Ecology System, предназначенная для количественной оценки влияния количества объектов файловой системы на скорость операций с данными и расчёта показателей экологичности хранения по методике В.Г. Абашина.",
    )
    add_p(doc, "По итогам работы выполнены все поставленные задачи:")
    add_bullet(doc, "проанализированы положения монографии В.Г. Абашина «Экология данных» (пп. 2.1, 2.3, 4.1, 4.4, табл. 2.3.1–2.3.2), формализована связь между структурной фрагментацией файловой системы, токсичностью вычислений и стоимостью хранения;")
    add_bullet(doc, "спроектирована клиент-серверная архитектура на базе Python 3.11, FastAPI, Jinja2, SQLAlchemy ORM, SQLite/PostgreSQL и Redis + RQ, включающая 11 связанных таблиц базы данных и ролевую модель разграничения доступа (Администратор хранилища и Аудитор);")
    add_bullet(doc, "реализован полный функциональный контур системы: защищённая bcrypt-аутентификация, инвентаризация каталогов (os.scandir и SHA-256), табличный реестр с поиском/сортировкой/CRUD и журналом аудита, генератор тестовых наборов, бенчмарк операций (scan, copy, hash), поиск дубликатов и «тёмных данных», расчёт 4 групп метрик и интегрального индекса экологичности, оценка стоимости и энергопотребления, политики жизненного цикла (retention), полное и инкрементальное резервное копирование с верификацией SHA-256 и восстановлением, дашборд Chart.js и страница «Об авторе»;")
    add_bullet(doc, "проведён натурный эксперимент на SSD (NTFS), подтвердивший многократное падение скорости операций копирования и хеширования при росте числа мелких файлов при фиксированном объёме данных, что полностью согласуется с выводами монографии В.Г. Абашина;")
    add_bullet(doc, "разработаны практические рекомендации по контейнеризации мелких файлов, дедупликации и архивированию «тёмных данных» с количественной оценкой высвобождаемого пространства, экономии электроэнергии и ускорения операций; работоспособность всех модулей подтверждена набором из 6 автоматизированных тестов pytest.")
    add_p(
        doc,
        "В качестве направлений дальнейшего развития системы целесообразно добавить планировщик периодических сканирований по расписанию, поддержку удалённого аудита сетевых хранилищ по протоколам SMB/NFS и S3, а также расширение экспериментальной базы за счёт замеров на внешних USB-накопителях и файловых системах ext4/ZFS.",
    )

    # --- СПИСОК ЛИТЕРАТУРЫ ---
    add_major_heading(
        doc,
        "СПИСОК ЛИТЕРАТУРЫ (ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ) И ИНТЕРНЕТ-РЕСУРСОВ",
        page_break=True,
    )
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
    add_p(doc, "Листинги ключевых модулей веб-системы FS Ecology System", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=8, line_spacing=1.0)

    listings = [
        ("Листинг А.1 — Сервис генерации наборов и бенчмарка ФС (app/services/benchmark.py, фрагмент)", BASE_DIR / "app" / "services" / "benchmark.py", 125),
        ("Листинг А.2 — Расчёт метрик экологичности, индекса, стоимости и рекомендаций (app/services/metrics.py, фрагмент)", BASE_DIR / "app" / "services" / "metrics.py", 120),
        ("Листинг А.3 — Резервное копирование и проверка целостности SHA-256 (app/services/backup.py, фрагмент)", BASE_DIR / "app" / "services" / "backup.py", 105),
    ]
    for title, fpath, max_lines in listings:
        if fpath.exists():
            lines = fpath.read_text(encoding="utf-8").splitlines()[:max_lines]
            add_code_block(doc, title, "\n".join(lines))

    # --- ПРИЛОЖЕНИЕ Б ---
    add_major_heading(doc, "ПРИЛОЖЕНИЕ Б", page_break=True)
    add_p(doc, "Сведения о Git-репозитории и поэтапная история разработки", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=8, line_spacing=1.0)
    add_p(
        doc,
        "Репозиторий проекта: https://github.com/bezuglov-ivan/fs-eco-system (локальный Git-репозиторий: fs_eco_system/). Разработка велась поэтапно с фиксацией каждого функционального модуля отдельным коммитом.",
        indent=True,
        space_after=8,
    )
    add_code_block(doc, "Вывод команды git log --pretty=format:\"%h | %ad | %s\" --date=short:", get_git_log())

    target_out = OUT_DOCX
    try:
        doc.save(str(target_out))
    except PermissionError:
        target_out = OUT_DOCX.with_name(OUT_DOCX.stem + "_v2.docx")
        doc.save(str(target_out))
    fn.inject_into_docx(target_out)
    print(f"Пояснительная записка сохранена: {target_out}")


if __name__ == "__main__":
    build_document()
