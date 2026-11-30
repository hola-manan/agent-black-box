"""Fill the BUILD 2036 prototype submission template with the Agent Black Box content."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).parent
TEMPLATE = HERE / "template.pptx"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "submission.pptx"

INK = "202729"        # template's text colour
RED = "D90000"        # template red, a touch deeper for text contrast
MUTED = "4D5358"
SOFT = "F4F4F5"       # card fill
TINT = "FDEDED"       # red tint for the highlighted card
LINE = "D5D7DA"
BODY_FONT = "Arial"
HEAD_FONT = "Poppins Medium"

REPORT_URL = "https://claude.ai/artifact/PoV6qGPdfnLScmEbnNPBAe"
DECK_URL = "https://claude.ai/artifact/31itxiGE9dLezMsZ6dc3kH"
REPO_URL = "https://github.com/hola-manan/agent-black-box"


# ---- primitives ------------------------------------------------------------

def rgb(hex_colour: str) -> RGBColor:
    return RGBColor.from_string(hex_colour)


def text(slide, x, y, w, h, paras, name, anchor="t", inset=0.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.name = name
    frame = box.text_frame
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, side, Inches(inset))
    frame.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    fill_paragraphs(frame, paras)
    return box


def fill_paragraphs(frame, paras):
    for index, spec in enumerate(paras):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[spec.get("align", "l")]
        paragraph.space_after = Pt(spec.get("after", 0))
        paragraph.line_spacing = spec.get("line", 1.08)
        runs = spec["runs"] if "runs" in spec else [(spec["text"], {})]
        for run_text, overrides in runs:
            style = {**spec, **overrides}
            run = paragraph.add_run()
            run.text = run_text
            font = run.font
            font.name = style.get("font", BODY_FONT)
            font.size = Pt(style.get("size", 12))
            font.bold = style.get("bold", False)
            font.italic = style.get("italic", False)
            font.color.rgb = rgb(style.get("color", INK))
        if spec.get("bullet"):
            add_bullet(paragraph, spec.get("bullet_colour", RED))


def add_bullet(paragraph, colour):
    p_pr = paragraph._p.get_or_add_pPr()
    p_pr.set("marL", str(Emu(Inches(0.17))))
    p_pr.set("indent", str(-Emu(Inches(0.17))))
    bullet_colour = etree.SubElement(p_pr, qn("a:buClr"))
    etree.SubElement(bullet_colour, qn("a:srgbClr")).set("val", colour)
    etree.SubElement(p_pr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(p_pr, qn("a:buChar")).set("char", "•")


def card(slide, x, y, w, h, name, fill=SOFT, outline=None, dashed=False, radius=0.07):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = name
    shape.adjustments[0] = radius
    shape.shadow.inherit = False
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb(fill)
    else:
        shape.fill.background()
    if outline:
        shape.line.color.rgb = rgb(outline)
        shape.line.width = Pt(1.5 if not dashed else 1.0)
        if dashed:
            shape.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    else:
        shape.line.fill.background()
    return shape


def badge(slide, x, y, label, name, size=0.36, fill=RED, font_size=12):
    dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(size), Inches(size))
    dot.name = name
    dot.shadow.inherit = False
    dot.fill.solid()
    dot.fill.fore_color.rgb = rgb(fill)
    dot.line.fill.background()
    frame = dot.text_frame
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, side, 0)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    fill_paragraphs(frame, [{"text": label, "size": font_size, "bold": True, "color": "FFFFFF", "align": "c", "line": 1.0}])
    return dot


def arrow(slide, x1, y1, x2, y2, name, colour=MUTED, dashed=False, both=False):
    line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    line.name = name
    line.line.color.rgb = rgb(colour)
    line.line.width = Pt(1.5)
    if dashed:
        line.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    ln = line.line._get_or_add_ln()
    if both:
        etree.SubElement(ln, qn("a:headEnd")).set("type", "triangle")
    etree.SubElement(ln, qn("a:tailEnd")).set("type", "triangle")
    return line


def picture(slide, path, x, y, w, name, h=None):
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h) if h else None)
    pic.name = name
    pic.line.color.rgb = rgb(LINE)
    pic.line.width = Pt(0.75)
    return pic


def table(slide, x, y, w, rows, col_widths, name, row_h=0.34, size=11, accent_col=None, first_col_bold=True):
    shape = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(row_h * len(rows)))
    shape.name = name
    grid = shape.table
    for index, width in enumerate(col_widths):
        grid.columns[index].width = Inches(width)
    for r, row in enumerate(rows):
        grid.rows[r].height = Inches(row_h)
        for c, value in enumerate(row):
            cell = grid.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(INK if r == 0 else (TINT if c == accent_col else ("FFFFFF" if r % 2 else SOFT)))
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            colour = "FFFFFF" if r == 0 else (RED if c == accent_col else INK)
            bold = r == 0 or (c == 0 and first_col_bold) or c == accent_col
            cell.text_frame.word_wrap = True
            fill_paragraphs(cell.text_frame, [{"text": value, "size": size, "bold": bold, "color": colour,
                                               "align": "l" if c == 0 else "c", "line": 1.0}])
    return shape


# ---- template handling -------------------------------------------------------

def text_shapes(slide):
    return [s for s in slide.shapes if s.has_text_frame and s.text_frame.text.strip()]


def set_heading(slide, title):
    shapes = text_shapes(slide)
    heading = shapes[0]
    for extra in shapes[1:]:
        extra._element.getparent().remove(extra._element)
    frame = heading.text_frame
    for paragraph in frame.paragraphs[1:]:
        paragraph._p.getparent().remove(paragraph._p)
    paragraph = frame.paragraphs[0]
    for run in paragraph.runs[1:]:
        run._r.getparent().remove(run._r)
    run = paragraph.runs[0]
    run.text = title
    run.font.size = Pt(18)
    run.font.name = HEAD_FONT
    run.font.color.rgb = rgb(INK)
    paragraph.line_spacing = 1.0
    paragraph.space_before = Pt(0)
    paragraph.space_after = Pt(0)
    heading.left, heading.top, heading.width, heading.height = Inches(0.35), Inches(0.66), Inches(9.3), Inches(0.48)
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = Inches(0.04)
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.auto_size = MSO_AUTO_SIZE.NONE
    heading.name = "Heading"


def fill_title_field(slide, label_start, value):
    for shape in text_shapes(slide):
        if shape.text_frame.text.strip().startswith(label_start):
            paragraph = shape.text_frame.paragraphs[0]
            template_run = paragraph.runs[0]
            new_run = copy.deepcopy(template_run._r)
            template_run._r.addnext(new_run)
            new_run.find(qn("a:t")).text = " " + value
            rpr = new_run.find(qn("a:rPr"))
            for tag in ("a:latin", "a:ea", "a:cs", "a:sym"):
                rpr.find(qn(tag)).set("typeface", "Poppins")
            shape.text_frame.word_wrap = True
            return shape
    raise LookupError(label_start)


# ---- slides ------------------------------------------------------------------

def slide_title(s):
    fill_title_field(s, "Team Name", "hola")
    fill_title_field(s, "Team Leader Name", "Manan Singal")
    fill_title_field(s, "Problem Statement", "Frontier 01 · Applied AI & Agentic Intelligence")
    text(s, 0.48, 5.05, 9.0, 0.3, [{"runs": [("Prototype: ", {"bold": True, "color": RED}),
                                             ("Agent Black Box, a flight recorder that finds the decision that broke an AI agent team", {})],
                                    "size": 11.5, "color": MUTED}], "Prototype line")


def slide_brief(s):
    set_heading(s, "Brief about the prototype")
    text(s, 0.35, 1.25, 5.55, 3.95, [
        {"text": "Agent Black Box is a flight recorder for AI agent teams.", "size": 17, "bold": True, "after": 10},
        {"text": "When a team of AI agents fails, it goes one layer deeper than existing tools: not just which agent "
                 "or step, but the decision that broke the run, including silent ones never stated as a choice.",
         "size": 13, "color": MUTED, "after": 8},
        {"text": "Then it says where the fix belongs: the pipeline, the prompt or the model, with one change to try "
                 "first. Every claim quotes the trace word for word, and code checks each quote.",
         "size": 13, "color": MUTED, "after": 8},
        {"text": "Built and measured on Who&When (ICML 2025): 184 real failed runs from two agent frameworks, "
                 "each with the decisive mistake labelled by human experts.", "size": 13, "color": MUTED},
    ], "Brief text")
    stats = [("184", "failed agent runs analysed, with no run lost to errors"),
             ("1,501", "decisions extracted; 98% backed by a quote verified in code"),
             ("38.6%", "exact mistaken step named (best simple rule: 13.6%)")]
    for i, (number, label) in enumerate(stats):
        y = 1.25 + i * 1.34
        card(s, 6.2, y, 3.45, 1.22, f"Stat card {i + 1}")
        text(s, 6.42, y + 0.14, 3.0, 0.5, [{"text": number, "size": 26, "bold": True, "color": RED}], f"Stat {i + 1} number")
        text(s, 6.42, y + 0.68, 3.05, 0.48, [{"text": label, "size": 11, "color": MUTED}], f"Stat {i + 1} label")


def slide_opportunity(s):
    set_heading(s, "Opportunity: differentiation, solution and USP")
    columns = [
        ("01 · HOW IT’S DIFFERENT", "One layer deeper", [
            "Published methods and tools stop at which agent and which step, with an explanation nothing checks.",
            "We name the decision inside the step, including implicit ones: 60% of culprits were never stated as a choice.",
            "Observability platforms such as Arize Phoenix store and show traces; their assistants answer in unchecked prose."]),
        ("02 · HOW IT SOLVES IT", "From hours of reading to a next action", [
            "Today a developer reads a 40,000-character trace by hand to find what went wrong.",
            "The Black Box returns the culprit decision, ranked suspects, the exact evidence, and where to fix it.",
            "Two model calls per failed run; results are cached, so re-runs cost nothing."]),
        ("03 · USP", "Which decision broke it, and where to fix it", [
            "Every agent debugger tells you where it failed. The Black Box tells you which decision broke it.",
            "And whether to fix your pipeline, your prompt or your model, with one change to try first.",
            "Every claim is checked against the trace in code, so the verdict can be verified, not just trusted."]),
    ]
    for i, (label, title, points) in enumerate(columns):
        x = 0.35 + i * 3.16
        card(s, x, 1.25, 2.98, 3.98, f"Opportunity card {i + 1}", fill=TINT if i == 2 else SOFT)
        text(s, x + 0.2, 1.42, 2.6, 0.3, [{"text": label, "size": 10, "bold": True, "color": RED}], f"Opportunity label {i + 1}")
        text(s, x + 0.2, 1.72, 2.6, 0.62, [{"text": title, "size": 15, "bold": True}], f"Opportunity title {i + 1}")
        text(s, x + 0.2, 2.38, 2.62, 2.8, [{"text": p, "size": 11.5, "color": MUTED, "bullet": True, "after": 6} for p in points],
             f"Opportunity points {i + 1}")


def slide_features(s):
    set_heading(s, "List of features offered by the solution")
    features = [
        ("The decision that broke it", "One layer below agent and step: the exact choice that caused the failure, ranked with up to four other suspects, each with a confidence and a reason."),
        ("Where to fix it", "Pipeline, prompt or model, with one concrete change to try first. On 184 benchmark failures: 84% model, 15% pipeline, 1% prompt."),
        ("Silent decisions surfaced", "Results accepted unchecked, facts assumed, work stopped early: implicit choices, listed with the alternatives the agent had."),
        ("Code-checked evidence", "A decision is kept only if its quote is in that step word for word, the agent matches, and what it relies on came earlier."),
        ("Offline incident report", "One self-contained HTML page: scoreboard, searchable runs, the verdict, where to fix, and the trace with evidence highlighted."),
        ("Benchmarked and safe", "Scored against human labels, simple rules and a same-model AI judge. Keys and emails redacted; the answer key never reaches the model."),
    ]
    for i, (title, body) in enumerate(features):
        col, row = i % 3, i // 3
        x, y = 0.35 + col * 3.16, 1.25 + row * 2.06
        card(s, x, y, 2.98, 1.88, f"Feature card {i + 1}")
        badge(s, x + 0.18, y + 0.18, str(i + 1), f"Feature number {i + 1}")
        text(s, x + 0.66, y + 0.16, 2.2, 0.42, [{"text": title, "size": 13, "bold": True}], f"Feature title {i + 1}", anchor="m")
        text(s, x + 0.18, y + 0.66, 2.64, 1.18, [{"text": body, "size": 10.5, "color": MUTED}], f"Feature text {i + 1}")


def slide_flow(s):
    set_heading(s, "Process flow diagram")
    text(s, 0.35, 1.2, 9.3, 0.3, [{"runs": [("Actors: ", {"bold": True, "color": INK}),
                                            ("the agent team produces the trace · the Black Box analyses it · a developer or auditor reviews the verdict", {})],
                                   "size": 11, "color": MUTED}], "Actors")
    steps = [
        ("Agent team fails", "A run ends wrong. Inputs: the trace and the failure signal (wrong answer, failing test, user correction)."),
        ("Ingest and triage", "The trace is converted to one format, infrastructure failures are flagged, keys and emails are redacted."),
        ("Black Box analysis", "A Gemini 3.5 Flash call lists every decision and names the culprit decision."),
        ("Evidence checks", "Code keeps a decision only if its quote is in the trace word for word; the rest are shown as rejected."),
        ("Where to fix", "A second call says pipeline, prompt or model, with one change to try. The developer fixes that."),
    ]
    width, gap, top, height = 1.62, 0.3, 1.6, 2.15
    for i, (title, body) in enumerate(steps):
        x = 0.35 + i * (width + gap)
        card(s, x, top, width, height, f"Flow step {i + 1}", fill=TINT if i == 2 else SOFT, outline=RED if i == 2 else None)
        badge(s, x + 0.14, top + 0.14, str(i + 1), f"Flow number {i + 1}", size=0.32, font_size=11)
        text(s, x + 0.14, top + 0.55, width - 0.26, 0.45, [{"text": title, "size": 12, "bold": True}], f"Flow title {i + 1}")
        text(s, x + 0.14, top + 1.0, width - 0.24, 1.12, [{"text": body, "size": 10, "color": MUTED}], f"Flow text {i + 1}")
        if i < len(steps) - 1:
            arrow(s, x + width + 0.04, top + height / 2, x + width + gap - 0.04, top + height / 2, f"Flow arrow {i + 1}")
    card(s, 0.35, 4.05, 9.3, 1.0, "Feedback loop", fill=None, outline=RED, dashed=True)
    text(s, 0.6, 4.12, 8.9, 0.86, [
        {"text": "Feedback loop (roadmap)", "size": 12, "bold": True, "color": RED, "after": 3},
        {"text": "Confirmed or corrected verdicts become labelled, decision-level failure data, and lessons from them "
                 "are fed back to the agents so the same mistake is not made again.", "size": 11, "color": MUTED},
    ], "Feedback loop text", anchor="m")


def slide_mock(s, image):
    set_heading(s, "Mock diagram: the decision record a developer sees")
    picture(s, image, 0.35, 1.22, 4.55, "Decision list screenshot")
    text(s, 0.35, 5.18, 4.6, 0.26, [{"text": "Real output, Who&When run algorithm/81 (matches the human label)",
                                     "size": 9.5, "italic": True, "color": MUTED}], "Mock caption")
    notes = [
        ("Who, where, what kind", "Each decision has an id (d5.1 is step 5), the agent, and its kind: plan, delegate, act, interpret, assume, accept, verify, answer or stop."),
        ("Implicit decisions", "Tagged “implicit” when the agent never stated it as a choice; each one also lists the alternatives the agent had."),
        ("Verified evidence", "The quote under each decision was found word for word in that step, by code, not by the model."),
        ("Culprit and suspects", "The culprit is highlighted and the ranked suspects are marked. Rejected decisions stay visible below."),
    ]
    for i, (title, body) in enumerate(notes):
        y = 1.25 + i * 1.0
        badge(s, 5.2, y + 0.02, str(i + 1), f"Callout number {i + 1}", size=0.32, font_size=11)
        text(s, 5.65, y, 4.0, 0.95, [{"text": title, "size": 12.5, "bold": True, "after": 2},
                                     {"text": body, "size": 10.5, "color": MUTED}], f"Callout {i + 1}")


def arch_box(s, x, y, w, h, title, body, name, highlight=False, dashed=False):
    card(s, x, y, w, h, name, fill=TINT if highlight else SOFT, outline=RED if highlight else (MUTED if dashed else None), dashed=dashed)
    text(s, x + 0.1, y + 0.08, w - 0.2, h - 0.14, [{"text": title, "size": 11, "bold": True, "after": 2},
                                                  {"text": body, "size": 9.5, "color": MUTED}], f"{name} text")


def slide_architecture(s):
    set_heading(s, "Architecture diagram of the proposed solution")
    top, bottom, h = 1.3, 3.05, 1.0
    row_a = [(0.35, 1.55, "Trace sources", "Who&When logs today; OpenTelemetry next"),
             (2.2, 1.3, "Loader", "One Run / Step format, links between steps"),
             (3.8, 1.4, "Triage + redact", "Infra failures flagged; keys, emails removed"),
             (5.5, 1.9, "Black Box engine", "Verdict call, then where-to-fix call; JSON schema, disk cache")]
    for i, (x, w, title, body) in enumerate(row_a):
        arch_box(s, x, top, w, h, title, body, f"Arch {title}", highlight=title == "Black Box engine")
        if i:
            prev_x, prev_w = row_a[i - 1][0], row_a[i - 1][1]
            arrow(s, prev_x + prev_w + 0.03, top + h / 2, x - 0.03, top + h / 2, f"Arch arrow A{i}")
    arch_box(s, 7.7, top, 1.95, h, "Gemini 3.5 Flash", "Vertex AI, thinking on; Claude swappable", "Arch model")
    arrow(s, 7.43, top + h / 2, 7.67, top + h / 2, "Arch model link", dashed=True, both=True)
    row_b = [(5.5, 1.9, "Evidence checks", "Quote verbatim, right agent, links point back"),
             (3.8, 1.4, "Attribution", "Culprit, suspects, where to fix"),
             (2.2, 1.3, "Evaluate", "Vs human labels, 4 rules, control"),
             (0.35, 1.55, "Report", "One offline HTML page with evidence highlighted")]
    for i, (x, w, title, body) in enumerate(row_b):
        arch_box(s, x, bottom, w, h, title, body, f"Arch {title}")
        if i:
            prev_x = row_b[i - 1][0]
            arrow(s, prev_x - 0.03, bottom + h / 2, x + w + 0.03, bottom + h / 2, f"Arch arrow B{i}")
    arrow(s, 6.45, top + h + 0.03, 6.45, bottom - 0.03, "Arch engine to checks")
    arch_box(s, 0.35, 4.35, 4.5, 0.82, "Plain-judge control", "Same model client and context, no decision extraction; scored on the same runs",
             "Arch control", dashed=True)
    arch_box(s, 5.15, 4.35, 4.5, 0.82, "Phoenix adapter", "Sends runs to Arize Phoenix as OpenInference traces for side-by-side tests",
             "Arch phoenix", dashed=True)


def slide_tech(s):
    set_heading(s, "Technologies used in the solution")
    items = [
        ("Python 3, standard library only", "The whole pipeline; nothing to install for the core"),
        ("Gemini 3.5 Flash on Vertex AI", "Decisions, verdict and where to fix, thinking on"),
        ("JSON Schema structured output", "The model’s reply is validated at the boundary"),
        ("Claude (Anthropic API)", "Optional second provider, chosen by configuration"),
        ("HTML + vanilla JavaScript", "Single-file report that works offline"),
        ("pytest", "48 automated tests, including the evidence checks"),
        ("Who&When benchmark (ICML 2025)", "184 failed runs with human-labelled mistakes"),
        ("OpenTelemetry / OpenInference", "Trace capture; tested by sending runs to Arize Phoenix"),
    ]
    for i, (name, role) in enumerate(items):
        col, row = i % 2, i // 2
        x, y = 0.35 + col * 4.74, 1.25 + row * 1.0
        card(s, x, y, 4.56, 0.88, f"Tech card {i + 1}")
        badge(s, x + 0.17, y + 0.26, str(i + 1), f"Tech number {i + 1}", size=0.34, font_size=11)
        text(s, x + 0.65, y + 0.1, 3.8, 0.7, [{"text": name, "size": 12.5, "bold": True, "after": 2},
                                             {"text": role, "size": 10.5, "color": MUTED}], f"Tech text {i + 1}", anchor="m")


def slide_cost(s):
    set_heading(s, "Estimated implementation cost")
    stats = [("~21.2k", "input tokens per analysed run, both calls"),
             ("~13.8k", "output tokens per run, including the model’s thinking"),
             ("$0", "infrastructure: runs on a laptop; responses are cached")]
    for i, (number, label) in enumerate(stats):
        x = 0.35 + i * 3.16
        card(s, x, 1.25, 2.98, 1.28, f"Cost stat card {i + 1}")
        text(s, x + 0.2, 1.36, 2.6, 0.55, [{"text": number, "size": 26, "bold": True, "color": RED}], f"Cost stat {i + 1}")
        text(s, x + 0.2, 1.92, 2.62, 0.56, [{"text": label, "size": 11, "color": MUTED}], f"Cost label {i + 1}")
    table(s, 0.35, 2.78, 5.6, [
        ["Scenario", "Runs", "Model cost (illustrative)"],
        ["Full benchmark, measured tokens", "184", "≈ $10"],
        ["A team’s failures, per month", "10,000", "≈ $520"],
        ["One failed run", "1", "≈ $0.05"],
    ], [2.75, 0.95, 1.9], "Cost table", row_h=0.4, size=11)
    text(s, 6.2, 2.78, 3.45, 2.45, [
        {"text": "How this was estimated", "size": 12, "bold": True, "after": 4},
        {"text": "Measured on all 184 runs, verdict and where-to-fix calls: 3.91M input and 2.53M output tokens.", "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "Prices assumed at $0.50 / $3.00 per million input / output tokens; Gemini 3.5 Flash pricing is not yet confirmed.",
         "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "Hosted service (roadmap): priced per analysed failure on top of model cost, plus team seats.",
         "size": 10.5, "color": MUTED, "bullet": True},
    ], "Cost notes")


def slide_snapshots(s, overview, verdict):
    set_heading(s, "Snapshots of the prototype")
    picture(s, overview, 0.35, 1.22, 4.55, "Report overview screenshot")
    text(s, 0.35, 4.12, 4.55, 0.5, [{"text": "Report overview: totals, the scoreboard against simple rules, and the searchable list of 184 runs",
                                     "size": 10, "italic": True, "color": MUTED}], "Overview caption")
    picture(s, verdict, 5.1, 1.22, 4.55, "Verdict screenshot")
    text(s, 5.1, 3.4, 4.55, 0.7, [{"text": "One run’s verdict: the culprit decision, its verified quote, the reasoning, "
                                            "and where to fix it (here: the model, with a verification step to try)", "size": 10, "italic": True, "color": MUTED}], "Verdict caption")


def slide_benchmark(s):
    set_heading(s, "Prototype performance report / benchmarking")
    text(s, 0.35, 1.18, 4.7, 0.3, [{"text": "Exact mistaken step, all 184 Who&When runs", "size": 12, "bold": True}], "Chart title")
    names = ["Agent Black Box", "Plain AI judge, same model", "Busiest-agent rule", "First-step rule", "Random step", "Last-step rule"]
    values = [38.6, 41.3, 13.6, 11.4, 10.9, 7.1]
    colours = [RED, INK, "A7ABB0", "A7ABB0", "A7ABB0", "A7ABB0"]
    data = CategoryChartData()
    data.categories = list(reversed(names))
    data.add_series("Exact step (%)", list(reversed(values)))
    frame = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.3), Inches(1.45), Inches(4.75), Inches(2.75), data)
    frame.name = "Exact step chart"
    chart = frame.chart
    chart.has_legend = False
    chart.has_title = False
    chart.font.name = BODY_FONT
    chart.font.size = Pt(10)
    plot = chart.plots[0]
    plot.gap_width = 55
    plot.vary_by_categories = False
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = '0.0"%"'
    labels.number_format_is_linked = False
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(10)
    labels.font.bold = True
    labels.font.color.rgb = rgb(INK)
    axis = chart.value_axis
    axis.visible = False
    axis.has_major_gridlines = False
    axis.minimum_scale, axis.maximum_scale = 0, 52
    categories = chart.category_axis
    categories.tick_labels.font.size = Pt(10)
    categories.tick_labels.font.color.rgb = rgb(INK)
    categories.format.line.fill.background()
    for point, colour in zip(plot.series[0].points, reversed(colours)):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = rgb(colour)
    text(s, 0.35, 4.25, 4.7, 0.95, [
        {"text": "Published methods, from each paper’s main table (models and settings differ): Who&When originals 10–20%, "
                 "AgenTracer 35.9%, FALAT 35–40%, BLADE 46.8%, DeFA 49–53%.", "size": 9.5, "color": MUTED, "italic": True},
    ], "Published note")
    table(s, 5.3, 1.25, 4.35, [
        ["Measure", "Black Box", "Plain judge", "Best rule"],
        ["Right agent", "62.0%", "64.1%", "49.5%"],
        ["Right step", "38.6%", "41.3%", "13.6%"],
        ["Step in top 3", "55.4%", "48.4%", "44.0%"],
        ["Within ±3 steps", "67.4%", "71.7%", "51.1%"],
        ["Output tokens", "2.5M", "0.8M", "none"],
    ], [1.35, 1.0, 1.0, 1.0], "Benchmark table", row_h=0.32, size=10.5, accent_col=1)
    text(s, 5.3, 3.3, 4.35, 1.95, [
        {"text": "What the numbers say", "size": 12, "bold": True, "after": 4},
        {"text": "Three times better than any simple rule at naming the exact step.", "size": 10.5, "color": MUTED, "bullet": True, "after": 3},
        {"text": "On accuracy it matches a plain AI judge on the same model (difference not significant, p = 0.50); it ranks suspects better (top 3: 55.4% vs 48.4%).",
         "size": 10.5, "color": MUTED, "bullet": True, "after": 3},
        {"text": "Its edge is depth: the decision, where to fix it (28 pipeline, 2 prompt, 154 model), and quotes verified by code (98%); the judge gives a step only.",
         "size": 10.5, "color": MUTED, "bullet": True},
    ], "Benchmark notes")


def slide_future(s):
    set_heading(s, "Additional details / future development")
    phases = [
        ("NOW · DEC 2026", "Prototype", "Decision-level verdicts, where to fix, verified evidence, benchmark, report", "Gate met: beats every simple rule"),
        ("2027", "Capture and pilots", "OpenTelemetry adapters that also log system prompts; pilots where developers confirm verdicts", "Gate: pilots confirm most verdicts"),
        ("2028–2029", "Replay and learn", "Re-run a failed task with the suspect decision changed; lessons from findings", "Gate: replays confirm the culprits"),
        ("2030–2036", "Standard record", "Decision-level blame as an audit-ready record for public and regulated systems", "Goal: a standard decision record"),
    ]
    for i, (date, name, body, gate) in enumerate(phases):
        x = 0.35 + i * 2.37
        card(s, x, 1.25, 2.19, 1.85, f"Phase card {i + 1}", fill=TINT if i == 0 else SOFT, outline=RED if i == 0 else None)
        text(s, x + 0.16, 1.36, 1.9, 1.7, [
            {"text": date, "size": 9.5, "bold": True, "color": RED, "after": 2},
            {"text": name, "size": 13, "bold": True, "after": 4},
            {"text": body, "size": 10, "color": MUTED, "after": 6},
            {"text": gate, "size": 9.5, "italic": True, "color": INK},
        ], f"Phase text {i + 1}")
    card(s, 0.35, 3.3, 9.3, 1.65, "Next experiments card")
    text(s, 0.55, 3.42, 8.95, 1.5, [
        {"text": "Next experiments", "size": 12.5, "bold": True, "after": 4},
        {"text": "Run each engine several times to measure run-to-run spread.", "size": 10.5, "color": MUTED, "bullet": True, "after": 2},
        {"text": "Combine the Black Box and the plain judge: they are right on different runs, and at least one is right on 91 of 184.",
         "size": 10.5, "color": MUTED, "bullet": True, "after": 2},
        {"text": "Use the extracted decisions as candidates for a second, focused blame step.", "size": 10.5, "color": MUTED, "bullet": True, "after": 2},
        {"text": "Read traces straight from Arize Phoenix and other OpenInference tools.", "size": 10.5, "color": MUTED, "bullet": True},
    ], "Next experiments text")


def slide_links(s):
    set_heading(s, "GitHub & demo video URL")
    rows = [("GitHub repository", REPO_URL, REPO_URL),
            ("Demo video", "Video to follow. Live demo now: the report link below", None),
            ("Live report, all 184 runs", REPORT_URL, REPORT_URL),
            ("Pitch deck", DECK_URL, DECK_URL)]
    for i, (label, value, link) in enumerate(rows):
        y = 1.25 + i * 0.58
        card(s, 0.35, y, 9.3, 0.48, f"Link row {i + 1}")
        text(s, 0.55, y, 2.6, 0.48, [{"text": label, "size": 12, "bold": True}], f"Link label {i + 1}", anchor="m")
        box = text(s, 3.2, y, 6.3, 0.48, [{"text": value, "size": 12, "color": RED if link else MUTED}], f"Link value {i + 1}", anchor="m")
        if link:
            box.text_frame.paragraphs[0].runs[0].hyperlink.address = link
    card(s, 0.35, 3.65, 9.3, 1.58, "Run it card", fill=INK)
    code = [
        "git clone https://github.com/hola-manan/agent-black-box && cd agent-black-box",
        "git clone https://github.com/ag2ai/Agents_Failure_Attribution ext/whowhen",
        "python -m failattr ingest --whowhen \"ext/whowhen/Who&When\" --out data/runs.jsonl",
        "python -m failattr blackbox --runs data/runs.jsonl --limit 20        # analyse, score, report",
        "python -m failattr blackbox --runs data/runs.jsonl --engine llm_all_at_once   # control",
    ]
    text(s, 0.55, 3.75, 8.9, 1.42, [{"text": "Run it yourself (Python 3, no extra packages; a Gemini key in .env)", "size": 11,
                                     "bold": True, "color": "FFFFFF", "after": 5}] +
         [{"text": line, "size": 9.5, "font": "Courier New", "color": "E6E8EA", "after": 2} for line in code], "Run it text")


def slide_comparison(s):
    set_heading(s, "Comparison with existing tools, and honest limits")
    text(s, 0.35, 1.2, 4.75, 0.3, [{"text": "Side by side with Arize Phoenix’s PXI agent", "size": 12, "bold": True}], "Comparison title")
    table(s, 0.35, 1.55, 4.75, [
        ["12 runs, same input", "Black Box", "Plain judge", "Phoenix PXI"],
        ["Right step", "7 / 12", "7 / 12", "5 / 12"],
        ["Long runs right", "2 / 3", "2 / 3", "0 / 3"],
        ["Model calls per run", "2", "1", "~11 (median)"],
        ["Evidence checked", "Yes", "No", "No"],
    ], [1.75, 0.95, 1.0, 1.05], "Comparison table", row_h=0.38, size=10, accent_col=1)
    text(s, 0.35, 3.62, 4.75, 1.6, [
        {"text": "Phoenix 22.1 self-hosted, PXI run headless on Gemini 3.5 Flash with the same failure signal. "
                 "The 12 runs cover every outcome of our two engines, so this checks behaviour, not overall accuracy.",
         "size": 9.5, "italic": True, "color": MUTED, "after": 6},
        {"text": "Long runs are those with 13 or more steps. PXI states outside “facts” nothing checks, such as who was on a magazine cover; Black Box claims must quote the trace.",
         "size": 10.5, "color": INK},
    ], "Comparison notes")
    card(s, 5.35, 1.2, 4.3, 3.95, "Limits card")
    text(s, 5.55, 1.32, 3.95, 3.8, [
        {"text": "Honest limits", "size": 12.5, "bold": True, "after": 5},
        {"text": "On exact-step accuracy, a plain AI judge on the same model matches us (41.3% vs 38.6%, not significant). Our edge is going one layer deeper: the decision and where to fix it, not accuracy.",
         "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "Methods published in October 2026 score higher: BLADE 46.8%, DeFA 49–53%.", "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "Long runs are harder: 24.1% on Magentic-One against 45.2% on AG2.", "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "One benchmark, one model, one run each. Reading a trace is not proof: replay is on the roadmap.",
         "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "Where to fix has no human labels yet, so it isn’t scored. Prompt problems are rare (1%) because benchmark traces don’t log the developers’ prompts.",
         "size": 10.5, "color": MUTED, "bullet": True, "after": 4},
        {"text": "The worked example in the prompt comes from one benchmark run, so that run’s score is not independent.",
         "size": 10.5, "color": MUTED, "bullet": True},
    ], "Limits text")


def main():
    deck = Presentation(str(TEMPLATE))
    slides = list(deck.slides)
    slide_title(slides[0])
    slide_brief(slides[1])
    slide_opportunity(slides[2])
    slide_features(slides[3])
    slide_flow(slides[4])
    slide_mock(slides[5], HERE / "img-decisions.png")
    slide_architecture(slides[6])
    slide_tech(slides[7])
    slide_cost(slides[8])
    slide_snapshots(slides[9], HERE / "img-overview.png", HERE / "img-verdict.png")
    slide_benchmark(slides[10])
    slide_future(slides[11])
    slide_links(slides[12])
    slide_comparison(slides[13])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    deck.save(str(OUT))
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
