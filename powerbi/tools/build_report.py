"""Builds the Ball Knowledge Power BI report definition (PBIR) from one layout spec.

What it writes, under powerbi/Ball Knowledge.Report/:
  * definition/...                 pages and visuals (JSON, Power BI enhanced report format)
  * StaticResources/...            custom theme, base theme, page background images

Page backgrounds (header, navigation tabs, panels, titles) are drawn in HTML and rendered
to PNG with Microsoft Edge in headless mode, so panels and visuals share the same coordinates.

Usage (from the repository root):
    python powerbi/tools/build_report.py            # build
    python powerbi/tools/build_report.py --check    # build, then validate JSON against Microsoft's schemas

Re-running overwrites the report folder, including changes made in Power BI Desktop.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]                     # .../powerbi
REPORT = ROOT / "Ball Knowledge.Report"
MODEL = ROOT / "Ball Knowledge.SemanticModel"
DEF = REPORT / "definition"
RES = REPORT / "StaticResources"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
BASE_THEME = "CY26SU12"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"

W, H = 1280, 720

# Colours (validated for contrast and colour-blind separation on the dark panels)
BG, HEADER, PANEL, PANEL_BORDER = "#0A0F15", "#0D131B", "#121A24", "#1F2A37"
TEXT, TEXT_2, TEXT_3 = "#E8EDF2", "#9AA6B2", "#8592A0"
GREEN, BLUE, AMBER, PINK = "#22B363", "#3B8EE8", "#C68C24", "#DB5596"

PAGES = [("overview", "Overview"), ("clubs", "Clubs"), ("players", "Players"),
         ("transfers", "Transfers"), ("market", "Market")]
TAB_W, TAB_H, TAB_GAP, TAB_Y = 112, 40, 6, 12
TAB_X0 = (W - (len(PAGES) * TAB_W + (len(PAGES) - 1) * TAB_GAP)) // 2
CHIP = dict(x=1000, y=14, w=256, h=36)                          # header chip (season range)


# --------------------------------------------------------------------------------------
# Small helpers for the Power BI JSON vocabulary
# --------------------------------------------------------------------------------------
def lit(value):
    """Literal expression. Strings must already carry quotes: "'text'"; numbers "12D"; booleans "true"."""
    return {"expr": {"Literal": {"Value": value}}}


def colour(hex_):
    return {"solid": {"color": lit(f"'{hex_}'")}}


def col(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def meas(prop, entity="_Measures"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def projection(field):
    kind = "Column" if "Column" in field else "Measure"
    entity = field[kind]["Expression"]["SourceRef"]["Entity"]
    prop = field[kind]["Property"]
    return {"field": field, "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}


def props(**kwargs):
    return [{"properties": kwargs}]


def topn_filter(name, entity, prop, measure, n):
    """Visual-level Top N filter: keep the N values of entity[prop] with the highest [measure]."""
    return {
        "name": name,
        "field": col(entity, prop),
        "type": "TopN",
        "filter": {
            "Version": 2,
            "From": [
                {"Name": "subquery", "Type": 2, "Expression": {"Subquery": {"Query": {
                    "Version": 2,
                    "From": [{"Name": "d", "Entity": entity, "Type": 0},
                             {"Name": "m", "Entity": "_Measures", "Type": 0}],
                    "Select": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop},
                                "Name": "field"}],
                    "OrderBy": [{"Direction": 2, "Expression": {"Measure": {
                        "Expression": {"SourceRef": {"Source": "m"}}, "Property": measure}}}],
                    "Top": n}}}},
                {"Name": "d", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}}],
                "Table": {"SourceRef": {"Source": "subquery"}}}}}]}}


def not_blank_filter(name, measure):
    """Visual-level filter 'measure is not blank' (used so slicers only list values that have data)."""
    return {
        "name": name,
        "field": meas(measure),
        "type": "Advanced",
        "filter": {
            "Version": 2,
            "From": [{"Name": "m", "Entity": "_Measures", "Type": 0}],
            "Where": [{"Condition": {"Not": {"Expression": {"Comparison": {
                "ComparisonKind": 0,
                "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": measure}},
                "Right": {"Literal": {"Value": "null"}}}}}}}]}}


def equals_filter(name, entity, prop, literal):
    return {
        "name": name,
        "field": col(entity, prop),
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "d", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}}],
                "Values": [[{"Literal": {"Value": literal}}]]}}}]}}


# --------------------------------------------------------------------------------------
# Visual builders
# --------------------------------------------------------------------------------------
NO_CHROME = {  # visual container: transparent, no title/border (the background image draws the panel)
    "background": props(show=lit("false")),
    "border": props(show=lit("false")),
    "title": props(show=lit("false")),
    "dropShadow": props(show=lit("false")),
    "padding": props(top=lit("0D"), bottom=lit("0D"), left=lit("0D"), right=lit("0D")),
}


def container(name, x, y, w, h, z, visual, filters=None):
    out = {
        "$schema": f"{SCHEMA}/item/report/definition/visualContainer/2.13.0/schema.json",
        "name": name,
        "position": {"x": x, "y": y, "z": z, "width": w, "height": h, "tabOrder": z},
        "visual": visual,
    }
    if filters:
        out["filterConfig"] = {"filters": filters}
    return out


def bar_chart(name, box, category, measure, fill, z, top_n=None, horizontal=True, sort_by_category=False):
    x, y, w, h = box
    sort_field = category if sort_by_category else meas(measure)
    visual = {
        "visualType": "clusteredBarChart" if horizontal else "clusteredColumnChart",
        "query": {
            "queryState": {"Category": {"projections": [projection(category)]},
                           "Y": {"projections": [projection(meas(measure))]}},
            "sortDefinition": {"sort": [{"field": sort_field,
                                         "direction": "Ascending" if sort_by_category else "Descending"}],
                               "isDefaultSort": True},
        },
        "objects": {
            "dataPoint": props(fill=colour(fill)),
            # Horizontal bars: exact values at the bar ends. Columns (seasons): value axis instead of labels.
            "labels": props(show=lit("true" if horizontal else "false"), color=colour(TEXT), fontSize=lit("9D"),
                            labelDisplayUnits=lit("1D")),
            "categoryAxis": props(show=lit("true"), showAxisTitle=lit("false"), labelColor=colour(TEXT),
                                  fontSize=lit("9D" if horizontal else "8D"),
                                  innerPadding=lit("30L" if horizontal else "28L"),
                                  preferredCategoryWidth=lit("12D"), maxMarginFactor=lit("45L"), outerPadding=lit("4L"),
                                  concatenateLabels=lit("false")),
            "valueAxis": props(show=lit("false" if horizontal else "true"), showAxisTitle=lit("false"),
                               gridlineShow=lit("false" if horizontal else "true"), gridlineColor=colour("#1E2935"),
                               labelColor=colour(TEXT_3), fontSize=lit("8D"), labelDisplayUnits=lit("1000D")),
            "legend": props(show=lit("false")),
        },
        "visualContainerObjects": NO_CHROME,
        "drillFilterOtherVisuals": True,
    }
    filters = None
    if top_n:
        cat_kind = "Column" if "Column" in category else "Measure"
        entity = category[cat_kind]["Expression"]["SourceRef"]["Entity"]
        prop = category[cat_kind]["Property"]
        filters = [topn_filter(f"{name}_topn", entity, prop, measure, top_n)]
    return container(name, x, y, w, h, z, visual, filters)


# Font stacks as Power BI stores them in visual formatting ("DIN" is Power BI's web font wf_standard-font).
FONTS = {
    "DIN": "'wf_standard-font, helvetica, arial, sans-serif'",
    "Segoe UI": "'''Segoe UI'', wf_segoe-ui_normal, helvetica, arial, sans-serif'",
    "Segoe UI Semibold": "'''Segoe UI Semibold'', wf_segoe-ui_semibold, helvetica, arial, sans-serif'",
}


def card(name, box, measure, z, font_size, color, font="DIN"):
    x, y, w, h = box
    visual = {
        "visualType": "card",
        "query": {"queryState": {"Values": {"projections": [projection(meas(measure))]}}},
        "objects": {
            "labels": props(color=colour(color), fontSize=lit(f"{font_size}D"), fontFamily=lit(FONTS[font]),
                            labelDisplayUnits=lit("1D")),
            "categoryLabels": props(show=lit("false")),
        },
        "visualContainerObjects": NO_CHROME,
        "drillFilterOtherVisuals": True,
    }
    return container(name, x, y, w, h, z, visual)


def slicer(name, box, field, z, filters):
    x, y, w, h = box
    visual = {
        "visualType": "slicer",
        "query": {"queryState": {"Values": {"projections": [projection(field)]}}},
        "objects": {
            "data": props(mode=lit("'Dropdown'")),
            "header": props(show=lit("false")),
            "items": props(fontColor=colour(TEXT), background=colour(PANEL), textSize=lit("10D")),
            "selection": props(selectAllCheckboxEnabled=lit("true")),
        },
        "visualContainerObjects": NO_CHROME,
        "drillFilterOtherVisuals": True,
    }
    return container(name, x, y, w, h, z, visual, filters)


def nav_button(target, index, z):
    x = TAB_X0 + index * (TAB_W + TAB_GAP)
    no_outline = {"show": lit("false"), "transparency": lit("100D"), "weight": lit("0D")}
    visual = {
        "visualType": "actionButton",
        "objects": {
            "icon": [{"properties": {"shapeType": lit("'blank'")}, "selector": {"id": "default"}}],
            "fill": [{"properties": {"show": lit("false")}, "selector": {"id": "default"}},
                     {"properties": {"show": lit("true"), "fillColor": colour("#FFFFFF"),
                                     "transparency": lit("92D")}, "selector": {"id": "hover"}}],
            "outline": [{"properties": no_outline}]
                       + [{"properties": no_outline, "selector": {"id": state}} for state in ("default", "hover", "press")],
        },
        "visualContainerObjects": {
            **NO_CHROME,
            "visualLink": props(show=lit("true"), type=lit("'PageNavigation'"),
                                navigationSection=lit(f"'{target}'")),
        },
    }
    return container(f"nav_{target}", x, TAB_Y, TAB_W, TAB_H, z, visual)


# --------------------------------------------------------------------------------------
# Page layouts
# --------------------------------------------------------------------------------------
ICONS = {  # 24x24 stroke icons
    "ball": "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M12 7.5l3.6 2.6-1.4 4.2H9.8L8.4 10.1zM12 3v4.5M15.6 10.1l4.9-1.6"
            "M14.2 14.3l3 4M9.8 14.3l-3 4M8.4 10.1L3.5 8.5",
    "assist": "M4 18c3-7 8-10 15-10M15 4l4 4-4 4",
    "player": "M12 4.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7M5 20c1.4-4 4-6 7-6s5.6 2 7 6",
    "club": "M12 3l7 3v5c0 4.5-3 8-7 10c-4-2-7-5.5-7-10V6z",
}


def overview_layout():
    """Returns (background panels for the HTML, visuals for Power BI)."""
    panels, visuals, z = [], [], 1000

    # Slicers (title row, right side)
    slicer_specs = [
        ("Season", col("DimSeason", "Season"), []),
        ("Competition", col("DimCompetition", "Competition"), []),
        ("League", col("DimLeague", "League Label"), []),
        ("Club", col("DimClub", "Club"), [equals_filter("slc_club_tracked", "DimClub", "IsTracked", "true")]),
    ]
    for i, (label, field, extra) in enumerate(slicer_specs):
        x, y, w, h = 632 + i * 158, 78, 150, 54
        panels.append(dict(kind="slicer", x=x, y=y, w=w, h=h, label=label.upper()))
        filters = [not_blank_filter(f"slc_{label.lower()}_hasdata", "Appearances")] + extra
        visuals.append(slicer(f"slc_{label.lower()}", (x + 3, y + 17, w - 6, h - 19), field, z, filters)); z += 1

    # KPI tiles
    kpis = [("TOTAL GOALS", "Goals", "Goals Subtitle", GREEN, "ball"),
            ("TOTAL ASSISTS", "Assists", "Assists Subtitle", BLUE, "assist"),
            ("PLAYERS", "Players", "Players Subtitle", AMBER, "player"),
            ("CLUBS", "Clubs", "Clubs Subtitle", PINK, "club")]
    for i, (label, measure, subtitle, accent, icon) in enumerate(kpis):
        x, y, w, h = 24 + i * 311, 140, 299, 92
        panels.append(dict(kind="kpi", x=x, y=y, w=w, h=h, label=label, accent=accent, icon=icon))
        tx, tw = x + 80, w - 96
        visuals.append(card(f"kpi_{measure.lower()}", (tx, y + 21, tw, 40), measure, z, 22, "#F2F6F9")); z += 1
        visuals.append(card(f"kpi_{measure.lower()}_sub", (tx, y + 58, tw, 22), subtitle, z, 9, TEXT_2,
                            font="Segoe UI")); z += 1

    # Middle row
    mid = [(24, 402, "TOP 10 GOAL SCORERS", "Ranked by goals in the current selection",
            lambda b: bar_chart("top_scorers", b, col("DimPlayer", "Player"), "Goals", GREEN, 0, top_n=10)),
           (438, 402, "TOP 10 ASSIST PROVIDERS", "Ranked by assists in the current selection",
            lambda b: bar_chart("top_assists", b, col("DimPlayer", "Player"), "Assists", BLUE, 0, top_n=10)),
           (852, 404, "GOALS BY SEASON", "Goals per season in the current selection",
            lambda b: bar_chart("goals_by_season", b, col("DimSeason", "Season Short"), "Goals", GREEN, 0,
                                horizontal=False, sort_by_category=True))]
    # Power BI keeps each bar at least one label tall (about 19 px), so ten bars need about 200 px of chart.
    for x, w, title, sub, build in mid:
        y, h = 244, 280
        panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title=title, sub=sub))
        v = build((x + 8, y + 46, w - 16, h - 52)); v["position"]["z"] = v["position"]["tabOrder"] = z; z += 1
        visuals.append(v)

    # Bottom row
    bottom = [(24, "GOALS BY COMPETITION", "Top 5 competitions by goals",
               lambda b: bar_chart("goals_by_competition", b, col("DimCompetition", "Competition"), "Goals",
                                   GREEN, 0, top_n=5)),
              (646, "PLAYERS BY POSITION", "Players with at least one appearance",
               lambda b: bar_chart("players_by_position", b, col("DimPlayer", "Position"), "Players", AMBER, 0))]
    for x, title, sub, build in bottom:
        y, w, h = 536, 610, 168
        panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title=title, sub=sub, inline=True))
        v = build((x + 8, y + 38, w - 16, h - 42)); v["position"]["z"] = v["position"]["tabOrder"] = z; z += 1
        visuals.append(v)

    # Header chip: season range of the selection
    visuals.append(card("season_range", (CHIP["x"] + 6, CHIP["y"] - 1, CHIP["w"] - 12, CHIP["h"] - 6),
                        "Season Range", z, 9, TEXT_2, font="Segoe UI")); z += 1
    return panels, visuals


LAYOUTS = {"overview": overview_layout}
PAGE_TITLES = {"overview": "Football Overview", "clubs": "Club Analytics", "players": "Player Analytics",
               "transfers": "Transfer Market", "market": "Market Intelligence"}


# --------------------------------------------------------------------------------------
# Background images
# --------------------------------------------------------------------------------------
def background_html(page_id, panels):
    idx = [p for p, _ in PAGES].index(page_id)
    tabs = []
    for i, (pid, label) in enumerate(PAGES):
        x = TAB_X0 + i * (TAB_W + TAB_GAP)
        active = pid == page_id
        style = (f"left:{x}px;top:{TAB_Y}px;width:{TAB_W}px;height:{TAB_H}px;"
                 + (f"background:{GREEN}26;border-color:{GREEN};color:#F2F6F9" if active else f"color:{TEXT_2}"))
        tabs.append(f'<div class="tab" style="{style}">{label.upper()}</div>')
    body = []
    for p in panels:
        box = f"left:{p['x']}px;top:{p['y']}px;width:{p['w']}px;height:{p['h']}px"
        if p["kind"] == "panel":
            sub_class = "psub inline" if p.get("inline") else "psub"
            body.append(f'<div class="panel" style="{box}"><div class="ptitle">{p["title"]}</div>'
                        f'<div class="{sub_class}">{p["sub"]}</div></div>')
        elif p["kind"] == "kpi":
            icon = (f'<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{p["accent"]}" '
                    f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS[p["icon"]]}"/></svg>')
            body.append(f'<div class="panel" style="{box}">'
                        f'<div class="kicon" style="background:{p["accent"]}26">{icon}</div>'
                        f'<div class="klabel">{p["label"]}</div>'
                        f'<div class="kbar" style="background:{p["accent"]}"></div></div>')
        elif p["kind"] == "slicer":
            body.append(f'<div class="slicer" style="{box}"><div class="slabel">{p["label"]}</div></div>')
    if not panels:
        body.append(f'<div class="soon"><div class="soon1">{PAGE_TITLES[page_id]}</div>'
                    f'<div class="soon2">This page is being built next.</div></div>')
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Inter:wght@400;500;600&display=block" rel="stylesheet">
<style>
html,body{{margin:0;width:{W}px;height:{H}px;overflow:hidden;background:{BG};font-family:Inter,'Segoe UI',sans-serif;color:{TEXT}}}
.cond{{font-family:'Barlow Condensed',sans-serif}}
.header{{position:absolute;left:0;top:0;width:{W}px;height:64px;background:{HEADER};border-bottom:1px solid #1A2430}}
.logo{{position:absolute;left:24px;top:12px;width:40px;height:40px;border-radius:9px;background:{GREEN}26;border:1px solid {GREEN};box-sizing:border-box;display:flex;align-items:center;justify-content:center}}
.brand{{position:absolute;left:76px;top:13px}}
.brand1{{font-family:'Barlow Condensed';font-weight:700;font-size:23px;letter-spacing:.05em;line-height:1}}
.brand2{{font-size:11px;color:{TEXT_3};margin-top:3px}}
.tab{{position:absolute;box-sizing:border-box;border:1px solid transparent;border-radius:7px;display:flex;align-items:center;justify-content:center;font-family:'Barlow Condensed';font-weight:600;font-size:15px;letter-spacing:.08em}}
.chip{{position:absolute;left:{CHIP['x']}px;top:{CHIP['y']}px;width:{CHIP['w']}px;height:{CHIP['h']}px;box-sizing:border-box;border:1px solid #243040;border-radius:999px}}
.eyebrow{{position:absolute;left:24px;top:84px;font-size:11px;font-weight:600;letter-spacing:.14em;color:{GREEN}}}
.title{{position:absolute;left:24px;top:99px;font-family:'Barlow Condensed';font-weight:700;font-size:28px;letter-spacing:.02em;line-height:1}}
.panel{{position:absolute;box-sizing:border-box;background:{PANEL};border:1px solid {PANEL_BORDER};border-radius:10px;overflow:hidden}}
.ptitle{{position:absolute;left:16px;top:12px;font-family:'Barlow Condensed';font-weight:600;font-size:17px;letter-spacing:.06em}}
.psub{{position:absolute;left:16px;top:33px;font-size:10px;color:{TEXT_3}}}
.psub.inline{{left:auto;right:16px;top:17px}}
.kicon{{position:absolute;left:20px;top:24px;width:44px;height:44px;border-radius:10px;display:flex;align-items:center;justify-content:center}}
.klabel{{position:absolute;left:80px;right:16px;top:13px;text-align:center;font-size:11px;font-weight:600;letter-spacing:.12em;color:{TEXT_2}}}
.kbar{{position:absolute;left:0;right:0;bottom:0;height:2px;opacity:.9}}
.slicer{{position:absolute;box-sizing:border-box;background:{PANEL};border:1px solid #223042;border-radius:7px}}
.slabel{{position:absolute;left:12px;top:5px;font-size:9px;letter-spacing:.12em;color:{TEXT_3}}}
.soon{{position:absolute;left:0;right:0;top:300px;text-align:center}}
.soon1{{font-family:'Barlow Condensed';font-weight:700;font-size:40px;letter-spacing:.03em}}
.soon2{{font-size:13px;color:{TEXT_3};margin-top:8px}}
</style></head><body>
<div class="header">
  <div class="logo"><svg width="26" height="26" viewBox="0 0 26 26" fill="none" stroke="{GREEN}" stroke-width="1.6"><rect x="2" y="5" width="22" height="16" rx="1.5"/><line x1="13" y1="5" x2="13" y2="21"/><circle cx="13" cy="13" r="3.2"/><rect x="2" y="9.5" width="3.5" height="7"/><rect x="20.5" y="9.5" width="3.5" height="7"/></svg></div>
  <div class="brand"><div class="brand1">BALL <span style="color:{GREEN}">KNOWLEDGE</span></div><div class="brand2">Advanced Football Analytics Platform</div></div>
  {''.join(tabs)}
  <div class="chip"></div>
</div>
<div class="eyebrow">PAGE {idx + 1} OF {len(PAGES)} · {PAGES[idx][1].upper()}</div>
<div class="title">{PAGE_TITLES[page_id]}</div>
{''.join(body)}
</body></html>"""


def render_png(html, out_png):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "bg.html"
        src.write_text(html, encoding="utf-8")
        subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2", f"--window-size={W},{H}",
                        "--virtual-time-budget=8000", f"--screenshot={out_png}", src.as_uri()],
                       check=True, capture_output=True, timeout=120)
    if not Path(out_png).exists():
        raise RuntimeError(f"Edge did not write {out_png}")


# --------------------------------------------------------------------------------------
# Theme
# --------------------------------------------------------------------------------------
def theme():
    solid = lambda c: {"solid": {"color": c}}
    return {
        "name": "Ball Knowledge",
        "dataColors": [GREEN, BLUE, AMBER, PINK, "#8C6BD9", "#2BB3B0", "#9AA6B2", "#E07B53"],
        "background": BG, "foreground": TEXT, "tableAccent": GREEN,
        "good": GREEN, "neutral": AMBER, "bad": PINK,
        "maximum": GREEN, "center": AMBER, "minimum": PINK,
        "textClasses": {
            "callout": {"fontFace": "DIN", "fontSize": 24, "color": "#F2F6F9"},
            "title": {"fontFace": "Segoe UI Semibold", "fontSize": 12, "color": TEXT},
            "header": {"fontFace": "Segoe UI Semibold", "fontSize": 12, "color": TEXT},
            "label": {"fontFace": "Segoe UI", "fontSize": 9, "color": TEXT},
        },
        "visualStyles": {
            "*": {"*": {
                "background": [{"show": False}],
                "border": [{"show": False}],
                "dropShadow": [{"show": False}],
                "visualTooltip": [{"background": solid(PANEL), "titleFontColor": solid(TEXT_2),
                                   "valueFontColor": solid(TEXT), "fontSize": 10}],
                "visualHeader": [{"background": solid(PANEL), "foreground": solid(TEXT_2),
                                  "border": solid(PANEL_BORDER), "transparency": 0}],
                "categoryAxis": [{"labelColor": solid(TEXT), "fontSize": 9, "showAxisTitle": False,
                                  "gridlineShow": False}],
                "valueAxis": [{"labelColor": solid(TEXT_3), "fontSize": 9, "showAxisTitle": False,
                               "gridlineColor": solid("#1E2935")}],
                "labels": [{"color": solid(TEXT), "fontSize": 9}],
                "legend": [{"labelColor": solid(TEXT)}],
            }},
            "page": {"*": {
                "outspace": [{"color": solid("#070B10")}],
                "background": [{"color": solid(BG), "transparency": 0}],
            }},
            "slicer": {"*": {
                "items": [{"fontColor": solid(TEXT), "background": solid(PANEL), "textSize": 10}],
                "header": [{"show": False}],
            }},
        },
    }


# --------------------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------------------
def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def find_base_theme():
    """Locate the base theme inside Power BI Desktop (Store install first, then the classic installer)."""
    roots = []
    try:  # The WindowsApps folder cannot be listed, so ask Windows where the Store app lives.
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-AppxPackage -Name Microsoft.MicrosoftPowerBIDesktop).InstallLocation"],
                             capture_output=True, text=True, timeout=60).stdout.strip()
        if out:
            roots.append(Path(out.splitlines()[-1]))
    except (OSError, subprocess.SubprocessError):
        pass
    roots.append(Path(r"C:\Program Files\Microsoft Power BI Desktop"))
    for root in roots:
        candidate = root / "bin" / "WebView2Resources" / "minerva" / "sharedresources" / "BaseThemes" / f"{BASE_THEME}.json"
        if candidate.exists():
            return candidate
    return None


def build():
    keep_theme = RES / "SharedResources" / "BaseThemes" / f"{BASE_THEME}.json"
    saved_base = keep_theme.read_bytes() if keep_theme.exists() else None
    if DEF.exists():
        shutil.rmtree(DEF)
    if RES.exists():
        shutil.rmtree(RES)

    # Base theme (shipped with Power BI Desktop)
    keep_theme.parent.mkdir(parents=True, exist_ok=True)
    src = find_base_theme()
    if src:
        shutil.copyfile(src, keep_theme)
    elif saved_base:
        keep_theme.write_bytes(saved_base)
    else:
        raise SystemExit(f"Base theme {BASE_THEME}.json not found (install Power BI Desktop).")

    registered = RES / "RegisteredResources"
    write_json(registered / "BallKnowledge.json", theme())
    items = [{"name": "BallKnowledge.json", "path": "BallKnowledge.json", "type": "CustomTheme"}]

    page_names = []
    for page_id, display in PAGES:
        panels, visuals = LAYOUTS[page_id]() if page_id in LAYOUTS else ([], [])
        png = f"bg_{page_id}.png"
        render_png(background_html(page_id, panels), registered / png)
        items.append({"name": png, "path": png, "type": "Image"})

        # navigation buttons (all tabs except the current page)
        z = 5000
        for i, (target, _) in enumerate(PAGES):
            if target != page_id:
                visuals.append(nav_button(target, i, z)); z += 1

        page_dir = DEF / "pages" / page_id
        write_json(page_dir / "page.json", {
            "$schema": f"{SCHEMA}/item/report/definition/page/2.1.0/schema.json",
            "name": page_id,
            "displayName": display,
            "displayOption": "FitToPage",
            "height": H,
            "width": W,
            "objects": {
                "background": props(
                    image={"image": {"name": lit(f"'{png}'"),
                                     "url": {"expr": {"ResourcePackageItem": {
                                         "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": png}}},
                                     "scaling": lit("'Fit'")}},
                    transparency=lit("0D")),
                "outspace": props(color=colour("#070B10")),
            },
        })
        for v in visuals:
            write_json(page_dir / "visuals" / v["name"] / "visual.json", v)
        page_names.append(page_id)

    write_json(DEF / "pages" / "pages.json", {
        "$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder": page_names,
        "activePageName": page_names[0],
    })
    write_json(DEF / "version.json", {
        "$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json",
        "version": "2.0.0",
    })
    version_at_import = {"visual": "2.13.0", "report": "3.3.0", "page": "2.1.0"}
    write_json(DEF / "report.json", {
        "$schema": f"{SCHEMA}/item/report/definition/report/3.3.0/schema.json",
        "themeCollection": {
            "baseTheme": {"name": BASE_THEME, "reportVersionAtImport": version_at_import, "type": "SharedResources"},
            "customTheme": {"name": "BallKnowledge.json", "reportVersionAtImport": version_at_import,
                            "type": "RegisteredResources"},
        },
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources",
             "items": [{"name": BASE_THEME, "path": f"BaseThemes/{BASE_THEME}.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources", "items": items},
        ],
    })

    # Item files (written once; logicalIds stay stable after that)
    write_json(REPORT / "definition.pbir", {
        "$schema": f"{SCHEMA}/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byPath": {"path": "../Ball Knowledge.SemanticModel"}},
    })
    for folder, kind in ((REPORT, "Report"), (MODEL, "SemanticModel")):
        platform = folder / ".platform"
        if not platform.exists():
            write_json(platform, {
                "$schema": f"{SCHEMA}/gitIntegration/platformProperties/2.0.0/schema.json",
                "metadata": {"type": kind, "displayName": "Ball Knowledge"},
                "config": {"version": "2.0", "logicalId": str(uuid.uuid4())},
            })
    pbism = MODEL / "definition.pbism"
    if not pbism.exists():
        write_json(pbism, {
            "$schema": f"{SCHEMA}/item/semanticModel/definitionProperties/1.0.0/schema.json",
            "version": "4.0",
            "settings": {},
        })
    write_json(ROOT / "Ball Knowledge.pbip", {
        "$schema": f"{SCHEMA}/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0",
        "artifacts": [{"report": {"path": "Ball Knowledge.Report"}}],
        "settings": {"enableAutoRecovery": True},
    })
    print(f"Built {len(page_names)} pages into {REPORT}")


def check(schema_root):
    """Validate every JSON file that declares a $schema against Microsoft's published schemas (local copy)."""
    import jsonschema
    from referencing import Registry, Resource

    def retrieve(uri):
        rel = uri.replace(SCHEMA + "/", "").split("#")[0]
        return Resource.from_contents(json.loads((Path(schema_root) / rel).read_text(encoding="utf-8")))

    registry = Registry(retrieve=retrieve)
    files = [p for p in ROOT.rglob("*") if p.suffix in (".json", ".pbir", ".pbism", ".pbip") or p.name == ".platform"]
    errors = 0
    for path in files:
        if "StaticResources" in path.parts:
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        uri = doc.get("$schema")
        if not uri:
            continue
        schema = retrieve(uri).contents
        validator = jsonschema.validators.validator_for(schema)(schema, registry=registry)
        for err in sorted(validator.iter_errors(doc), key=lambda e: list(e.path)):
            errors += 1
            print(f"{path.relative_to(ROOT)}: {'/'.join(map(str, err.path))}: {err.message[:300]}")
    print(f"Schema check: {len(files)} files, {errors} errors")
    return errors


if __name__ == "__main__":
    build()
    if "--check" in sys.argv:
        root = sys.argv[sys.argv.index("--check") + 1] if len(sys.argv) > sys.argv.index("--check") + 1 else None
        sys.exit(1 if check(root) else 0)
