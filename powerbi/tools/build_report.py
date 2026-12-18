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


def column_not_blank_filter(name, entity, prop):
    """Visual-level filter: entity[prop] is not blank."""
    return {
        "name": name,
        "field": col(entity, prop),
        "type": "Advanced",
        "filter": {
            "Version": 2,
            "From": [{"Name": "d", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": {"Not": {"Expression": {"Comparison": {
                "ComparisonKind": 0,
                "Left": {"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}},
                "Right": {"Literal": {"Value": "null"}}}}}}}]}}


def at_least_filter(name, entity, prop, literal):
    """Visual-level filter entity[prop] >= literal (literal like "2011L")."""
    return {
        "name": name,
        "field": col(entity, prop),
        "type": "Advanced",
        "filter": {
            "Version": 2,
            "From": [{"Name": "d", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": {"Comparison": {
                "ComparisonKind": 2,
                "Left": {"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}},
                "Right": {"Literal": {"Value": literal}}}}}]}}


def at_most_filter(name, entity, prop, literal):
    """Visual-level filter entity[prop] <= literal."""
    f = at_least_filter(name, entity, prop, literal)
    f["filter"]["Where"][0]["Condition"]["Comparison"]["ComparisonKind"] = 4
    return f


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
    # "Visual action buttons": when shown, Power BI reserves a strip at the top of the visual and pushes the content
    # down, so photos, tables and dropdowns would no longer line up with the frames drawn in the background.
    "actionButtonSection": props(show=lit("false")),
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


def bar_chart(name, box, category, measure, fill, z, top_n=None, horizontal=True, sort_by_category=False,
              units="1000D", filters=None, label_units="1D", label_precision=None):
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
                            labelDisplayUnits=lit(label_units),
                            **({"labelPrecision": lit(f"{label_precision}L")} if label_precision is not None else {})),
            "categoryAxis": props(show=lit("true"), showAxisTitle=lit("false"), labelColor=colour(TEXT),
                                  fontSize=lit("9D" if horizontal else "8D"),
                                  innerPadding=lit("30L" if horizontal else "28L"),
                                  preferredCategoryWidth=lit("12D"), maxMarginFactor=lit("45L"), outerPadding=lit("4L"),
                                  concatenateLabels=lit("false")),
            "valueAxis": props(show=lit("false" if horizontal else "true"), showAxisTitle=lit("false"),
                               gridlineShow=lit("false" if horizontal else "true"), gridlineColor=colour("#1E2935"),
                               labelColor=colour(TEXT_3), fontSize=lit("8D"), labelDisplayUnits=lit(units)),
            "legend": props(show=lit("false")),
        },
        "visualContainerObjects": NO_CHROME,
        "drillFilterOtherVisuals": True,
    }
    filters = list(filters or [])
    if top_n:
        cat_kind = "Column" if "Column" in category else "Measure"
        entity = category[cat_kind]["Expression"]["SourceRef"]["Entity"]
        prop = category[cat_kind]["Property"]
        filters.insert(0, topn_filter(f"{name}_topn", entity, prop, measure, top_n))
    return container(name, x, y, w, h, z, visual, filters or None)


# Font stacks as Power BI stores them in visual formatting ("DIN" is Power BI's web font wf_standard-font).
FONTS = {
    "DIN": "'wf_standard-font, helvetica, arial, sans-serif'",
    "Segoe UI": "'''Segoe UI'', wf_segoe-ui_normal, helvetica, arial, sans-serif'",
    "Segoe UI Semibold": "'''Segoe UI Semibold'', wf_segoe-ui_semibold, helvetica, arial, sans-serif'",
}


def card(name, box, measure, z, font_size, color, font="DIN", filters=None):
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
    return container(name, x, y, w, h, z, visual, filters)


def in_filter(entity, prop, literal):
    """Filter expression 'entity[prop] = literal' (also the stored selection of a slicer)."""
    return {
        "Version": 2,
        "From": [{"Name": "d", "Entity": entity, "Type": 0}],
        "Where": [{"Condition": {"In": {
            "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}}],
            "Values": [[{"Literal": {"Value": literal}}]]}}}]}


# Space Power BI leaves above a dropdown. 0 now that the "visual action buttons" strip is switched off (NO_CHROME);
# with that strip shown the dropdown sat 24 px lower.
SLICER_TOP_GAP = 0


def slicer(name, box, field, z, filters, single=False, search=False, default=None, font_size=10, surface=PANEL):
    """Dropdown slicer. box: where the dropdown box itself should appear. single: exactly one item can be picked.
    search: search box in the dropdown. default: (entity, prop, literal) selected when the report opens.
    surface: colour behind the dropdown (its own border is drawn in that colour, so only the background box shows)."""
    x, y, w, h = box
    y, h = y - SLICER_TOP_GAP, h + SLICER_TOP_GAP
    objects = {
        "data": props(mode=lit("'Dropdown'")),
        "header": props(show=lit("false")),
        "dropdown": props(borderColor=colour(surface), iconColor=colour(TEXT_2)),
        "items": props(fontColor=colour(TEXT), background=colour(PANEL), textSize=lit(f"{font_size}D")),
        "selection": (props(selectAllCheckboxEnabled=lit("false"), singleSelect=lit("true"),
                            strictSingleSelect=lit("true")) if single
                      else props(selectAllCheckboxEnabled=lit("true"))),
    }
    general = {}
    if search:
        general["selfFilterEnabled"] = lit("true")
    if default:
        general["filter"] = {"filter": in_filter(*default)}
    if general:
        objects["general"] = [{"properties": general}]
    visual = {
        "visualType": "slicer",
        "query": {"queryState": {"Values": {"projections": [projection(field)]}}},
        "objects": objects,
        "visualContainerObjects": NO_CHROME,
        "drillFilterOtherVisuals": True,
    }
    return container(name, x, y, w, h, z, visual, filters)


def image(name, box, measure, z, radius=0):
    """Image visual whose address comes from a measure (dataCategory ImageUrl), e.g. a player photo."""
    x, y, w, h = box
    visual = {
        "visualType": "image",
        "objects": {
            "image": props(sourceType=lit("'imageUrl'"), sourceUrl={"expr": meas(measure)}, fit=lit("'Fit'"),
                           cornerRadius=lit(f"{radius}L")),
            "imageScaling": props(imageScalingType=lit("'Fit'")),
        },
        "visualContainerObjects": NO_CHROME,
    }
    return container(name, x, y, w, h, z, visual)


def fx_colour(measure):
    """Colour taken from a measure that returns a hex code (conditional formatting by field value)."""
    return {"solid": {"color": {"expr": meas(measure)}}}


def h2h_table(name, box, z):
    """Head-to-head table: Player 1 value | stat | Player 2 value; the leader's cell is tinted."""
    x, y, w, h = box
    side = 120
    cols = [(meas("Player 1 Stat"), "PLAYER 1", "Player 1 Stat Highlight", side),
            (col("Compare Stat", "Stat"), "STAT", None, w - 2 * side - 8),
            (meas("Player 2 Stat"), "PLAYER 2", "Player 2 Stat Highlight", side)]
    projections, values, formatting, widths = [], [
        {"properties": {"fontColor": colour(TEXT), "backColorPrimary": colour(PANEL),
                        "backColorSecondary": colour(PANEL), "fontSize": lit("10D")}}], [], []
    for field, label, highlight, width in cols:
        proj = projection(field)
        proj["displayName"] = label
        projections.append(proj)
        ref = proj["queryRef"]
        formatting.append({"properties": {"alignment": lit("'Center'"), "styleHeader": lit("true"),
                                          "styleValues": lit("true")}, "selector": {"metadata": ref}})
        widths.append({"properties": {"value": lit(f"{width}D")}, "selector": {"metadata": ref}})
        if highlight:
            values.append({"properties": {"backColor": fx_colour(highlight)},
                           "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": ref}})
        else:
            values.append({"properties": {"fontColor": colour(TEXT_2)}, "selector": {"metadata": ref}})
    visual = {
        "visualType": "tableEx",
        "query": {
            "queryState": {"Values": {"projections": projections}},
            "sortDefinition": {"sort": [{"field": col("Compare Stat", "Stat"), "direction": "Ascending"}],
                               "isDefaultSort": True},
        },
        "objects": {
            "grid": props(gridHorizontal=lit("true"), gridHorizontalColor=colour(PANEL_BORDER),
                          gridHorizontalWeight=lit("1D"), gridVertical=lit("false"), rowPadding=lit("1D"),
                          textSize=lit("10D"), outlineColor=colour(PANEL_BORDER)),
            "columnHeaders": props(fontColor=colour(TEXT_3), backColor=colour(PANEL), fontSize=lit("9D"),
                                   fontFamily=lit(FONTS["Segoe UI Semibold"]), outlineStyle=lit("0D")),
            "values": values,
            "columnFormatting": formatting,
            "columnWidth": widths,
            "total": props(totals=lit("false")),
        },
        # no "visual action buttons": Power BI otherwise reserves a row above the table for Sort/Filter buttons
        "visualContainerObjects": {**NO_CHROME, "actionButtonSection": props(show=lit("false"))},
        "drillFilterOtherVisuals": True,
    }
    return container(name, x, y, w, h, z, visual)


def series_chart(name, box, category, series, z, kind="column", units="1D", labels=False, top_n=None,
                 label_units="1000000D", scalar_axis=False):
    """Chart with one series per measure: series = [(measure, colour, display name), ...].
    kind: column, bar (horizontal) or line. top_n: (entity, column, measure, n) keeps the top n categories."""
    x, y, w, h = box
    projections = []
    for measure, _, label in series:
        proj = projection(meas(measure))
        proj["displayName"] = label
        projections.append(proj)
    objects = {
        "dataPoint": [{"properties": {"fill": colour(c)}, "selector": {"metadata": f"_Measures.{m}"}}
                      for m, c, _ in series],
        "labels": props(show=lit("true" if labels else "false"), color=colour(TEXT), fontSize=lit("8D"),
                        labelDisplayUnits=lit(label_units), labelPrecision=lit("0L")),
        "categoryAxis": props(show=lit("true"), showAxisTitle=lit("false"), labelColor=colour(TEXT), fontSize=lit("8D"),
                              concatenateLabels=lit("false")),
        "valueAxis": props(show=lit("false" if kind == "bar" else "true"), showAxisTitle=lit("false"),
                           gridlineShow=lit("false" if kind == "bar" else "true"),
                           gridlineColor=colour("#1E2935"), labelColor=colour(TEXT_3), fontSize=lit("8D"),
                           labelDisplayUnits=lit(units)),
        "legend": props(show=lit("false")),
    }
    if kind == "line":
        objects["lineStyles"] = props(strokeWidth=lit("2D"), showMarker=lit("true"), markerSize=lit("4D"),
                                      markerShape=lit("'circle'"))
        if scalar_axis:
            objects["categoryAxis"][0]["properties"]["axisType"] = lit("'Scalar'")
    elif kind == "bar":
        objects["categoryAxis"][0]["properties"].update(innerPadding=lit("22L"), maxMarginFactor=lit("40L"),
                                                         fontSize=lit("9D"))
    else:
        objects["categoryAxis"][0]["properties"].update(innerPadding=lit("24L"))
    # bars: biggest first (by the first series); columns and lines: in category order
    sort = ({"field": meas(series[0][0]), "direction": "Descending"} if kind == "bar"
            else {"field": category, "direction": "Ascending"})
    visual = {
        "visualType": {"line": "lineChart", "bar": "clusteredBarChart"}.get(kind, "clusteredColumnChart"),
        "query": {
            "queryState": {"Category": {"projections": [projection(category)]}, "Y": {"projections": projections}},
            "sortDefinition": {"sort": [sort], "isDefaultSort": True},
        },
        "objects": objects,
        "visualContainerObjects": NO_CHROME,
        "drillFilterOtherVisuals": True,
    }
    filters = [topn_filter(f"{name}_topn", *top_n)] if top_n else None
    return container(name, x, y, w, h, z, visual, filters)


def ranked_table(name, box, cols, sort_measure, top_n, z, image_size=18, row_padding=2):
    """Top N table. cols: dicts with field, label, width, align and optional bar (data bar colour) and units
    (display units for a measure column). top_n: (entity, column, rank measure, n) for the visual Top N filter."""
    x, y, w, h = box
    projections, formatting, widths = [], [], []
    for c in cols:
        proj = projection(c["field"])
        proj["displayName"] = c["label"]
        projections.append(proj)
        ref = proj["queryRef"]
        props_ = {"alignment": lit(f"'{c.get('align', 'Left')}'"), "styleHeader": lit("true"), "styleValues": lit("true")}
        if c.get("units"):
            props_.update(labelDisplayUnits=lit(c["units"]), labelPrecision=lit(f"{c.get('precision', 1)}L"))
        if c.get("bar"):
            props_["dataBars"] = {"positiveColor": colour(c["bar"]), "negativeColor": colour(PINK),
                                  "axisColor": colour(PANEL), "reverseDirection": lit("false"), "hideText": lit("false")}
        formatting.append({"properties": props_, "selector": {"metadata": ref}})
        widths.append({"properties": {"value": lit(f"{c['width']}D")}, "selector": {"metadata": ref}})
    visual = {
        "visualType": "tableEx",
        "query": {
            "queryState": {"Values": {"projections": projections}},
            "sortDefinition": {"sort": [{"field": meas(sort_measure), "direction": "Descending"}], "isDefaultSort": True},
        },
        "objects": {
            "grid": props(gridHorizontal=lit("true"), gridHorizontalColor=colour(PANEL_BORDER),
                          gridHorizontalWeight=lit("1D"), gridVertical=lit("false"), rowPadding=lit(f"{row_padding}D"),
                          textSize=lit("9D"), outlineColor=colour(PANEL_BORDER), imageHeight=lit(f"{image_size}D"),
                          imageWidth=lit(f"{image_size}D")),
            "columnHeaders": props(fontColor=colour(TEXT_3), backColor=colour(PANEL), fontSize=lit("8D"),
                                   fontFamily=lit(FONTS["Segoe UI Semibold"]), outlineStyle=lit("0D"),
                                   wordWrap=lit("false")),
            "values": props(fontColor=colour(TEXT), backColorPrimary=colour(PANEL), backColorSecondary=colour(PANEL),
                            fontSize=lit("9D"), wordWrap=lit("false")),
            "columnFormatting": formatting,
            "columnWidth": widths,
            "total": props(totals=lit("false")),
        },
        # no "visual action buttons": Power BI otherwise reserves a row above the table for Sort/Filter buttons
        "visualContainerObjects": {**NO_CHROME, "actionButtonSection": props(show=lit("false"))},
        "drillFilterOtherVisuals": True,
    }
    return container(name, x, y, w, h, z, visual, [topn_filter(f"{name}_topn", *top_n)])


def transfer_table(name, box, measure, label, bar_colour, z, rank_measure, top_n=8):
    """Top transfers: selling club (crest + name) | player | value with a data bar | buying club (name + crest) | season.
    The Top N filter ranks single transfers (FactTransfer[Transfer Id]) by rank_measure (the measure plus a tie-breaker)."""
    w = box[2]
    crest, season_w, value_w = 28, 58, 98
    rest = w - 2 * crest - season_w - value_w - 10
    club_w, player_w = int(rest * 0.33), rest - 2 * int(rest * 0.33)
    cols = [dict(field=col("FactTransfer", "From Crest"), label=" ", width=crest, align="Center"),
            dict(field=col("FactTransfer", "From Club"), label="FROM", width=club_w, align="Right"),
            dict(field=col("FactTransfer", "Player"), label="PLAYER", width=player_w),
            dict(field=meas(measure), label=label, width=value_w, bar=bar_colour, units="1000000D"),
            dict(field=col("FactTransfer", "To Club"), label="TO", width=club_w),
            dict(field=col("FactTransfer", "To Crest"), label="  ", width=crest, align="Center"),
            dict(field=col("DimSeason", "Season Short"), label="SEASON", width=season_w, align="Center")]
    return ranked_table(name, box, cols, measure, ("FactTransfer", "Transfer Id", rank_measure, top_n), z)


def player_value_table(name, box, z):
    """Top 10 players by latest market value: photo | player | club of the latest valuation | value bar."""
    w = box[2]
    cols = [dict(field=col("DimPlayer", "Photo"), label=" ", width=26, align="Center"),
            dict(field=col("DimPlayer", "Player"), label="PLAYER", width=w - 26 - 112 - 96 - 10),
            dict(field=meas("Valuation Club"), label="CLUB", width=112),
            dict(field=meas("Latest Market Value"), label="VALUE", width=96, bar=BLUE, units="1000000D")]
    return ranked_table(name, box, cols, "Latest Market Value", ("DimPlayer", "Player", "Player Value Rank", 10), z,
                        image_size=17, row_padding=1)


def background_visual(png):
    """The page artwork as an image visual at the back of the page. A page background image is stretched to the
    window shape while visuals keep their proportions, so frames and photos drift apart; as a visual it scales
    exactly like the other visuals."""
    source = {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1, "ItemName": png}}}
    visual = {
        "visualType": "image",
        "objects": {
            "image": props(sourceType=lit("'image'"),
                           sourceFile={"image": {"name": lit(f"'{png}'"), "url": source, "scaling": lit("'Fit'")}},
                           fit=lit("'Stretch'")),
            "general": props(imageUrl=source),
            "imageScaling": props(imageScalingType=lit("'Fit'")),
        },
        "visualContainerObjects": {**NO_CHROME, "visualHeader": props(show=lit("false"))},
    }
    return container("page_background", 0, 0, W, H, 0, visual)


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
    "euro": "M17.5 7a6.5 6.5 0 1 0 0 10M4 10.5h9M4 13.5h9",
    "swap": "M4 8h15l-4-4M20 16H5l4 4",
    "average": "M5 19v-7M12 19V6M19 19v-9M3 19h18",
    "trophy": "M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4M12 13v4M8 20h8M10 17h4",
    "check": "M4 12.5l5 5L20 6.5",
    "star": "M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z",
    "scale": "M12 4v16M8 20h8M5 7h14M5 7l-3 7a3 3 0 0 0 6 0zM19 7l-3 7a3 3 0 0 0 6 0z",
}


def slicer_row(panels, visuals, z, specs, has_data="Appearances"):
    """Four dropdown slicers in the title row (right side). Each lists only values where [has_data] is not blank."""
    for i, (label, field, extra) in enumerate(specs):
        x, y, w, h = 632 + i * 158, 78, 150, 54
        panels.append(dict(kind="slicer", x=x, y=y, w=w, h=h, label=label.upper()))
        key = label.lower().replace(" ", "_")
        filters = [not_blank_filter(f"slc_{key}_hasdata", has_data)] + extra
        visuals.append(slicer(f"slc_{key}", (x + 3, y + 21, w - 6, 28), field, z, filters)); z += 1
    return z


def kpi_row(panels, visuals, z, kpis):
    """Four KPI tiles: (label, value measure, subtitle measure, accent colour, icon, visual name)."""
    for i, (label, measure, subtitle, accent, icon, key) in enumerate(kpis):
        x, y, w, h = 24 + i * 311, 140, 299, 92
        panels.append(dict(kind="kpi", x=x, y=y, w=w, h=h, label=label, accent=accent, icon=icon))
        tx, tw = x + 80, w - 96
        visuals.append(card(f"kpi_{key}", (tx, y + 31, tw, 40), measure, z, 22, "#F2F6F9")); z += 1
        visuals.append(card(f"kpi_{key}_sub", (tx, y + 67, tw, 22), subtitle, z, 9, TEXT_2, font="Segoe UI")); z += 1
    return z


def club_slicer_spec():
    return ("Club", col("DimClub", "Club"), [equals_filter("slc_club_tracked", "DimClub", "IsTracked", "true")])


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
    z = slicer_row(panels, visuals, z, slicer_specs)

    # KPI tiles
    z = kpi_row(panels, visuals, z, [("TOTAL GOALS", "Goals", "Goals Subtitle", GREEN, "ball", "goals"),
                                     ("TOTAL ASSISTS", "Assists", "Assists Subtitle", BLUE, "assist", "assists"),
                                     ("PLAYERS", "Players", "Players Subtitle", AMBER, "player", "players"),
                                     ("CLUBS", "Clubs", "Clubs Subtitle", PINK, "club", "clubs")])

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
               lambda b: bar_chart("players_by_position", b, col("DimPlayer", "Position"), "Players", AMBER, 0,
                                   filters=[column_not_blank_filter("players_by_position_known", "DimPlayer",
                                                                    "Position")]))]
    for x, title, sub, build in bottom:
        y, w, h = 536, 610, 168
        panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title=title, sub=sub, inline=True))
        v = build((x + 8, y + 34, w - 16, h - 36)); v["position"]["z"] = v["position"]["tabOrder"] = z; z += 1
        visuals.append(v)

    # Header chip: season range of the selection
    visuals.append(card("season_range", (CHIP["x"] + 6, CHIP["y"] + 3, CHIP["w"] - 12, CHIP["h"] - 6),
                        "Season Range", z, 9, TEXT_2, font="Segoe UI")); z += 1
    return panels, visuals


# Stat cards on each player panel: (tile label, row of 'Compare Stat' the card is filtered to)
PLAYER_TILES = [("APPEARANCES", "Appearances"), ("GOALS", "Goals"), ("ASSISTS", "Assists"),
                ("MARKET VALUE", "Market value")]


def players_layout():
    """Player profile and comparison: two player panels around a head-to-head table, two trend charts below."""
    panels, visuals, z = [], [], 1000
    z = slicer_row(panels, visuals, z, [
        ("Season", col("DimSeason", "Season"), []),
        ("Position", col("DimPlayer", "Position"), []),
        ("Nationality", col("DimPlayer", "Nationality"), []),
        club_slicer_spec(),
    ])

    # Player panels. Player 1 picks from DimPlayer; Player 2 from the unrelated 'Compare Player' table.
    sides = [(1, 24, GREEN, col("DimPlayer", "Player"), "Appearances", ("DimPlayer", "Player", "'Lionel Messi'")),
             (2, 856, BLUE, col("Compare Player", "Player"), "Player 2 Picker Filter",
              ("Compare Player", "Player", "'Cristiano Ronaldo'"))]
    for n, x, accent, field, list_measure, default in sides:
        y, w, h = 140, 400, 296
        panels.append(dict(kind="player", x=x, y=y, w=w, h=h, accent=accent, label=f"PLAYER {n}"))
        visuals.append(slicer(f"pick_player{n}", (x + 136, y + 13, 244, 28), field, z,
                              [not_blank_filter(f"pick_player{n}_hasdata", list_measure)],
                              single=True, search=True, default=default, font_size=11, surface="#0F1620")); z += 1
        visuals.append(image(f"p{n}_photo", (x + 16, y + 56, 92, 120), f"Player {n} Photo", z, radius=8)); z += 1
        visuals.append(image(f"p{n}_crest", (x + 340, y + 58, 44, 44), f"Player {n} Crest", z)); z += 1
        visuals.append(card(f"p{n}_name", (x + 116, y + 64, 220, 34), f"Player {n} Name", z, 15, "#F2F6F9")); z += 1
        visuals.append(card(f"p{n}_club", (x + 116, y + 95, 220, 22), f"Player {n} Club", z, 10, TEXT_2,
                            font="Segoe UI")); z += 1
        visuals.append(card(f"p{n}_details", (x + 116, y + 125, 268, 22), f"Player {n} Details", z, 9, TEXT_2,
                            font="Segoe UI")); z += 1
        visuals.append(card(f"p{n}_bio", (x + 116, y + 149, 268, 22), f"Player {n} Bio", z, 9, TEXT_3,
                            font="Segoe UI")); z += 1
        for i, (_, stat) in enumerate(PLAYER_TILES):
            tx = x + 16 + i * 94
            visuals.append(card(f"p{n}_stat{i + 1}", (tx + 2, y + 227, 82, 32), f"Player {n} Stat", z, 16,
                                "#F2F6F9", filters=[equals_filter(f"p{n}_stat{i + 1}_row", "Compare Stat", "Stat",
                                                                  f"'{stat}'")])); z += 1

    # Head-to-head table between the two panels
    x, y, w, h = 436, 140, 408, 296
    panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title="HEAD TO HEAD",
                       sub="Tinted cell: leader in that stat", inline=True))
    visuals.append(h2h_table("h2h_table", (x + 8, y + 40, w - 16, h - 44), z)); z += 1

    # Trend charts
    legend = [(GREEN, "Player 1"), (BLUE, "Player 2")]
    charts = [(24, "GOALS + ASSISTS PER SEASON", "Goal contributions in each season",
               lambda b: series_chart("ga_by_season", b, col("DimSeason", "Season Short"),
                                      [("Player 1 Goal Contributions", GREEN, "Player 1"),
                                       ("Player 2 Goal Contributions", BLUE, "Player 2")], 0)),
              (646, "MARKET VALUE HISTORY", "Transfermarkt value at the end of each season",
               lambda b: series_chart("value_by_season", b, col("DimSeason", "Season Short"),
                                      [("Player 1 Market Value", GREEN, "Player 1"),
                                       ("Player 2 Market Value", BLUE, "Player 2")], 0, kind="line",
                                      units="1000000D"))]
    for x, title, sub, build in charts:
        y, w, h = 448, 610, 256
        panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title=title, sub=sub, legend=legend))
        v = build((x + 8, y + 50, w - 16, h - 58)); v["position"]["z"] = v["position"]["tabOrder"] = z; z += 1
        visuals.append(v)

    visuals.append(card("season_range", (CHIP["x"] + 6, CHIP["y"] + 3, CHIP["w"] - 12, CHIP["h"] - 6),
                        "Season Range", z, 9, TEXT_2, font="Segoe UI")); z += 1
    return panels, visuals


def transfers_layout():
    """Transfer market: KPI row, the two transfer tables, spenders, spending by season and the record signing."""
    panels, visuals, z = [], [], 1000
    z = slicer_row(panels, visuals, z, [
        ("Season", col("DimSeason", "Season"), []),
        ("League", col("DimLeague", "League Label"), []),
        club_slicer_spec(),
        ("Transfer type", col("FactTransfer", "Fee Type"), []),
    ], has_data="Transfers")
    z = kpi_row(panels, visuals, z, [
        ("TOTAL FEES", "Transfer Fees Text", "Transfer Fees Subtitle", GREEN, "euro", "fees"),
        ("TRANSFERS", "Transfers", "Transfers Subtitle", BLUE, "swap", "transfers"),
        ("AVERAGE FEE", "Average Fee Text", "Average Fee Subtitle", AMBER, "average", "average_fee"),
        ("NET SPEND", "Net Spend Text", "Net Spend Subtitle", PINK, "scale", "net_spend"),
    ])

    tables = [(24, "MOST EXPENSIVE TRANSFERS", "Ranked by fee", "Transfer Fees", "Fee Rank", "FEE", GREEN, "top_fees"),
              (646, "BIGGEST ZERO-FEE MOVES", "Free transfers, loans and loan returns, by market value",
               "Zero-Fee Market Value", "Zero-Fee Rank", "MARKET VALUE", BLUE, "top_free")]
    for x, title, sub, measure, rank, label, bar, name in tables:
        y, w, h = 244, 610, 268
        panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title=title, sub=sub, inline=True))
        visuals.append(transfer_table(name, (x + 8, y + 40, w - 16, h - 46), measure, label, bar, z, rank)); z += 1

    # Bottom row
    y, h = 524, 180
    panels.append(dict(kind="panel", x=24, y=y, w=400, h=h, title="BIGGEST SPENDERS", sub="Top 5 clubs by fees paid",
                       legend=[(GREEN, "Spent"), (BLUE, "Received")]))
    visuals.append(series_chart("top_spenders", (32, y + 46, 384, h - 52), col("DimClub", "Club"),
                                [("Transfer Fees", GREEN, "Spent"), ("Fees Received", BLUE, "Received")], z,
                                kind="bar", labels=True, top_n=("DimClub", "Club", "Transfer Fees", 5))); z += 1
    panels.append(dict(kind="panel", x=436, y=y, w=408, h=h, title="SPENDING BY SEASON",
                       sub="Fees paid per transfer season, 2011/12 onwards (earlier records are sparse)"))
    v = bar_chart("fees_by_season", (444, y + 46, 392, h - 52), col("DimSeason", "Season Short"), "Transfer Fees",
                  GREEN, z, horizontal=False, sort_by_category=True, units="0D",
                  filters=[at_least_filter("fees_by_season_from2011", "DimSeason", "SeasonStart", "2011L")])
    visuals.append(v); z += 1
    x, w = 856, 400
    panels.append(dict(kind="record", x=x, y=y, w=w, h=h, title="RECORD SIGNING",
                       sub="Highest fee in the current selection"))
    visuals.append(image("record_photo", (x + 16, y + 52, 72, 94), "Record Photo", z, radius=8)); z += 1
    visuals.append(card("record_player", (x + 100, y + 52, 284, 28), "Record Player", z, 14, "#F2F6F9")); z += 1
    visuals.append(image("record_from", (x + 108, y + 84, 34, 34), "Record From Crest", z)); z += 1
    visuals.append(image("record_to", (x + 178, y + 84, 34, 34), "Record To Crest", z)); z += 1
    visuals.append(card("record_fee", (x + 222, y + 81, 162, 40), "Record Fee Text", z, 20, "#F2F6F9")); z += 1
    visuals.append(card("record_details", (x + 100, y + 130, 284, 22), "Record Details", z, 9, TEXT_2,
                        font="Segoe UI")); z += 1

    visuals.append(card("season_range", (CHIP["x"] + 6, CHIP["y"] + 3, CHIP["w"] - 12, CHIP["h"] - 6),
                        "Transfer Season Range", z, 9, TEXT_2, font="Segoe UI")); z += 1
    return panels, visuals


def panel_picker(panels_extras, visuals, z, name, panel_x, panel_y, box, field, default, filters=None):
    """Dropdown picker drawn inside a panel (box relative to the panel): background box + single-select slicer."""
    bx, by, bw, bh = box
    panels_extras.append(("picker", bx, by, bw, bh, ""))
    visuals.append(slicer(name, (panel_x + bx + 26, panel_y + by + 1, bw - 30, bh - 2), field, z, filters or [],
                          single=True, search=True, default=default, font_size=10, surface="#0F1620"))
    return z + 1


def clubs_layout():
    """Club results: KPI row, Top 10 clubs table, most valuable squads, win rate and goals by season, squad profile."""
    panels, visuals, z = [], [], 1000
    z = slicer_row(panels, visuals, z, [
        ("Season", col("DimSeason", "Season"), []),
        ("League", col("DimLeague", "League Label"), []),
        ("Competition", col("DimCompetition", "Competition"), []),
        club_slicer_spec(),
    ], has_data="Club Matches")
    z = kpi_row(panels, visuals, z, [
        ("WIN RATE", "Club Win Rate", "Club Win Rate Subtitle", GREEN, "trophy", "win_rate"),
        ("TOTAL WINS", "Club Wins", "Club Wins Subtitle", BLUE, "check", "wins"),
        ("AVG GOALS PER MATCH", "Goals Scored per Match", "Goals per Match Subtitle", AMBER, "ball", "goals_per_match"),
        ("TOTAL PLAYERS VALUE", "Squad Value Text", "Squad Value Subtitle", PINK, "euro", "squad_value"),
    ])

    # Top 10 clubs
    x, y, w, h = 24, 244, 830, 280
    panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title="TOP 10 CLUBS",
                       sub="Ranked by points. Pick a league above for its top 10", inline=True))
    num = lambda m, label, width=42: dict(field=meas(m), label=label, width=width, align="Center")
    cols = [dict(field=col("DimClub", "Crest"), label=" ", width=26, align="Center"),
            dict(field=col("DimClub", "Club"), label="CLUB", width=158),
            dict(field=col("DimLeague", "League"), label="LEAGUE", width=118),
            num("Club Matches", "P"), num("Club Wins", "W"), num("Club Draws", "D"), num("Club Losses", "L"),
            num("Goals Scored", "GF", 46), num("Goals Conceded", "GA", 46), num("Club Points", "PTS", 50),
            dict(field=meas("Club Win Rate"), label="WIN %", width=90, bar=GREEN),
            dict(field=meas("Squad Value"), label="SQUAD VALUE", width=96, align="Right", units="1000000D", precision=0)]
    visuals.append(ranked_table("top_clubs", (x + 8, y + 40, w - 16, h - 46), cols, "Club Points",
                                ("DimClub", "Club", "Club Rank Score", 10), z, image_size=16, row_padding=0)); z += 1
    x, w = 866, 390
    panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title="MOST VALUABLE SQUADS",
                       sub="Players' latest market values, latest season in the selection"))
    visuals.append(bar_chart("top_squads", (x + 8, y + 46, w - 16, h - 52), col("DimClub", "Club"), "Squad Value",
                             PINK, z, top_n=10, label_units="1000000D", label_precision=0)); z += 1

    # Bottom row
    y, h = 536, 168
    panels.append(dict(kind="panel", x=24, y=y, w=404, h=h, title="WIN RATE BY SEASON",
                       sub="Share of matches won in each season"))
    visuals.append(bar_chart("win_rate_by_season", (32, y + 46, 388, h - 52), col("DimSeason", "Season Short"),
                             "Club Win Rate", GREEN, z, horizontal=False, sort_by_category=True, units="1D")); z += 1
    panels.append(dict(kind="panel", x=438, y=y, w=404, h=h, title="GOALS PER MATCH BY SEASON",
                       sub="Average per club and match", legend=[(GREEN, "Scored"), (PINK, "Conceded")]))
    visuals.append(series_chart("goals_by_season_club", (446, y + 46, 388, h - 52), col("DimSeason", "Season Short"),
                                [("Goals Scored per Match", GREEN, "Scored"),
                                 ("Goals Conceded per Match", PINK, "Conceded")], z, kind="line")); z += 1
    x, w = 852, 404
    tiles = [("SQUAD SIZE", "Average Squad Size"), ("AVERAGE AGE", "Average Squad Age"),
             ("FOREIGNERS", "Average Foreigners %"), ("INTERNATIONALS", "Average Internationals")]
    extras = [("tile", 16 + i * 94, 44, 88, 72, label) for i, (label, _) in enumerate(tiles)]
    panels.append(dict(kind="panel", x=x, y=y, w=w, h=h, title="SQUAD PROFILE",
                       sub="Current squads of the selected clubs (Transfermarkt)", extras=extras))
    for i, (label, measure) in enumerate(tiles):
        visuals.append(card(f"squad_{i + 1}", (x + 16 + i * 94 + 2, y + 68, 84, 30), measure, z, 16, "#F2F6F9")); z += 1
    visuals.append(card("squad_note", (x + 16, y + 128, w - 32, 24), "Squad Profile Note", z, 9, TEXT_2,
                        font="Segoe UI")); z += 1

    visuals.append(card("season_range", (CHIP["x"] + 6, CHIP["y"] + 3, CHIP["w"] - 12, CHIP["h"] - 6),
                        "Club Season Range", z, 9, TEXT_2, font="Segoe UI")); z += 1
    # Only clubs from gold_dim_club (national teams in international tournaments are not clubs)
    return panels, visuals, {"filters": [equals_filter("page_tracked_clubs", "DimClub", "IsTracked", "true")]}


def market_layout():
    """Player market: KPI row, Top 10 players overall and by league, nationalities, spotlight, value history, value by age."""
    panels, visuals, z = [], [], 1000
    z = slicer_row(panels, visuals, z, [
        ("Season", col("DimSeason", "Season"), []),
        ("Position", col("DimPlayer", "Position"), []),
        ("Nationality", col("DimPlayer", "Nationality"), []),
        ("Age", col("FactValuation", "Age Band"), []),
    ], has_data="Players Valued")
    # The market is shown for the latest full season when the report opens
    visuals[0]["visual"]["objects"]["general"] = [{"properties": {"filter": {"filter": in_filter(
        "DimSeason", "Season", "'2025/26'")}}}]
    z = kpi_row(panels, visuals, z, [
        ("AVERAGE PLAYER VALUE", "Average Player Value Text", "Average Player Value Subtitle", GREEN, "euro", "avg_value"),
        ("HIGHEST PLAYER VALUE", "Highest Player Value Text", "Most Valuable Player", BLUE, "star", "max_value"),
        ("AVERAGE AGE", "Average Age Text", "Average Age Subtitle", AMBER, "player", "avg_age"),
        ("TOTAL MARKET VALUE", "Total Market Value Text", "Total Market Value Subtitle", PINK, "average", "total_value"),
    ])

    # Middle row: Top 10 overall, Top 10 in a league (own league picker), nationalities
    y, h = 244, 280
    panels.append(dict(kind="panel", x=24, y=y, w=404, h=h, title="TOP 10 MOST VALUABLE",
                       sub="All leagues", inline=True))
    visuals.append(player_value_table("top10_all", (32, y + 40, 388, h - 46), z)); z += 1
    x = 438
    extras = []
    z = panel_picker(extras, visuals, z, "pick_league", x, y, (196, 7, 192, 30), col("DimLeague", "League Label"),
                     ("DimLeague", "League Label", "'Premier League (England)'"),
                     [not_blank_filter("pick_league_hasdata", "Players Valued")])
    panels.append(dict(kind="panel", x=x, y=y, w=404, h=h, title="TOP 10 BY LEAGUE", sub="", extras=extras))
    visuals.append(player_value_table("top10_league", (x + 8, y + 44, 388, h - 50), z)); z += 1
    x = 852
    panels.append(dict(kind="panel", x=x, y=y, w=404, h=h, title="TOP NATIONALITIES",
                       sub="Total market value of each nationality's players"))
    visuals.append(bar_chart("top_nationalities", (x + 8, y + 46, 388, h - 52), col("DimPlayer", "Nationality"),
                             "Latest Market Value", AMBER, z, top_n=10, label_units="1000000D", label_precision=0)); z += 1

    # Bottom row: spotlight (own player picker), value history, value by age
    y, h = 536, 168
    x = 24
    extras = [("photo", 16, 44, 54, 70, ""), ("note", 16, 119, 0, 0, "FIFA 19 RATINGS (2018/19)")]
    fifa = ["OVR", "PAC", "SHO", "PAS", "DRI", "DEF", "PHY"]
    extras += [("tile_low", 16 + i * 53, 130, 48, 34, label) for i, label in enumerate(fifa)]
    spot_first = len(visuals)
    z = panel_picker(extras, visuals, z, "pick_spotlight", x, y, (178, 7, 210, 30), col("Compare Player", "Player"),
                     ("Compare Player", "Player", "'Kylian Mbappé'"))
    panels.append(dict(kind="panel", x=x, y=y, w=404, h=h, title="PLAYER SPOTLIGHT", sub="", extras=extras))
    visuals.append(image("spot_photo", (x + 16, y + 44, 54, 70), "Spotlight Photo", z, radius=6)); z += 1
    visuals.append(card("spot_name", (x + 78, y + 40, 310, 26), "Spotlight Name", z, 13, "#F2F6F9")); z += 1
    visuals.append(card("spot_club", (x + 78, y + 62, 310, 20), "Spotlight Club Line", z, 9, TEXT_2, font="Segoe UI")); z += 1
    visuals.append(card("spot_bio", (x + 78, y + 80, 310, 20), "Spotlight Bio Line", z, 9, TEXT_3, font="Segoe UI")); z += 1
    visuals.append(card("spot_value", (x + 78, y + 98, 310, 20), "Spotlight Value Line", z, 9, TEXT_2, font="Segoe UI")); z += 1
    for i, stat in enumerate(["Overall", "Pace", "Shooting", "Passing", "Dribbling", "Defending", "Physical"]):
        visuals.append(card(f"spot_fifa_{stat.lower()}", (x + 16 + i * 53 + 1, y + 130, 46, 22), f"Spotlight {stat}", z, 11,
                            "#F2F6F9")); z += 1
    x = 438
    panels.append(dict(kind="panel", x=x, y=y, w=404, h=h, title="MARKET VALUE HISTORY",
                       sub="Every Transfermarkt valuation of the spotlight player"))
    visuals.append(series_chart("spot_history", (x + 8, y + 46, 388, h - 52), col("FactValuation", "Valuation Date"),
                                [("Spotlight Value", GREEN, "Market value")], z, kind="line", units="1000000D",
                                scalar_axis=True)); z += 1
    spot_names = [v["name"] for v in visuals[spot_first:]]
    x = 852
    panels.append(dict(kind="panel", x=x, y=y, w=404, h=h, title="VALUE BY AGE",
                       sub="Average player value at each age (17 to 37)"))
    visuals.append(bar_chart("value_by_age", (x + 8, y + 46, 388, h - 52), col("FactValuation", "Age at Valuation"),
                             "Average Player Value", AMBER, z, horizontal=False, sort_by_category=True, units="1000000D",
                             filters=[at_least_filter("age_from", "FactValuation", "Age at Valuation", "17L"),
                                      at_most_filter("age_to", "FactValuation", "Age at Valuation", "37L")])); z += 1

    visuals.append(card("season_range", (CHIP["x"] + 6, CHIP["y"] + 3, CHIP["w"] - 12, CHIP["h"] - 6),
                        "Valuation Season Range", z, 9, TEXT_2, font="Segoe UI")); z += 1

    # Interactions: the league picker only drives "Top 10 by league"; nothing else on the page changes the spotlight.
    others = [v["name"] for v in visuals if v["name"] not in spot_names]
    interactions = [("pick_league", n) for n in others if n not in ("pick_league", "top10_league")]
    interactions += [(src, dst) for src in others for dst in spot_names if dst != "pick_spotlight"]
    return panels, visuals, {"interactions": interactions}


LAYOUTS = {"overview": overview_layout, "clubs": clubs_layout, "players": players_layout,
           "transfers": transfers_layout, "market": market_layout}
PAGE_TITLES = {"overview": "Football Overview", "clubs": "Club Analytics", "players": "Player Analytics",
               "transfers": "Transfer Market", "market": "Market Intelligence"}


# --------------------------------------------------------------------------------------
# Background images
# --------------------------------------------------------------------------------------
def extra_html(e):
    """Small shapes inside a panel: (kind, x, y, w, h, text) with kind tile, picker, photo or note."""
    kind, x, y, w, h, text = e
    pos = f"left:{x}px;top:{y}px;width:{w}px;height:{h}px"
    if kind in ("tile", "tile_low"):
        where = "bottom:4px;top:auto" if kind == "tile_low" else f"top:{6 if h < 40 else 10}px"
        return f'<div class="tile" style="{pos}"><div class="tlabel" style="{where}">{text}</div></div>'
    if kind == "picker":
        return (f'<div class="picker" style="{pos}"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" '
                f'stroke="{TEXT_3}" stroke-width="2" stroke-linecap="round" style="top:{(h - 15) // 2}px">'
                f'<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg></div>')
    if kind == "photo":
        return (f'<div class="photo" style="{pos}"><svg width="{int(w * .7)}" height="{int(h * .67)}" viewBox="0 0 24 30" '
                f'fill="#1C2733"><circle cx="12" cy="10" r="6"/><path d="M0 30c1-8 6-12 12-12s11 4 12 12z"/></svg></div>')
    return f'<div class="note" style="left:{x}px;top:{y}px">{text}</div>'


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
            legend = "".join(f'<span><i style="background:{c}"></i>{t}</span>' for c, t in p.get("legend", []))
            body.append(f'<div class="panel" style="{box}"><div class="ptitle">{p["title"]}</div>'
                        f'<div class="{sub_class}">{p["sub"]}</div>'
                        + (f'<div class="legend">{legend}</div>' if legend else "")
                        + "".join(extra_html(e) for e in p.get("extras", [])) + '</div>')
        elif p["kind"] == "record":
            body.append(f'<div class="panel" style="{box}"><div class="ptitle">{p["title"]}</div>'
                        f'<div class="psub">{p["sub"]}</div>'
                        f'<div class="photo" style="top:52px;width:72px;height:94px"><svg width="48" height="60" '
                        f'viewBox="0 0 24 30" fill="#1C2733"><circle cx="12" cy="10" r="6"/>'
                        f'<path d="M0 30c1-8 6-12 12-12s11 4 12 12z"/></svg></div>'
                        f'<svg style="position:absolute;left:148px;top:94px" width="24" height="14" viewBox="0 0 24 14" '
                        f'fill="none" stroke="{TEXT_3}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
                        f'<path d="M2 7h19M15 2l6 5-6 5"/></svg></div>')
        elif p["kind"] == "player":
            a = p["accent"]
            tiles = "".join(f'<div class="tile" style="left:{16 + i * 94}px"><div class="tlabel">{label}</div></div>'
                            for i, (label, _) in enumerate(PLAYER_TILES))
            body.append(f'<div class="panel" style="{box}">'
                        f'<div class="plabel" style="color:{a}"><span class="pdot" style="background:{a}"></span>'
                        f'{p["label"]}</div>'
                        f'<div class="picker"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" '
                        f'stroke="{TEXT_3}" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/>'
                        f'<path d="M20 20l-4-4"/></svg></div>'
                        f'<div class="photo"><svg width="64" height="80" viewBox="0 0 24 30" fill="#1C2733">'
                        f'<circle cx="12" cy="10" r="6"/><path d="M0 30c1-8 6-12 12-12s11 4 12 12z"/></svg></div>'
                        f'<div class="divider"></div>{tiles}'
                        f'<div class="kbar" style="background:{a}"></div></div>')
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
.note{{position:absolute;font-size:8px;font-weight:600;letter-spacing:.12em;color:{TEXT_3}}}
.legend{{position:absolute;right:16px;top:17px;display:flex;gap:18px;font-size:10px;color:{TEXT_2}}}
.legend i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}}
.plabel{{position:absolute;left:16px;top:19px;font-size:11px;font-weight:600;letter-spacing:.14em;display:flex;align-items:center;gap:8px}}
.pdot{{width:8px;height:8px;border-radius:50%}}
.picker{{position:absolute;left:112px;top:10px;width:272px;height:34px;box-sizing:border-box;background:#0F1620;border:1px solid #223042;border-radius:7px}}
.picker svg{{position:absolute;left:9px;top:8px}}
.photo{{position:absolute;left:16px;top:56px;width:92px;height:120px;box-sizing:border-box;background:#0D131B;border:1px solid {PANEL_BORDER};border-radius:8px;display:flex;align-items:flex-end;justify-content:center;overflow:hidden}}
.divider{{position:absolute;left:16px;right:16px;top:186px;height:1px;background:{PANEL_BORDER}}}
.tile{{position:absolute;top:196px;width:86px;height:84px;box-sizing:border-box;background:#0F1620;border:1px solid #1C2733;border-radius:8px}}
.tlabel{{position:absolute;left:0;right:0;top:10px;text-align:center;font-size:8.5px;font-weight:600;letter-spacing:.1em;color:{TEXT_3}}}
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
        # own temporary profile: with the user's profile, headless Edge can attach to an open Edge window and hang
        subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        f"--user-data-dir={Path(tmp) / 'profile'}", "--no-first-run",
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
    # Lay out every page and render the backgrounds first, so a failed render leaves the report folder untouched.
    layouts, backgrounds = {}, {}
    for page_id, _ in PAGES:
        layout = LAYOUTS[page_id]() if page_id in LAYOUTS else ([], [])
        layouts[page_id] = layout if len(layout) == 3 else (*layout, {})   # (panels, visuals, page extras)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            png_tmp = Path(tmp.name)
        render_png(background_html(page_id, layouts[page_id][0]), png_tmp)
        backgrounds[page_id] = png_tmp.read_bytes()
        png_tmp.unlink()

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
        panels, visuals, extra = layouts[page_id]
        png = f"bg_{page_id}.png"
        (registered / png).write_bytes(backgrounds[page_id])
        items.append({"name": png, "path": png, "type": "Image"})

        visuals.insert(0, background_visual(png))

        # navigation buttons (all tabs except the current page)
        z = 5000
        for i, (target, _) in enumerate(PAGES):
            if target != page_id:
                visuals.append(nav_button(target, i, z)); z += 1

        page_dir = DEF / "pages" / page_id
        page_json = {
            "$schema": f"{SCHEMA}/item/report/definition/page/2.1.0/schema.json",
            "name": page_id,
            "displayName": display,
            "displayOption": "FitToPage",
            "height": H,
            "width": W,
            "objects": {
                "background": props(color=colour(BG), transparency=lit("0D")),
                "outspace": props(color=colour("#070B10")),
            },
        }
        if extra.get("filters"):
            page_json["filterConfig"] = {"filters": extra["filters"]}
        if extra.get("interactions"):
            page_json["visualInteractions"] = [{"source": a, "target": b, "type": "NoFilter"}
                                               for a, b in extra["interactions"]]
        write_json(page_dir / "page.json", page_json)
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


# Formatting that Power BI Desktop 2.161 supports (it saves visualContainer schema 2.16.0) but that is not yet in the
# newest schema Microsoft has published (2.13.0). The check reports these as notes instead of errors.
NEWER_THAN_PUBLISHED_SCHEMA = {"actionButtonSection"}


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
            if any(f"'{name}' was unexpected" in err.message for name in NEWER_THAN_PUBLISHED_SCHEMA):
                print(f"note: {path.relative_to(ROOT)}: {err.message[:120]} (accepted by Power BI Desktop)")
                continue
            errors += 1
            print(f"{path.relative_to(ROOT)}: {'/'.join(map(str, err.path))}: {err.message[:300]}")
    print(f"Schema check: {len(files)} files, {errors} errors")
    return errors


if __name__ == "__main__":
    build()
    if "--check" in sys.argv:
        root = sys.argv[sys.argv.index("--check") + 1] if len(sys.argv) > sys.argv.index("--check") + 1 else None
        sys.exit(1 if check(root) else 0)
