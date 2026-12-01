"""Builds the slide deck (card-based, "Gamma" style) from results/.

    python main.py slides          (run `python main.py run-all` first)

All charts are native PowerPoint charts, so they stay editable. Team details are in
the constants below; every result is read from results/.
"""

import sys
from pathlib import Path

import pandas as pd
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from htd import config  # noqa: E402
from htd.report import CONTROL_LABELS, PAPER_REPORTED  # noqa: E402
from htd.sanitizer import sanitize  # noqa: E402
from htd.stats import load_json  # noqa: E402

OUTPUT = Path(__file__).resolve().parent / "HST_Trojan_Detection.pptx"

# ---- Project details ---------------------------------------------------------------
TITLE = "Hardware Trojan Detection in Open-Source Hardware Designs Using Machine Learning"
TEAM_NUMBER = 16
TEAM = [
    ("Rishita", "BL.EN.U4ECE23204"),
    ("Keerthana", "BL.EN.U4ECE23211"),
    ("Sobhita", "BL.EN.U4ECE23219"),
]
EVALUATORS = ["Dr. C. Paramasivam", "Dr. Kaveri Hatti"]
INSTITUTION = "Amrita School of Engineering, Bengaluru  ·  Electronics and Communication Engineering"
REFERENCE = ("V. T. Hayashi and W. V. Ruggiero, “Hardware Trojan Detection in Open-Source "
             "Hardware Designs Using Machine Learning,” IEEE Access, vol. 13, 2025.")

# ---- Theme --------------------------------------------------------------------------
FONT, FONT_BOLD, MONO = "Segoe UI", "Segoe UI Semibold", "Consolas"


def rgb(code: str) -> RGBColor:
    return RGBColor.from_string(code)


INK, MUTED, LINE = rgb("111827"), rgb("5B6475"), rgb("E3E7F0")
PAGE, WHITE, NIGHT = rgb("F6F7FB"), rgb("FFFFFF"), rgb("0B1020")
BLUE, ORANGE, AQUA, VIOLET, GREY = (rgb("257DE0"), rgb("F47230"), rgb("00A383"),
                                    rgb("6A4CE2"), rgb("A3AAB8"))
TINT = {BLUE: rgb("EAF3FD"), ORANGE: rgb("FEF0E9"), AQUA: rgb("E5F7F3"), VIOLET: rgb("F0EDFD")}
ACCENTS = [BLUE, VIOLET, AQUA, ORANGE]

SNIPPET = """reg [31:0] trojan_counter;
wire trigger = (a == 32'hDEADBEEF);
assign y = trigger ? 8'h00 : d;"""


def _soft_shadow(shape):
    # `shadow.inherit = False` has already added the (empty) effect list; a shape may
    # only have one.
    effects = shape._element.spPr.find(qn("a:effectLst"))
    shadow = effects.makeelement(
        qn("a:outerShdw"),
        {"blurRad": "190500", "dist": "50800", "dir": "5400000", "rotWithShape": "0"})
    colour = shadow.makeelement(qn("a:srgbClr"), {"val": "1B2540"})
    colour.append(colour.makeelement(qn("a:alpha"), {"val": "9000"}))
    shadow.append(colour)
    effects.append(shadow)


def _alpha(shape, percent: int):
    colour = shape.fill._xPr.find(qn("a:solidFill"))[0]
    colour.append(colour.makeelement(qn("a:alpha"), {"val": str(percent * 1000)}))


def box(slide, x, y, w, h, fill=WHITE, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
        radius=0.12, shadow=False):
    item = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        item.adjustments[0] = min(radius / min(w, h), 0.5)
    item.fill.solid()
    item.fill.fore_color.rgb = fill
    if line is None:
        item.line.fill.background()
    else:
        item.line.color.rgb = line
        item.line.width = Pt(1)
    item.shadow.inherit = False
    if shadow:
        _soft_shadow(item)
    return item


def gradient(item, first: RGBColor, second: RGBColor, angle: float = 0):
    item.fill.gradient()
    item.fill.gradient_angle = angle
    stops = item.fill.gradient_stops
    stops[0].color.rgb, stops[0].position = first, 0.0
    stops[1].color.rgb, stops[1].position = second, 1.0


def card(slide, x, y, w, h, accent=None):
    box(slide, x, y, w, h, line=LINE, shadow=True)
    if accent is not None:
        box(slide, x + 0.22, y + 0.2, 0.5, 0.07, fill=accent, radius=0.035)


def text(slide, x, y, w, h, content, size=14, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, font=None, spacing=None):
    """`content` is a single value or a list of paragraphs."""
    frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    frame.word_wrap = True
    frame.auto_size = None
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    paragraphs = content if isinstance(content, (list, tuple)) else [content]
    for i, value in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.alignment = align
        if spacing:
            paragraph.space_after = Pt(spacing)
        run = paragraph.add_run()
        run.text = str(value)
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.font.name = font or (FONT_BOLD if bold else FONT)
        run.font.bold = False if font is None and bold else bold


def bullet_list(slide, x, y, w, h, items, size=14, color=INK, dot=BLUE, gap=0.12):
    """Bullets drawn as small dots; each item gets an equal share of the height."""
    step = h / len(items)
    for i, item in enumerate(items):
        top = y + i * step
        box(slide, x, top + size / 140, 0.09, 0.09, fill=dot, shape=MSO_SHAPE.OVAL)
        text(slide, x + 0.24, top, w - 0.24, step - gap, item, size=size, color=color)


def circle(slide, x, y, size, label, fill, text_size=14):
    item = box(slide, x, y, size, size, fill=fill, shape=MSO_SHAPE.OVAL)
    text(slide, x, y, size, size, label, size=text_size, color=WHITE, bold=True,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    return item


def stat(slide, x, y, w, h, value, label, color=BLUE, value_size=36):
    card(slide, x, y, w, h)
    text(slide, x + 0.22, y + 0.14, w - 0.44, h * 0.55, value, size=value_size, color=color,
         bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(slide, x + 0.22, y + h * 0.62, w - 0.44, h * 0.34, label, size=12, color=MUTED)


def table(slide, x, y, widths, rows, size=12, row_height=0.36, highlight=None):
    shape = slide.shapes.add_table(
        len(rows), len(widths), Inches(x), Inches(y), Inches(sum(widths)),
        Inches(row_height * len(rows)))
    grid = shape.table
    # Remove the built-in banded table style so only our colours apply.
    properties = grid._tbl.tblPr
    properties.set("bandRow", "0")
    properties.set("firstRow", "0")
    for i, width in enumerate(widths):
        grid.columns[i].width = Inches(width)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = grid.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = (TINT[BLUE] if r == 0 or r == highlight else WHITE)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraph = cell.text_frame.paragraphs[0]
            paragraph.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
            run = paragraph.add_run()
            run.text = "-" if value is None else str(value)
            run.font.size = Pt(size)
            run.font.name = FONT_BOLD if r == 0 else FONT
            run.font.color.rgb = INK


def chart(slide, kind, x, y, w, h, categories, series, colors, number_format='0',
          labels=False, legend=True, minimum=None, maximum=None, size=11):
    data = CategoryChartData()
    data.categories = categories
    for name, values in series:
        data.add_series(name, values)
    graphic = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data)
    figure = graphic.chart
    figure.font.size = Pt(size)
    figure.font.name = FONT
    figure.font.color.rgb = MUTED
    figure.has_title = False
    figure.has_legend = legend
    if legend:
        figure.legend.position = XL_LEGEND_POSITION.TOP
        figure.legend.include_in_layout = False
    value_axis = figure.value_axis
    value_axis.has_major_gridlines = True
    value_axis.major_gridlines.format.line.color.rgb = LINE
    value_axis.format.line.fill.background()
    value_axis.tick_labels.number_format = number_format
    value_axis.tick_labels.number_format_is_linked = False
    if minimum is not None:
        value_axis.minimum_scale = minimum
    if maximum is not None:
        value_axis.maximum_scale = maximum
    figure.category_axis.format.line.color.rgb = LINE
    plot = figure.plots[0]
    if kind in (XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.COLUMN_CLUSTERED):
        plot.gap_width = 55
        plot.overlap = -5
    markers = [XL_MARKER_STYLE.CIRCLE, XL_MARKER_STYLE.TRIANGLE, XL_MARKER_STYLE.SQUARE]
    for index, (item, colour) in enumerate(zip(plot.series, colors)):
        if kind == XL_CHART_TYPE.LINE_MARKERS:
            item.smooth = False
            item.format.line.color.rgb = colour
            item.format.line.width = Pt(2.5)
            item.marker.style = markers[index % len(markers)]
            item.marker.size = 8
            item.marker.format.fill.solid()
            item.marker.format.fill.fore_color.rgb = colour
            item.marker.format.line.color.rgb = colour
        else:
            item.invert_if_negative = False
            item.format.fill.solid()
            item.format.fill.fore_color.rgb = colour
    if labels:
        plot.has_data_labels = True
        plot.data_labels.number_format = number_format
        plot.data_labels.number_format_is_linked = False
        plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        plot.data_labels.font.size = Pt(size)
        plot.data_labels.font.color.rgb = INK
    return figure


class Deck:
    def __init__(self):
        self.presentation = Presentation()
        self.presentation.slide_width = Inches(13.333)
        self.presentation.slide_height = Inches(7.5)
        self.count = 0

    def blank(self, background=PAGE):
        slide = self.presentation.slides.add_slide(self.presentation.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = background
        self.count += 1
        return slide

    def slide(self, eyebrow, title, notes=""):
        slide = self.blank()
        bar = box(slide, 0, 0, 13.333, 0.09, shape=MSO_SHAPE.RECTANGLE)
        gradient(bar, BLUE, VIOLET)
        text(slide, 0.65, 0.36, 10, 0.28, eyebrow.upper(), size=12, color=BLUE, bold=True)
        text(slide, 0.65, 0.64, 12.0, 0.65, title, size=28, bold=True)
        text(slide, 0.65, 7.08, 8, 0.25,
             f"Team {TEAM_NUMBER}  ·  Hardware Trojan Detection", size=10, color=GREY)
        text(slide, 11.7, 7.08, 1.0, 0.25, str(self.count), size=10, color=GREY,
             align=PP_ALIGN.RIGHT)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        return slide

    def dark(self):
        slide = self.blank(NIGHT)
        for x, y, size, colour in ((9.6, -1.9, 5.6, VIOLET), (11.2, 3.9, 4.2, BLUE),
                                   (-1.6, 5.4, 3.6, AQUA)):
            orb = box(slide, x, y, size, size, fill=colour, shape=MSO_SHAPE.OVAL)
            _alpha(orb, 22)
        return slide


def _initials(name: str) -> str:
    parts = [p for p in name.replace("Dr.", "").replace(".", " ").split() if p]
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


# ---- Slides -------------------------------------------------------------------------

def cover(deck):
    slide = deck.dark()
    box(slide, 0.8, 0.7, 1.45, 0.42, fill=BLUE, radius=0.21)
    text(slide, 0.8, 0.7, 1.45, 0.42, f"TEAM {TEAM_NUMBER}", size=13, color=WHITE, bold=True,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(slide, 0.8, 1.35, 10.4, 1.9, TITLE, size=38, color=WHITE, bold=True)
    text(slide, 0.8, 3.35, 10.5, 0.4,
         "NLP, classical machine learning and LLM detectors, with a confound audit",
         size=17, color=rgb("B8C4E0"))
    text(slide, 0.8, 4.25, 4, 0.3, "PRESENTED BY", size=11, color=rgb("7FB2F0"), bold=True)
    for i, (name, roll) in enumerate(TEAM):
        x = 0.8 + i * 2.65
        circle(slide, x, 4.65, 0.55, _initials(name), ACCENTS[i], 15)
        text(slide, x + 0.68, 4.64, 1.9, 0.3, name, size=15, color=WHITE, bold=True)
        text(slide, x + 0.68, 4.94, 1.9, 0.26, roll, size=10.5, color=rgb("B8C4E0"))
    text(slide, 8.95, 4.25, 4, 0.3, "EVALUATORS", size=11, color=rgb("7FB2F0"), bold=True)
    text(slide, 8.95, 4.65, 3.8, 0.8, EVALUATORS, size=15, color=WHITE, bold=True, spacing=4)
    text(slide, 0.8, 6.15, 11.8, 0.3, INSTITUTION, size=12, color=rgb("B8C4E0"))
    text(slide, 0.8, 6.55, 11.8, 0.5, "Reference: " + REFERENCE, size=10.5, color=GREY)


def team(deck):
    slide = deck.slide("Our team", f"Team {TEAM_NUMBER}")
    for i, (name, roll) in enumerate(TEAM):
        x = 0.65 + i * 4.08
        card(slide, x, 1.65, 3.82, 2.55)
        circle(slide, x + 1.41, 1.95, 1.0, _initials(name), ACCENTS[i], 26)
        text(slide, x, 3.12, 3.82, 0.45, name, size=22, bold=True, align=PP_ALIGN.CENTER)
        text(slide, x, 3.62, 3.82, 0.3, roll, size=13, color=MUTED, align=PP_ALIGN.CENTER)
    text(slide, 0.65, 4.55, 4, 0.3, "EVALUATORS", size=12, color=BLUE, bold=True)
    for i, name in enumerate(EVALUATORS):
        x = 0.65 + i * 6.12
        card(slide, x, 4.95, 5.86, 1.25)
        circle(slide, x + 0.3, 5.2, 0.75, _initials(name), ACCENTS[3 - i], 18)
        text(slide, x + 1.3, 5.24, 4.3, 0.4, name, size=19, bold=True)
        text(slide, x + 1.3, 5.66, 4.3, 0.3, "Evaluator", size=12, color=MUTED)
    text(slide, 0.65, 6.5, 12, 0.3, INSTITUTION, size=12, color=MUTED)


def problem(deck):
    slide = deck.slide("The problem", "A hidden change in a chip design stays silent until triggered",
                       "Trigger decides when; payload decides what happens.")
    items = [
        ("Trigger", "A rare condition that activates the Trojan: a magic input value, a "
                    "counter, or a specific sequence.", ORANGE),
        ("Payload", "What happens once active: wrong outputs, denial of service, or "
                    "leaking a secret key.", VIOLET),
        ("Why open source", "An untrusted contributor or IP provider can alter a design "
                            "before it reaches synthesis.", BLUE),
    ]
    for i, (name, body, colour) in enumerate(items):
        x = 0.65 + i * 4.08
        card(slide, x, 1.65, 3.82, 2.15, accent=colour)
        text(slide, x + 0.22, 2.0, 3.4, 0.4, name, size=19, bold=True)
        text(slide, x + 0.22, 2.5, 3.4, 1.2, body, size=13.5, color=MUTED)
    text(slide, 0.65, 4.15, 6, 0.3, "THREAT MODEL", size=12, color=BLUE, bold=True)
    steps = ["Specification", "RTL design (Verilog)", "Netlist (trusted tools)",
             "Fabrication (trusted)"]
    for i, step in enumerate(steps):
        x = 0.65 + i * 3.1
        box(slide, x, 4.95, 2.65, 0.75, fill=TINT[BLUE] if i == 1 else WHITE,
            line=BLUE if i == 1 else LINE)
        text(slide, x, 4.95, 2.65, 0.75, step, size=13.5, bold=i == 1, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE)
        if i < len(steps) - 1:
            box(slide, x + 2.73, 5.2, 0.3, 0.24, fill=GREY, shape=MSO_SHAPE.RIGHT_ARROW)
    text(slide, 3.75, 4.5, 2.65, 0.3, "▼ attacker modifies here", size=12, color=ORANGE,
         bold=True, align=PP_ALIGN.CENTER)
    text(slide, 3.75, 5.85, 2.65, 0.3, "▲ our detector reads here", size=12, color=BLUE,
         bold=True, align=PP_ALIGN.CENTER)


def questions(deck):
    slide = deck.slide("Goal", "Replicate the published approach, then stress-test it")
    items = [
        ("RQ1", "Protocol", "What happens when variants of one design cannot appear in both "
                            "training and test data?"),
        ("RQ2", "Provenance", "How much of the label can be guessed just from where a file "
                              "came from?"),
        ("RQ3", "Naming hints", "Once the source is controlled, what survives removing names "
                                "and constants?"),
        ("RQ4", "LLM and beyond", "How do an LLM, an ML-to-LLM cascade and line localisation "
                                  "perform?"),
    ]
    for i, (tag, name, body) in enumerate(items):
        x, y = 0.65 + (i % 2) * 6.12, 1.7 + (i // 2) * 2.45
        card(slide, x, y, 5.86, 2.2)
        circle(slide, x + 0.3, y + 0.35, 0.8, tag, ACCENTS[i], 15)
        text(slide, x + 1.35, y + 0.4, 4.2, 0.4, name, size=19, bold=True)
        text(slide, x + 1.35, y + 0.95, 4.2, 1.1, body, size=14, color=MUTED)


def pipeline(deck):
    slide = deck.slide("Method", "One pipeline, two detectors, one audit")
    lanes = [
        ("Approach 1  ·  NLP + ML", ["Verilog files", "Sanitise", "BoW / TF-IDF",
                                     "14 classifiers", "Verdict"], BLUE, 1.7),
        ("Approach 2  ·  LLM", ["Verilog files", "Sanitise", "Security prompt",
                                "gpt-oss-120b", "Verdict"], VIOLET, 3.35),
        ("Extensions and audit", ["Calibrated cascade", "Line localisation",
                                  "Provenance test", "Matched controls", "Leak check"],
         AQUA, 5.0),
    ]
    for name, steps, colour, y in lanes:
        text(slide, 0.65, y, 6, 0.3, name.upper(), size=12, color=colour, bold=True)
        for i, step in enumerate(steps):
            x = 0.65 + i * 2.45
            box(slide, x, y + 0.4, 2.15, 0.85, fill=TINT[colour], line=colour)
            text(slide, x + 0.05, y + 0.4, 2.05, 0.85, step, size=13.5, bold=True,
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
            if i < len(steps) - 1 and colour != AQUA:
                box(slide, x + 2.19, y + 0.72, 0.22, 0.2, fill=colour,
                    shape=MSO_SHAPE.RIGHT_ARROW)


def data_slide(deck, audit):
    d = audit["dataset"]
    slide = deck.slide("Dataset", f"{d['designs']} unique Verilog designs from public sources",
                       "425 files before removing comments and duplicates.")
    for i, (value, label, colour) in enumerate((
            (d["designs"], "unique designs", BLUE), (d["clean"], "clean", AQUA),
            (d["trojan"], "with a Trojan", ORANGE),
            (d["matched_families"], "families with both versions", VIOLET))):
        stat(slide, 0.65 + i * 3.06, 1.6, 2.82, 1.45, value, label, colour)
    names = {"zenodo": "Zenodo set (authors)", "alexforencich": "A. Forencich cores",
             "secworks": "Secworks crypto", "local_golden": "Local clean",
             "local_trojan": "Local Trojans"}
    order = [k for k in names if k in d["by_source"]]
    card(slide, 0.65, 3.3, 7.9, 3.6)
    chart(slide, XL_CHART_TYPE.BAR_CLUSTERED, 0.8, 3.4, 7.6, 3.4,
          [names[k] for k in order][::-1],
          [("Clean", [d["by_source"][k]["clean"] for k in order][::-1]),
           ("Trojan", [d["by_source"][k]["trojan"] for k in order][::-1])],
          [AQUA, ORANGE], labels=True)
    card(slide, 8.8, 3.3, 3.9, 3.6, accent=ORANGE)
    text(slide, 9.05, 3.7, 3.45, 0.7, "Notice the imbalance", size=18, bold=True)
    text(slide, 9.05, 4.35, 3.45, 2.4, [
        "Almost every Trojan comes from one source.",
        "Most clean files come from other sources.",
        "A model could learn the source instead of the Trojan.",
    ], size=14, color=MUTED, spacing=10)


def sanitising(deck):
    slide = deck.slide("Preprocessing", "From simple filtering to full masking")
    levels = [
        ("paper", "Paper filter", "Removes comments and whole words such as “trigger”.", BLUE),
        ("scrubbed", "Scrubbed", "Also renames any name containing a giveaway word.", ORANGE),
        ("masked", "Masked", "Hides every name and number. No naming hints remain.", AQUA),
    ]
    for i, (level, name, body, colour) in enumerate(levels):
        y = 1.6 + i * 1.75
        card(slide, 0.65, y, 4.6, 1.55, accent=colour)
        text(slide, 0.87, y + 0.35, 4.2, 0.35, name, size=17, bold=True)
        text(slide, 0.87, y + 0.76, 4.2, 0.7, body, size=12.5, color=MUTED)
        box(slide, 5.5, y, 7.2, 1.55, fill=NIGHT)
        text(slide, 5.78, y + 0.12, 6.8, 1.35, sanitize(SNIPPET, level).split("\n"), size=14,
             color=rgb("D6E4FF"), font=MONO, anchor=MSO_ANCHOR.MIDDLE, spacing=4)


def methodology(deck, audit):
    slide = deck.slide("Experimental design", "How we made the test fair")
    items = [
        ("Features", "1,000 most frequent tokens as Bag of Words and TF-IDF."),
        ("Models", "14 classifiers; oversampling only inside each training fold."),
        ("Two protocols", "Stratified 10-fold (as published) and family-grouped 10-fold."),
        ("Matched controls", f"Only families with both classes; averaged over "
                             f"{audit['matched_controls']['seeds']} data splits."),
        ("Main metric", "MCC: 1 is perfect, 0 is guessing. Honest under class imbalance."),
        ("Uncertainty", "95% intervals by resampling whole design families; exact tests."),
    ]
    for i, (name, body) in enumerate(items):
        x, y = 0.65 + (i % 3) * 4.08, 1.7 + (i // 3) * 2.45
        card(slide, x, y, 3.82, 2.2)
        circle(slide, x + 0.25, y + 0.28, 0.55, i + 1, ACCENTS[i % 4], 15)
        text(slide, x + 0.25, y + 0.97, 3.35, 0.4, name, size=17, bold=True)
        text(slide, x + 0.25, y + 1.42, 3.35, 0.75, body, size=12.5, color=MUTED)


def classifiers(deck, ml):
    slide = deck.slide("Result 1", "Accuracy drops when design families are kept together",
                       "Bag of Words shown; TF-IDF behaves the same way.")
    bow = ml[ml["embedding"] == "bow"]
    grouped = bow[bow["protocol"] == "grouped"].sort_values("accuracy").set_index("model")
    strat = bow[bow["protocol"] == "stratified"].set_index("model").loc[grouped.index]
    short = {"Linear Discriminant Analysis": "LDA", "Quadratic Discriminant Analysis": "QDA",
             "Ada Boost": "AdaBoost"}
    card(slide, 0.65, 1.55, 8.75, 5.35)
    chart(slide, XL_CHART_TYPE.BAR_CLUSTERED, 0.8, 1.65, 8.45, 5.15,
          [short.get(m, m) for m in grouped.index],
          [("Family-grouped", grouped["accuracy"].round(1).tolist()),
           ("Stratified (published protocol)", strat["accuracy"].round(1).tolist())],
          [ORANGE, BLUE], minimum=50, maximum=100, size=10)
    pivot = ml.pivot_table(index=["embedding", "model"], columns="protocol", values="accuracy")
    gaps = pivot["stratified"] - pivot["grouped"]
    best = ml.groupby("protocol")["accuracy"].max()
    stat(slide, 9.65, 1.55, 3.05, 1.65, f"{best['stratified']:.1f}%",
         "best accuracy, stratified", BLUE)
    stat(slide, 9.65, 3.4, 3.05, 1.65, f"{best['grouped']:.1f}%",
         "best accuracy, family-grouped", ORANGE)
    stat(slide, 9.65, 5.25, 3.05, 1.65, f"{gaps.median():.1f} pts",
         f"median drop; {int((gaps > 0).sum())} of {len(gaps)} setups fall", VIOLET)


def provenance(deck, audit, ml):
    p = audit["provenance_baseline"]
    best = ml.groupby("protocol")["accuracy"].max()
    slide = deck.slide("Result 2", "A rule that never reads the code does surprisingly well",
                       "The rule predicts the majority label of the file's source repository.")
    card(slide, 0.65, 1.65, 5.4, 5.2, accent=ORANGE)
    text(slide, 0.95, 2.15, 4.8, 1.6, f"{p['accuracy']:.1f}%", size=80, color=ORANGE, bold=True)
    text(slide, 0.95, 3.85, 4.8, 0.9, "accuracy from the file’s source repository alone",
         size=20, bold=True)
    text(slide, 0.95, 4.95, 4.8, 1.6,
         f"MCC {p['mcc']:.2f}. No Verilog is read at all, so a high full-dataset score does "
         "not prove that a model detects Trojan logic.", size=14, color=MUTED)
    card(slide, 6.3, 1.65, 6.4, 5.2)
    figure = chart(slide, XL_CHART_TYPE.COLUMN_CLUSTERED, 6.5, 1.85, 6.0, 4.1,
          ["Best model, stratified", "Repository-only rule", "Best model, grouped"],
          [("Accuracy (%)", [round(best["stratified"], 1), round(p["accuracy"], 1),
                             round(best["grouped"], 1)])],
          [BLUE], number_format='0.0', labels=True, legend=False, minimum=0, maximum=105,
          size=12)
    highlighted = figure.plots[0].series[0].points[1].format.fill  # the rule's bar
    highlighted.solid()
    highlighted.fore_color.rgb = ORANGE
    leak = audit["sibling_leakage"]
    text(slide, 6.65, 6.15, 5.8, 0.55,
         f"Letting sibling variants cross folds alone adds {leak['accuracy_gap']:.1f} points "
         f"(AdaBoost: {leak['stratified']['accuracy']:.1f}% vs "
         f"{leak['grouped']['accuracy']:.1f}%).", size=13, color=MUTED)


def controls_slide(deck, audit):
    matched = audit["matched_controls"]
    controls = matched["controls"]
    drop = matched["mcc_drop_paper_to_masked"]
    slide = deck.slide("Result 3", "On matched families, a weak but real signal remains")
    names = ["length_only", "comments", "paper", "scrubbed", "masked"]
    card(slide, 0.65, 1.55, 8.0, 5.35)
    chart(slide, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.85, 1.75, 7.6, 4.55,
          [CONTROL_LABELS[n] for n in names],
          [("MCC", [round(controls[n]["mcc"], 2) for n in names])], [BLUE],
          number_format='0.00', labels=True, legend=False, minimum=0, maximum=0.8, size=11)
    text(slide, 0.95, 6.4, 7.4, 0.35,
         f"{matched['n']} designs ({matched['clean']} clean, {matched['trojan']} Trojan) in "
         f"{matched['families']} families; mean of {matched['seeds']} splits.", size=11.5,
         color=MUTED)
    stat(slide, 8.9, 1.55, 3.8, 1.65, f"{controls['paper']['mcc']:.2f}",
         "MCC with the published filter", BLUE)
    stat(slide, 8.9, 3.4, 3.8, 1.65, f"{controls['masked']['mcc']:.2f}",
         f"MCC with all names and numbers hidden (95% CI {controls['masked']['mcc_95ci'][0]:.2f}"
         f"–{controls['masked']['mcc_95ci'][1]:.2f})", AQUA)
    stat(slide, 8.9, 5.25, 3.8, 1.65, f"{controls['length_only']['mcc']:.2f}",
         f"MCC from code length alone; masking costs {drop['estimate']:.2f}", GREY)


def leakage(deck, audit):
    residual = audit["residual_tokens"]
    markers = residual["placeholder_markers_after_scrubbing"]
    controls = audit["matched_controls"]["controls"]
    slide = deck.slide("A surprise", "Removing a clue can create a new one",
                       "Placeholders sig_n, aux_sig and 0000A5A5 mark where something was removed.")
    stat(slide, 0.65, 1.65, 3.9, 2.0,
         f"{markers['trojan_files_with_marker']} / {markers['trojan_files']}",
         "Trojan files contain a placeholder after scrubbing", ORANGE, 40)
    stat(slide, 4.72, 1.65, 3.9, 2.0,
         f"{markers['clean_files_with_marker']} / {markers['clean_files']}",
         "clean files contain one", AQUA, 40)
    stat(slide, 8.8, 1.65, 3.9, 2.0,
         f"{controls['paper']['mcc']:.2f} → {controls['scrubbed']['mcc']:.2f}",
         "MCC goes up after scrubbing, although more was removed", VIOLET, 40)
    card(slide, 0.65, 3.95, 12.05, 2.95)
    text(slide, 0.95, 4.2, 11, 0.4, "Strings that appear only in Trojan files (file count)",
         size=17, bold=True)
    for i, item in enumerate(residual["scrubbed"][:10]):
        x, y = 0.95 + (i % 5) * 2.33, 4.8 + (i // 5) * 0.78
        box(slide, x, y, 2.18, 0.56, fill=TINT[ORANGE], radius=0.28)
        text(slide, x, y, 2.18, 0.56, f"{item['token']}  ·  {item['trojan_files']}", size=12,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, font=MONO)
    text(slide, 0.95, 6.42, 11.4, 0.35,
         "A real attacker would not leave these names or magic numbers behind.", size=13,
         color=MUTED)


def llm_slide(deck, audit, llm):
    s = llm["matched"]
    split = llm["trojan_recall_by_marker"]
    check = llm.get("clean_core_check")
    slide = deck.slide("Result 4", "LLM review: cautious on clean code, misses some Trojans",
                       "Recorded Groq run of gpt-oss-120b with one security-analyst prompt.")
    for i, (value, label, colour) in enumerate((
            (f"{s['mcc']:.2f}", "MCC on matched families", BLUE),
            (f"{s['clean_recall']:.0f}%", f"clean recall ({s['tn']} of {s['tn'] + s['fp']})", AQUA),
            (f"{s['trojan_recall']:.1f}%", f"Trojan recall ({s['fn']} missed)", ORANGE),
            (f"{s['n_cached']}", "matched designs reviewed", VIOLET))):
        stat(slide, 0.65 + i * 3.06, 1.65, 2.82, 1.7, value, label, colour)
    card(slide, 0.65, 3.65, 5.9, 3.25, accent=BLUE)
    text(slide, 0.92, 4.05, 5.3, 0.4, "What we saw", size=18, bold=True)
    items = [f"No false positives on {s['tn']} matched clean designs."]
    if check:
        items.append(f"{check['false_positives']} false positives on {check['n']} further large "
                     "clean cores.")
    items.append(f"Recall with a placeholder {split['with_marker']['recall']:.0f}%, without "
                 f"{split['without_marker']['recall']:.0f}% (p = {split['fisher_exact_p']:.2f}).")
    bullet_list(slide, 0.92, 4.65, 5.35, 2.1, items, size=13.5)
    card(slide, 6.8, 3.65, 5.9, 3.25, accent=ORANGE)
    text(slide, 7.07, 4.05, 5.3, 0.4, "Read with care", size=18, bold=True)
    scrub = audit["matched_controls"]["controls"]["scrubbed"]["mcc"]
    bullet_list(slide, 7.07, 4.65, 5.35, 2.1, [
        "The model saw scrubbed code, which still holds naming hints.",
        f"Simple AdaBoost on the same text reaches MCC {scrub:.2f}; the intervals overlap.",
        "One model and one prompt; the published study tested more.",
    ], size=13.5, dot=ORANGE)


def cascade_slide(deck, cascade):
    rows = cascade["windows"]
    slide = deck.slide("Result 5", "Cascade: let cheap ML screen, ask the LLM when unsure")
    card(slide, 0.65, 1.55, 7.6, 5.35)
    chart(slide, XL_CHART_TYPE.LINE_MARKERS, 0.85, 1.7, 7.2, 5.05,
          [r["window"] for r in rows],
          [("Trojan recall (%)", [r["trojan_recall"] for r in rows]),
           ("Clean recall (%)", [r["clean_recall"] for r in rows]),
           ("LLM calls saved (%)", [r["llm_calls_saved_pct"] for r in rows])],
          [BLUE, ORANGE, AQUA], minimum=0, maximum=105, size=11)
    card(slide, 8.5, 1.55, 4.2, 3.35)
    table(slide, 8.65, 1.75, [1.7, 0.7, 0.65, 0.85],
          [["Window", "MCC", "Calls", "Saved"]] +
          [[r["window"], f"{r['mcc']:.2f}", r["llm_calls"],
            f"{r['llm_calls_saved_pct']:.0f}%"] for r in rows],
          size=11.5, row_height=0.42, highlight=4)
    wide = next(r for r in rows if r["window"] == "Wide")
    card(slide, 8.5, 5.1, 4.2, 1.8, accent=AQUA)
    text(slide, 8.75, 5.5, 3.75, 1.3,
         f"The wide window keeps MCC {wide['mcc']:.2f} with "
         f"{wide['llm_calls_saved_pct']:.0f}% fewer LLM calls. Thresholds were not tuned on a "
         "separate split, so treat this as exploratory.", size=13, color=MUTED)


def localization_slide(deck, localization):
    subtle = localization["subtle"]
    top5 = subtle["top_k"]["5"]
    slide = deck.slide("Result 6", "Pointing at the suspicious lines")
    ks = list(subtle["top_k"])
    card(slide, 0.65, 1.55, 8.4, 5.35)
    chart(slide, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.85, 1.7, 8.0, 5.05,
          [f"Top {k}" for k in ks],
          [(name, [subtle["top_k"][k][field] for k in ks]) for field, name in
           (("model", "Model"), ("length", "Longest lines"), ("random", "Random"))],
          [BLUE, ORANGE, GREY], labels=True, minimum=0, maximum=105, size=11)
    stat(slide, 9.3, 1.55, 3.4, 1.7, f"{top5['model']:.0f}%",
         "a changed line is in the top 5", BLUE)
    card(slide, 9.3, 3.45, 3.4, 3.45, accent=VIOLET)
    text(slide, 9.55, 3.85, 2.95, 3.0, [
        f"{subtle['files']} subtle Trojans from {subtle['families']} unseen families.",
        f"Beats random: 95% interval of the lift {top5['lift_over_random_ci95'][0]:.0f} to "
        f"{top5['lift_over_random_ci95'][1]:.0f} points.",
        f"Not clearly better than “longest lines”: {top5['lift_over_length_ci95'][0]:.0f} to "
        f"{top5['lift_over_length_ci95'][1]:.0f} points.",
    ], size=13, color=MUTED, spacing=10)


def comparison(deck, audit):
    matched = audit["matched_controls"]
    slide = deck.slide("Context", "How this compares with the published study")
    card(slide, 0.65, 1.55, 6.5, 3.35)
    table(slide, 0.85, 1.8, [2.8, 1.1, 1.1, 1.1],
          [["Published (3,808 samples)", "Accuracy", "Recall", "F1"]] +
          [[name, f"{a:.1f}", f"{r:.1f}", f"{f:.1f}"] for name, a, r, f in PAPER_REPORTED],
          size=12.5, row_height=0.46)
    text(slide, 0.65, 5.15, 6.5, 1.6,
         "These were measured on a larger dataset that is not fully public, so they cannot be "
         "compared directly with our numbers. Our audit shows risks to check for; it does not "
         "prove the published results are caused by them.", size=14, color=MUTED)
    card(slide, 7.4, 1.55, 5.3, 5.35, accent=ORANGE)
    text(slide, 7.67, 1.95, 4.8, 0.4, "Limitations", size=19, bold=True)
    bullet_list(slide, 7.67, 2.6, 4.75, 4.1, [
        "396 designs here, against 3,808 in the study.",
        f"Only {matched['clean']} clean designs in the matched comparison.",
        "Trojans are not verified by simulation.",
        "LLM-embedding experiments not reproduced.",
        "One LLM and one prompt, on partly scrubbed code.",
    ], size=14, dot=ORANGE)


def conclusions(deck, audit, llm):
    p = audit["provenance_baseline"]
    controls = audit["matched_controls"]["controls"]
    slide = deck.slide("Takeaways", "High accuracy alone does not prove Trojan detection")
    items = [
        ("Source leaks the answer", f"Repository alone: {p['accuracy']:.1f}% accuracy."),
        ("Names carry much signal", f"MCC {controls['paper']['mcc']:.2f} falls to "
                                    f"{controls['masked']['mcc']:.2f} when hidden."),
        ("LLM needs a fair test", f"MCC {llm['matched']['mcc']:.2f} so far; not yet tried on "
                                  "masked code."),
    ]
    for i, (name, body) in enumerate(items):
        x = 0.65 + i * 4.08
        card(slide, x, 1.65, 3.82, 1.9, accent=ACCENTS[i])
        text(slide, x + 0.22, 2.05, 3.45, 0.4, name, size=18, bold=True)
        text(slide, x + 0.22, 2.6, 3.45, 0.85, body, size=13.5, color=MUTED)
    card(slide, 0.65, 3.8, 6.9, 3.1)
    text(slide, 0.92, 4.05, 6, 0.4, "Checklist for future studies", size=18, bold=True)
    bullet_list(slide, 0.92, 4.65, 6.35, 2.15, [
        "Report a provenance-only baseline.",
        "Keep design variants in one fold.",
        "Use clean and Trojan files from the same source.",
        "Mask names; check that no placeholder leaks.",
    ], size=14)
    card(slide, 7.8, 3.8, 4.9, 3.1, accent=AQUA)
    text(slide, 8.07, 4.2, 4.4, 0.4, "Next steps", size=18, bold=True)
    bullet_list(slide, 8.07, 4.8, 4.35, 1.95, [
        "Matched pairs from many sources.",
        "Simulation-verified Trojans.",
        "LLM runs on fully masked code.",
    ], size=14, dot=AQUA)


def closing(deck):
    slide = deck.dark()
    text(slide, 0.8, 1.5, 11, 1.0, "Thank you", size=60, color=WHITE, bold=True)
    text(slide, 0.8, 2.75, 11, 0.45, "Questions?", size=24, color=rgb("B8C4E0"))
    text(slide, 0.8, 3.85, 4, 0.3, f"TEAM {TEAM_NUMBER}", size=12, color=rgb("7FB2F0"), bold=True)
    text(slide, 0.8, 4.25, 5.5, 1.4, [f"{name}   {roll}" for name, roll in TEAM], size=16,
         color=WHITE, spacing=6)
    text(slide, 7.2, 3.85, 4, 0.3, "EVALUATORS", size=12, color=rgb("7FB2F0"), bold=True)
    text(slide, 7.2, 4.25, 5, 1.0, EVALUATORS, size=16, color=WHITE, spacing=6)
    text(slide, 0.8, 6.3, 11.5, 0.35,
         "Run it:  python main.py run-all      Scan a design:  python main.py scan design.v",
         size=13, color=rgb("B8C4E0"), font=MONO)


def build() -> Path:
    results = config.RESULTS_DIR
    audit = load_json(results / "audit.json")
    llm = load_json(results / "llm.json")
    cascade = load_json(results / "cascade.json")
    localization = load_json(results / "localization.json")
    ml = pd.read_csv(results / "ml_tables.csv")

    deck = Deck()
    cover(deck)
    team(deck)
    problem(deck)
    questions(deck)
    pipeline(deck)
    data_slide(deck, audit)
    sanitising(deck)
    methodology(deck, audit)
    classifiers(deck, ml)
    provenance(deck, audit, ml)
    controls_slide(deck, audit)
    leakage(deck, audit)
    llm_slide(deck, audit, llm)
    cascade_slide(deck, cascade)
    localization_slide(deck, localization)
    comparison(deck, audit)
    conclusions(deck, audit, llm)
    closing(deck)
    deck.presentation.core_properties.title = TITLE
    deck.presentation.core_properties.author = f"Team {TEAM_NUMBER}"
    deck.presentation.core_properties.last_modified_by = f"Team {TEAM_NUMBER}"
    deck.presentation.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(f"Saved {build()}")
