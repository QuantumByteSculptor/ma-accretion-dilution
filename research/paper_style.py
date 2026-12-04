"""Shared typesetting for the portfolio's two-page research notes."""
from os import environ
from pathlib import Path

from fpdf import FPDF


def serif_fonts():
    variants = {"": "Times New Roman.ttf", "B": "Times New Roman Bold.ttf",
                "I": "Times New Roman Italic.ttf"}
    if configured := environ.get("RESEARCH_PAPER_FONT_DIR"):
        directory = Path(configured)
        fonts = {style: directory / name for style, name in variants.items()}
        missing = [str(path) for path in fonts.values() if not path.is_file()]
        if missing:
            raise FileNotFoundError(f"Missing research-paper fonts: {', '.join(missing)}")
        return fonts

    directory = Path("/System/Library/Fonts/Supplemental")
    fonts = {style: directory / name for style, name in variants.items()}
    if all(path.is_file() for path in fonts.values()):
        return fonts

    from matplotlib import get_data_path

    directory = Path(get_data_path()) / "fonts/ttf"
    return {"": directory / "STIXGeneral.ttf", "B": directory / "STIXGeneralBol.ttf",
            "I": directory / "STIXGeneralItalic.ttf"}


class ResearchPaper(FPDF):
    MARGIN = 62
    FOOTER_Y = 788
    CONTENT_BOTTOM = 775

    def __init__(self, title, author, running_author):
        super().__init__(orientation="portrait", unit="pt", format="A4")
        self.set_title(title)
        self.set_author(author)
        self.running_author = running_author
        self.set_margins(self.MARGIN, 60, self.MARGIN)
        self.set_auto_page_break(False)
        for style, font in serif_fonts().items():
            self.add_font("Paper Serif", style=style, fname=font)
        self.set_text_color(22)
        self.set_draw_color(65)
        self.set_line_width(0.5)

    def start_section_page(self):
        self.check_content_fits()
        self.add_page()
        if self.page_no() > 1:
            self.set_y(36)
            self.set_font("Paper Serif", size=9)
            self.cell(self.epw, 12, f"{self.running_author}  |  Research Note", align="R")
            self.rule(54)
            self.set_y(71)

    def footer(self):
        self.set_y(self.FOOTER_Y)
        self.set_font("Paper Serif", size=9)
        self.cell(self.epw, 12, str(self.page_no()), align="C")

    def rule(self, y):
        self.line(self.l_margin, y, self.w - self.r_margin, y)

    def title_block(self, repository, *, title=None):
        self.set_y(60)
        self.set_font("Paper Serif", size=21)
        self.multi_cell(self.epw, 24.5, title or self.title, align="C",
                        new_x="LMARGIN", new_y="NEXT")
        self.ln(7)
        self.set_font("Paper Serif", size=12)
        self.cell(self.epw, 17, self.author, align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Paper Serif", "U", 10)
        self.cell(self.epw, 15, repository.removeprefix("https://"), align="C",
                  link=repository, new_x="LMARGIN", new_y="NEXT")
        self.ln(11)
        self.rule(self.get_y())
        self.ln(7)

    def heading(self, text, *, size=12):
        self.set_font("Paper Serif", "B", size)
        self.cell(self.epw, 17, text, new_x="LMARGIN", new_y="NEXT")

    def paragraph(self, text, *, size=11, align="J", markdown=False):
        self.set_font("Paper Serif", size=size)
        self.multi_cell(self.epw, 13.6, text, align=align, markdown=markdown,
                        new_x="LMARGIN", new_y="NEXT")
        self.ln(6)

    def caption(self, text):
        self.set_font("Paper Serif", "I", 10)
        self.multi_cell(self.epw, 13, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(6)

    def figure(self, path, caption):
        self.image(path, x=self.l_margin + self.c_margin, w=self.epw - 2 * self.c_margin)
        self.ln(4)
        self.caption(caption)

    def results_table(self, rows, *, col_widths):
        self.set_font("Paper Serif", size=9)
        self.rule(self.get_y())
        with self.table(borders_layout="SINGLE_TOP_LINE", line_height=15, col_widths=col_widths,
                        text_align=("LEFT", *("RIGHT",) * (len(col_widths) - 1))) as table:
            for row in rows:
                table.row(row)
        self.rule(self.get_y())
        self.ln(4)

    def source(self, label, url):
        self.set_font("Paper Serif", "U", 10)
        self.multi_cell(self.epw, 13, label, link=url, new_x="LMARGIN", new_y="NEXT")

    def check_content_fits(self):
        if self.page_no() and self.get_y() > self.CONTENT_BOTTOM:
            raise ValueError(f"Page {self.page_no()} content reaches the footer region")

    def output(self, *args, **kwargs):
        self.check_content_fits()
        return super().output(*args, **kwargs)
