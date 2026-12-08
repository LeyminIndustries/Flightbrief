
import re
import math
import sys
from pathlib import Path
from pypdf import PdfReader
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth


# ============================================================
# CONFIGURATION
# ============================================================

PDF_FILE = "FlightGroup.pdf"


# ============================================================
# LAYER 1 — PDF READER
# ============================================================

def read_pdf(filename):
    reader = PdfReader(filename)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return text


# ============================================================
# LAYER 2 — FLIGHT SECTION DETECTOR
# ============================================================

def find_flight_sections(all_text):

    flight_pattern = re.compile(
        r"Log\s*Nr\.?:\s*(?P<log_nr>\d+)"
        r"\s+Page\s+1"
        r"\s+(?P<departure>[A-Z]{4})-(?P<destination>[A-Z]{4})"
        r"\s+(?P<flight>[A-Z]{2,4}\d{3,4})",
        re.IGNORECASE
    )

    matches = list(flight_pattern.finditer(all_text))

    wx_match = re.search(
        r"WX\s+for\s+Flight\s+Group",
        all_text,
        re.IGNORECASE
    )

    flights = []

    for i, match in enumerate(matches):

        start = match.start()

        if i + 1 < len(matches):
            end = matches[i + 1].start()
        elif wx_match:
            end = wx_match.start()
        else:
            end = len(all_text)

        flights.append({
            "flight": match.group("flight").upper(),
            "departure": match.group("departure").upper(),
            "destination": match.group("destination").upper(),
            "log_nr": match.group("log_nr"),
            "start": start,
            "end": end,
            "text": all_text[start:end]
        })

    return flights


# ============================================================
# LAYER 3 — RULES / CALCULATIONS
# ============================================================

def round_up_100(value):
    return math.ceil(value / 100) * 100


# ============================================================
# LAYER 3 — RAW FIELD EXTRACTION
# ============================================================

def extract_flight(text, flight_info):

    data = {
        "flight": flight_info["flight"],
        "departure": flight_info["departure"],
        "destination": flight_info["destination"],
        "log_nr": flight_info["log_nr"]
    }


    # --------------------------------------------------------
    # BASIC FLIGHT DATA
    # --------------------------------------------------------

    match = re.search(
        r"\b[A-Z]{2,4}\d{3,4}\s+[A-Z]{4}-[A-Z]{4}\s+"
        r"(?P<date>\d{2}[A-Z]{3}\d{2})",
        text,
        re.IGNORECASE
    )
    data["date"] = match.group("date") if match else None


    match = re.search(
        r"\bECON:\s*CI\s+(?P<ci>\d+)\b",
        text,
        re.IGNORECASE
    )
    data["ci"] = match.group("ci") if match else None


    match = re.search(
        r"\bPERF-\s*(?P<perf>\d+(?:\.\d+)?)\b",
        text,
        re.IGNORECASE
    )
    data["perf"] = match.group("perf") if match else None


    match = re.search(
        r"\bB738\s+(?P<registration>[A-Z0-9]{5})\b",
        text,
        re.IGNORECASE
    )
    data["registration"] = (
        match.group("registration") if match else None
    )


    match = re.search(
        r"\bETD\s+(?P<etd>\d{2}:\d{2})Z\b",
        text,
        re.IGNORECASE
    )
    data["etd"] = match.group("etd") if match else None


    match = re.search(
        r"\bW/C\s*(?P<wc>[+-]?\d+)\b",
        text,
        re.IGNORECASE
    )
    data["wind_component"] = match.group("wc") if match else None


    match = re.search(
        r"\bTMP\s*(?P<tmp>[+-]?\d+)\b",
        text,
        re.IGNORECASE
    )
    data["temperature"] = match.group("tmp") if match else None


    match = re.search(
        r"\bDEST FL:\s*[A-Z]{4}/FL(?P<fl>\d{2,3})",
        text,
        re.IGNORECASE
    )
    data["flight_level"] = match.group("fl") if match else None


    match = re.search(
        r"\bELEV:\s*DEP\s*(?P<delev>\d+)\s*FT\b",
        text,
        re.IGNORECASE
    )
    data["departure_elevation"] = (
        match.group("delev") if match else None
    )


    match = re.search(
        r"\bDEST\s+(?P<dest_elev>\d+)\s*FT\b",
        text,
        re.IGNORECASE
    )
    data["destination_elevation"] = (
        match.group("dest_elev") if match else None
    )


    # --------------------------------------------------------
    # SCHEDULE
    # --------------------------------------------------------

    match = re.search(
        r"(?P<sta>\d{2}:\d{2})\s+CHK/IN",
        text,
        re.IGNORECASE
    )
    data["scheduled_arrival"] = (
        match.group("sta") if match else None
    )


    match = re.search(
        r"(?P<block>\d+:\d{2})\s+CHOCKS",
        text,
        re.IGNORECASE
    )
    data["block_time"] = (
        match.group("block") if match else None
    )


    # --------------------------------------------------------
    # SID / ROUTE / STAR
    # --------------------------------------------------------

    match = re.search(
        r"\bSID[ \t]*:[ \t]*(?P<sid>[^\r\n]*)",
        text,
        re.IGNORECASE
    )
    data["sid"] = match.group("sid").strip() if match else None


    # ROUTE must not match COMPANY ROUTE.
    match = re.search(
        r"(?<!COMPANY\s)\bROUTE\s*:\s*(?P<route>[^\r\n]+)",
        text,
        re.IGNORECASE
    )

    if match:
        route_value = match.group("route").strip()
        route_value = re.sub(r"\s+", " ", route_value)
        data["route"] = route_value
    else:
        data["route"] = None


    match = re.search(
        r"\bSTAR[ \t]*:[ \t]*(?P<star>[^\r\n]*)",
        text,
        re.IGNORECASE
    )
    data["star"] = match.group("star").strip() if match else None


    # --------------------------------------------------------
    # TRIP
    # --------------------------------------------------------

    match = re.search(
        r"\bTRIP\s+[A-Z]{4}/[A-Z]{3,4}\s+"
        r"(?P<distance>\d+)\s+"
        r"(?P<trip_fuel>\d+)\s+"
        r"(?P<trip_time>\d+:\d{2})\b",
        text,
        re.IGNORECASE
    )

    if match:
        data["trip_distance"] = match.group("distance")
        data["trip_fuel"] = match.group("trip_fuel")
        data["flight_time"] = match.group("trip_time")
    else:
        data["trip_distance"] = None
        data["trip_fuel"] = None
        data["flight_time"] = None


    # --------------------------------------------------------
    # PAX
    # --------------------------------------------------------

    match = re.search(r"\bCREW/PAX\s+\(EST\s+(?P<pax>\d+)\s*\)", text, re.IGNORECASE)
    data["pax"] = int(match.group("pax")) if match else None


    # --------------------------------------------------------
    # ALT1
    # --------------------------------------------------------

    match = re.search(
        r"\bALT1\s+"
        r"(?P<airport>[A-Z]{4}/[A-Z]{3,4})\s+"
        r"(?P<distance>\d+)\s+"
        r"(?P<fuel>\d+)\s+"
        r"(?P<time>\d+:\d{2})",
        text,
        re.IGNORECASE
    )

    if match:
        data["alt1_airport"] = match.group("airport")
        data["alt1_fuel"] = int(match.group("fuel"))
        data["alt1_distance"] = match.group("distance")
        data["alt1_time"] = match.group("time")
    else:
        data["alt1_airport"] = None
        data["alt1_fuel"] = None
        data["alt1_distance"] = None
        data["alt1_time"] = None


    # --------------------------------------------------------
    # ALT2
    # --------------------------------------------------------

    match = re.search(
        r"TRIP\s+FUEL\s+FOR\s+ALT2.*?"
        r"-(?P<airport>[A-Z]{4}/[A-Z]{3,4})\s+"
        r"(?P<distance>\d+)\s+"
        r"(?P<fuel>\d+)\s+"
        r"(?P<time>\d+:\d{2})\s+"
        r"(?P<scheduled_arrival>\d{2}:\d{2})",
        text,
        re.IGNORECASE | re.DOTALL
    )

    if match:
        data["alt2_airport"] = match.group("airport")
        data["alt2_fuel"] = int(match.group("fuel"))
        data["alt2_distance"] = match.group("distance")
        data["alt2_time"] = match.group("time")
        data["scheduled_arrival"] = match.group("scheduled_arrival")
    else:
        data["alt2_airport"] = None
        data["alt2_fuel"] = None
        data["alt2_distance"] = None
        data["alt2_time"] = None


    # --------------------------------------------------------
    # FINAL RESERVE
    # --------------------------------------------------------

    match = re.search(
        r"\bFINAL RES\s+(?P<final_res>\d+)\b",
        text,
        re.IGNORECASE
    )

    data["final_reserve"] = (
        int(match.group("final_res"))
        if match else None
    )


    # --------------------------------------------------------
    # ALTERNATE DISPLAY FUEL
    # --------------------------------------------------------

    if (
        data["alt1_fuel"] is not None
        and data["final_reserve"] is not None
    ):
        data["alt1_display_fuel"] = round_up_100(
            data["alt1_fuel"] + data["final_reserve"]
        )
    else:
        data["alt1_display_fuel"] = None


    if (
        data["alt2_fuel"] is not None
        and data["final_reserve"] is not None
    ):
        data["alt2_display_fuel"] = round_up_100(
            data["alt2_fuel"] + data["final_reserve"]
        )
    else:
        data["alt2_display_fuel"] = None


    # --------------------------------------------------------
    # MINIMUM FUEL
    # --------------------------------------------------------

    match = re.search(
        r"\bMIN RAMP FUEL/ENDUR\s+"
        r"(?P<fuel>\d+)\s+"
        r"(?P<endurance>\d+:\d{2})",
        text,
        re.IGNORECASE
    )

    if match:
        data["min_fuel"] = match.group("fuel")
        data["min_endurance"] = match.group("endurance")
    else:
        data["min_fuel"] = None
        data["min_endurance"] = None


    # --------------------------------------------------------
    # CONTINGENCY
    # --------------------------------------------------------

    match = re.search(
        r"\bCONT\s+\S+\s+"
        r"(?P<fuel>\d+)\s+"
        r"(?P<time>\d+:\d{2})",
        text,
        re.IGNORECASE
    )

    if match:
        data["cont_fuel"] = match.group("fuel")
        data["cont_time"] = match.group("time")
    else:
        data["cont_fuel"] = None
        data["cont_time"] = None


    # --------------------------------------------------------
    # TAXI
    # --------------------------------------------------------

    match = re.search(
        r"\bTAXI\s+(?P<taxi>\d+)\b",
        text,
        re.IGNORECASE
    )
    data["taxi"] = match.group("taxi") if match else None


    # --------------------------------------------------------
    # T/O WT ADJUSTMENT
    # --------------------------------------------------------

    match = re.search(
        r"\bT/O WT ADJ\s+1000KG[-\s]*\+/-\s*(?P<adj>\d+)\b",
        text,
        re.IGNORECASE
    )
    data["towt_adjustment"] = (
        match.group("adj") if match else None
    )


    # --------------------------------------------------------
    # WEIGHTS
    # --------------------------------------------------------

    match = re.search(
        r"(?P<value>\d+)\s+ZFW\b",
        text,
        re.IGNORECASE
    )
    data["zfw"] = match.group("value") if match else None


    match = re.search(
        r"(?P<value>\d+)\s+T/O WT\b",
        text,
        re.IGNORECASE
    )
    data["towt"] = match.group("value") if match else None


    match = re.search(
        r"(?P<value>\d+)\s+LND WT\b",
        text,
        re.IGNORECASE
    )
    data["lndwt"] = match.group("value") if match else None


    match = re.search(
        r"\bUDL WT\s+(?P<value>\d+)\b",
        text,
        re.IGNORECASE
    )
    data["udlwt"] = match.group("value") if match else None


    # --------------------------------------------------------
    # CAPTAIN
    # --------------------------------------------------------

    match = re.search(
        r"\bC/(?P<captain>[^\r\n]+)\)",
        text,
        re.IGNORECASE
    )

    data["captain"] = (
        match.group("captain").strip()
        if match else None
    )


    return data


# ============================================================
# LAYER 4 — OUTPUT CLASSIFICATION
# ============================================================

def build_output(data):

    yoke = {
        "flight": data["flight"],
        "route": f'{data["departure"]}-{data["destination"]}',
        "ci": data["ci"],
        "registration": data["registration"],
        "dt": data["etd"],
        "sta": data["scheduled_arrival"],
        "fl": data["flight_level"],
        "delev": data["departure_elevation"],

        "alt1": {
            "airport": data["alt1_airport"],
            "fuel": data["alt1_display_fuel"]
        },

        "alt2": {
            "airport": data["alt2_airport"],
            "fuel": data["alt2_display_fuel"]
        },

        "trip": data["trip_fuel"],
        "flt_time": data["flight_time"],
        "min_fuel": data["min_fuel"],
        "min_endurance": data["min_endurance"],
        "captain": data["captain"]
    }


    briefing = {
        "date": data["date"],
        "perf": data["perf"],
        "wind_component": data["wind_component"],
        "temperature": data["temperature"],
        "destination_elevation": data["destination_elevation"],

        "sid": data["sid"],
        "route": data["route"],
        "star": data["star"],

        "trip_distance": data["trip_distance"],
        "block_time": data["block_time"],

        "cont_fuel": data["cont_fuel"],
        "cont_time": data["cont_time"],

        "taxi": data["taxi"],
        "towt_adjustment": data["towt_adjustment"],

        "zfw": data["zfw"],
        "towt": data["towt"],
        "lndwt": data["lndwt"],
        "udlwt": data["udlwt"]
    }


    return {
        "yoke": yoke,
        "briefing": briefing,
        "raw": data
    }




# ============================================================
# YOKE PDF
# ============================================================

# ============================================================
# TEXT HELPERS
# ============================================================

def fit_text(
    c,
    text,
    x,
    y,
    width,
    height,
    start_size=7,
    min_size=4.5,
    font="Helvetica",
    leading_factor=1.15,
    align="left"
):
    """
    Draw text inside a defined rectangle.

    Rules:
    1. Never cross the rectangle boundary.
    2. Wrap onto additional lines when necessary.
    3. If it still does not fit vertically, reduce font size.
    4. Long individual words are split if necessary.
    """

    if text is None:
        return

    text = str(text).strip()

    if not text:
        return

    size = start_size

    while size >= min_size:
        leading = size * leading_factor

        words = text.split()
        lines = []
        current = ""

        for word in words:

            test = word if not current else current + " " + word

            if stringWidth(test, font, size) <= width:
                current = test
                continue

            # Current line is full.
            if current:
                lines.append(current)

            # Deal with a single word that is wider than the box.
            if stringWidth(word, font, size) > width:

                piece = ""

                for char in word:
                    test_piece = piece + char

                    if stringWidth(test_piece, font, size) <= width:
                        piece = test_piece
                    else:
                        if piece:
                            lines.append(piece)
                        piece = char

                current = piece

            else:
                current = word

        if current:
            lines.append(current)

        max_lines = int(height // leading)

        if max_lines >= len(lines):
            c.setFont(font, size)

            for i, line in enumerate(lines):
                line_y = y - (i * leading)

                if align == "center":
                    tx = x + (width - stringWidth(line, font, size)) / 2
                elif align == "right":
                    tx = x + width - stringWidth(line, font, size)
                else:
                    tx = x

                c.drawString(tx, line_y, line)

            return size

        size -= 0.25

    # Last-resort protection.
    # At this point the text is clipped to the available lines,
    # but still never crosses the box boundary.
    leading = min_size * leading_factor

    words = text.split()
    lines = []
    current = ""

    for word in words:
        test = word if not current else current + " " + word

        if stringWidth(test, font, min_size) <= width:
            current = test
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    max_lines = max(1, int(height // leading))
    lines = lines[:max_lines]

    c.setFont(font, min_size)

    for i, line in enumerate(lines):
        line_y = y - (i * leading)

        if align == "center":
            tx = x + (width - stringWidth(line, font, min_size)) / 2
        elif align == "right":
            tx = x + width - stringWidth(line, font, min_size)
        else:
            tx = x

        c.drawString(tx, line_y, line)

    return min_size


def cell_text(
    c,
    x,
    y,
    w,
    h,
    label,
    value,
    label_size=6,
    value_size=8,
    padding=6,
    value_align="left"
):
    """
    Standard label/value cell.
    """

    fit_text(
        c,
        label,
        x + padding,
        y + h - padding - label_size,
        w - (2 * padding),
        label_size + 2,
        label_size,
        4.5,
        "Helvetica-Bold"
    )

    fit_text(
        c,
        value,
        x + padding,
        y + h - padding - label_size - 12,
        w - (2 * padding),
        h - label_size - 16,
        value_size,
        4.5,
        "Helvetica-Bold",
        align=value_align
    )


def line(c, x1, y1, x2, y2):
    c.line(x1, y1, x2, y2)


# ============================================================
# FLIGHT PANEL
# ============================================================

def format_registration(reg):
    """ZSFGF -> ZS-FGF (South African registrations are written ZS-xxx)."""
    reg = str(reg or "").strip().upper()
    if len(reg) == 5 and reg.startswith("ZS") and "-" not in reg:
        return reg[:2] + "-" + reg[2:]
    return reg


def flight_panel(c, x, y, w, h, d):
    # Leave 1 cm clear at the top of every block so the yoke clip never
    # covers any printed content.
    h = h - 28.35

    # OUTER FLIGHT BLOCK.
    c.rect(x, y, w, h)

    if not d:
        return

    # --------------------------------------------------------
    # HEADER — LOCKED MASTER LAYOUT
    # --------------------------------------------------------
    header_h = 31
    header_y = y + h - header_h

    # Flight number on the upper line and the aircraft registration under it,
    # on the same two lines as STD / STA on the right.
    fit_text(c, d.get("flight", ""), x + 9, header_y + 18,
             75, 12, 10, 7, "Helvetica-Bold")
    fit_text(c, format_registration(d.get("registration")), x + 9,
             header_y + 7, 75, 9, 7.5, 5, "Helvetica-Bold")
    fit_text(c, f'{d.get("departure","")} – {d.get("destination","")}',
             x + 64, header_y + 12, 68, 15, 9, 6, "Helvetica-Bold")

    # Flight time.
    fit_text(c, "TIME", x + 138, header_y + 18,
             30, 9, 6, 5, "Helvetica-Bold")
    fit_text(c, d.get("flight_time", ""), x + 138, header_y + 7,
             30, 10, 8, 5, "Helvetica-Bold")

    # Scheduled times, with a short write-in line beside each for the
    # actual time (filled in by hand).
    fit_text(c, f'STD {d.get("etd","")}', x + 172, header_y + 18,
             46, 9, 7, 5, "Helvetica-Bold")
    fit_text(c, f'STA {d.get("scheduled_arrival", "")}', x + 172,
             header_y + 7, 46, 9, 7, 5, "Helvetica-Bold")
    line(c, x + 222, header_y + 16.5, x + w - 8, header_y + 16.5)
    line(c, x + 222, header_y + 5.5, x + w - 8, header_y + 5.5)
    line(c, x, header_y, x + w, header_y)

    # --------------------------------------------------------
    # ROUTING ROW — LOCKED MASTER LAYOUT
    # --------------------------------------------------------
    route_h = 32
    route_y = header_y - route_h
    sid_w = w * 0.27
    star_w = w * 0.27
    route_w = w - sid_w - star_w

    # Three separate boxes, each closed on all four sides.
    for bx, bw, label, key in (
        (x, sid_w, "SID", "sid"),
        (x + sid_w, route_w, "ROUTE", "route"),
        (x + sid_w + route_w, star_w, "STAR", "star"),
    ):
        c.rect(bx, route_y, bw, route_h)
        fit_text(c, label, bx + 5, route_y + route_h - 9,
                 bw - 10, 7, 5.5, 4.5, "Helvetica-Bold")
        value = str(d.get(key, "") or "")
        if key in ("sid", "star"):
            # Allow a line break after each dot, never mid-word.
            value = value.replace(".", ". ").replace(".  ", ". ")
        fit_text(c, value, bx + 5, route_y + route_h - 18,
                 bw - 10, route_h - 12, 7, 4.5, "Helvetica-Bold")

    # --------------------------------------------------------
    # FUEL / ALTERNATE ROW — LOCKED MASTER LAYOUT
    # --------------------------------------------------------
    fuel_h = 34
    fuel_y = route_y - fuel_h
    # LOCKED MASTER FUEL / FLIGHT DATA ROW:
    # DIST NM | CI | FL | TRIP FUEL | ALT1 | ALT2 | FINAL RES
    # These seven fields were accidentally collapsed to five in v5.
    fuel_values = [
        ("DIST NM", d.get("trip_distance", "")),
        ("CI", d.get("ci", "")),
        ("FL", f'FL{d.get("flight_level", "")}' if d.get("flight_level", "") else ""),
        ("TRIP FUEL", d.get("trip_fuel", "")),
        ("ALT1 " + str(d.get("alt1_airport", "")), d.get("alt1_display_fuel", "")),
        ("ALT2 " + str(d.get("alt2_airport", "")), d.get("alt2_display_fuel", "")),
        ("FINAL RES", d.get("final_reserve", "")),
    ]

    # Preserve the existing row height and the overall flight-box geometry.
    # The first three fields are the small navigation/performance fields;
    # the remaining four retain the fuel/alternate fields.
    widths = [
        w * 0.11,   # DIST NM
        w * 0.07,   # CI
        w * 0.12,   # FL
        w * 0.17,   # TRIP FUEL
        w * 0.18,   # ALT1
        w * 0.18,   # ALT2
        w * 0.17,   # FINAL RES
    ]

    cx = x
    for i, ((label, value), cell_w) in enumerate(zip(fuel_values, widths)):
        c.rect(cx, fuel_y, cell_w, fuel_h)
        cell_text(c, cx, fuel_y, cell_w, fuel_h, label, value, 5.5, 8, 5)
        cx += cell_w

    # --------------------------------------------------------
    # PAX / TOTAL FUEL / ENDURANCE — LOCKED MASTER LAYOUT
    # --------------------------------------------------------
    pax_h = 32
    pax_y = fuel_y - pax_h
    pax_w = 78
    total_w = 115
    endurance_w = w - pax_w - total_w

    c.rect(x, pax_y, pax_w, pax_h)
    c.rect(x + pax_w, pax_y, total_w, pax_h)
    c.rect(x + pax_w + total_w, pax_y, endurance_w, pax_h)

    px = x
    padding = 8
    fit_text(c, "PAX", px + padding, pax_y + pax_h - 12,
             35, 9, 6, 5, "Helvetica-Bold")
    fit_text(c, d.get("pax", ""), px + padding, pax_y + 6,
             35, 14, 8, 5, "Helvetica-Bold")
    line(c, px + 40, pax_y + 7, px + pax_w - 8, pax_y + 7)

    tx = x + pax_w
    fit_text(c, "REQ FUEL", tx + 8, pax_y + pax_h - 12,
             65, 9, 6, 5, "Helvetica-Bold")
    fit_text(c, d.get("min_fuel", ""), tx + 8, pax_y + 6,
             58, 14, 8, 5, "Helvetica-Bold")
    line(c, tx + 66, pax_y + 7, tx + total_w - 8, pax_y + 7)

    ex = x + pax_w + total_w
    cell_text(c, ex, pax_y, endurance_w, pax_h,
              "ENDURANCE", d.get("min_endurance", ""), 6, 8, 5)

    # --------------------------------------------------------
    # WEIGHTS — LOCKED MASTER LAYOUT
    # --------------------------------------------------------
    weight_h = 32
    weight_y = pax_y - weight_h
    weight_values = [
        ("ZFW", d.get("zfw", "")),
        ("T/O", d.get("towt", "")),
        ("LAND", d.get("lndwt", "")),
        ("UDL", (_fmt_weight(d.get("underload")) + " " + str(d.get("underload_limit") or "")).strip()),
    ]
    weight_w = w / 4
    for i, (label, value) in enumerate(weight_values):
        cx = x + i * weight_w
        c.rect(cx, weight_y, weight_w, weight_h)
        cell_text(c, cx, weight_y, weight_w, weight_h, label, value, 6, 8, 5)

    # --------------------------------------------------------
    # BOTTOM AREA — MATCH THE PHYSICAL YOKE EXAMPLE
    # --------------------------------------------------------
    bottom_y = y
    bottom_top = weight_y
    bottom_h = bottom_top - bottom_y

    # The right-hand manual column remains 25% of the flight panel.
    # This is the same outer boundary as the established layout.
    right_w = w * 0.25
    left_w = w - right_w
    right_x = x + left_w

    # --------------------------------------------------------
    # LEFT SIDE: CONT / TAXI / EXTRA / NOTES
    # --------------------------------------------------------
    # This row sits immediately below the weights, as on the physical yoke.
    info_h = 36
    info_top = bottom_top
    info_bottom = info_top - info_h

    small_w = left_w * 0.19
    notes_w = w - 3 * small_w   # captain box takes the rest of the row
    cont_x = x
    taxi_x = cont_x + small_w
    extra_x = taxi_x + small_w
    notes_x = extra_x + small_w

    for xx, label, width in (
        (cont_x, "CONT", small_w),
        (taxi_x, "TAXI", small_w),
        (extra_x, "EXTRA", small_w),
        (notes_x, "CPT", notes_w),
    ):
        c.rect(xx, info_bottom, width, info_h)
        fit_text(c, label, xx + 6, info_top - 12,
                 width - 12, 10, 5.5, 4.5, "Helvetica-Bold")

    fit_text(c, d.get("captain", ""), notes_x + 6, info_top - 24,
             notes_w - 12, 9, 7, 3.5, "Helvetica-Bold")
    fit_text(c, d.get("cont_fuel", ""), cont_x + 6, info_top - 27,
             small_w - 12, 12, 7, 4.5, "Helvetica-Bold")
    fit_text(c, d.get("taxi", ""), taxi_x + 6, info_top - 27,
             small_w - 12, 12, 7, 4.5, "Helvetica-Bold")
    fit_text(c, d.get("cont_time", ""), extra_x + 6, info_top - 27,
             small_w - 12, 12, 7, 4.5, "Helvetica-Bold")

    # One horizontal divider, leaving the large lower area open for notes.

    # --------------------------------------------------------
    # LEFT SIDE: MANUAL ATIS / DEP / ATIS / FA AREA
    # --------------------------------------------------------
    # No vertical divisions — this reproduces the open handwritten area.
    manual_bottom = bottom_y + 6
    manual_top = info_bottom
    manual_h = manual_top - manual_bottom

    manual_labels = ("ATIS:", "DEP:", "ATIS:", "Crew:")
    row_h = manual_h / 4
    for i, label in enumerate(manual_labels):
        yy = manual_top - (i + 1) * row_h
        fit_text(c, label, x + 7, yy + row_h - 22,
                 35, 10, 6, 4.5, "Helvetica-Bold")
        # Writing line extends across the left manual area.
        line(c, x + 38, yy + row_h - 25,
             right_x - 7, yy + row_h - 25)

    # --------------------------------------------------------
    # RIGHT SIDE: CPT / NAME / D=A= / CTOT / SPECIALS / PBAY / DGR
    # --------------------------------------------------------
    # Heights are fixed relative to the existing bottom area so the outer
    # flight panel and all upper rows remain unchanged.
    name_h = 36
    d_h = 21
    a_h = 21
    ctot_h = 25
    blank_h = 25
    specials_h = 43
    pbay_h = bottom_h - name_h - d_h - a_h - ctot_h - blank_h - specials_h

    top = info_bottom

    name_bottom = top
    line(c, right_x, bottom_y, right_x, top)

    # Header: "red box" sits above D = and A =.
    hdr_h = 13
    hdr_bottom = top - hdr_h
    fit_text(c, "Red Box", right_x + 7, hdr_bottom + 4,
             right_w - 14, 9, 6, 4.5, "Helvetica-Bold", align="center")

    # D =
    d_bottom = hdr_bottom - d_h
    fit_text(c, "D =", right_x + 6, d_bottom + 6,
             25, 9, 6, 4.5, "Helvetica-Bold")
    line(c, right_x + 28, d_bottom + 6, x + w - 7, d_bottom + 6)

    # A =
    a_bottom = d_bottom - a_h
    line(c, right_x, a_bottom, x + w, a_bottom)
    fit_text(c, "A =", right_x + 6, a_bottom + 6,
             25, 9, 6, 4.5, "Helvetica-Bold")
    line(c, right_x + 28, a_bottom + 6, x + w - 7, a_bottom + 6)

    # CTOT
    ctot_bottom = a_bottom - ctot_h
    line(c, right_x, ctot_bottom, x + w, ctot_bottom)
    fit_text(c, "CTOT:", right_x + 6, ctot_bottom + 8,
             right_w - 12, 10, 6, 4.5, "Helvetica-Bold")
    line(c, right_x + 32, ctot_bottom + 7, x + w - 7, ctot_bottom + 7)

    # SPECIALS takes the remaining height above PBAY / DGR.
    specials_bottom = bottom_y + 38
    line(c, right_x, specials_bottom, x + w, specials_bottom)
    fit_text(c, "SPECIALS", right_x + 7, ctot_bottom - 14,
             right_w - 14, 10, 6, 4.5, "Helvetica-Bold")

    # PBAY / DGR bottom boxes.
    line(c, right_x + right_w / 2, bottom_y,
         right_x + right_w / 2, specials_bottom)
    fit_text(c, "PBAY", right_x + 5, specials_bottom - 13,
             right_w / 2 - 10, 9, 5.5, 4.5, "Helvetica-Bold")
    fit_text(c, "DGR", right_x + right_w / 2 + 5, specials_bottom - 13,
             right_w / 2 - 10, 9, 5.5, 4.5, "Helvetica-Bold")

def create_yoke(output):
    flights = output["flights"]
    c = canvas.Canvas("FlightYoke.pdf", pagesize=A4)
    page_w, page_h = A4
    margin = 18
    gap = 8
    panel_w = (page_w - (2 * margin) - gap) / 2
    panel_h = (page_h - (2 * margin) - gap) / 2
    positions = [
        (margin, margin + panel_h + gap),
        (margin + panel_w + gap, margin + panel_h + gap),
        (margin, margin),
        (margin + panel_w + gap, margin),
    ]
    for i in range(4):
        d = flights[i] if i < len(flights) else None
        x, y = positions[i]
        flight_panel(c, x, y, panel_w, panel_h, d)
    c.save()


# ============================================================
# GRID YOKE — ALTERNATIVE LAYOUT (spreadsheet-style, 6 columns)
# ============================================================
# Selected with:  python magicscript.py FlightGroup.pdf --yoke=grid
# Four flights per A4 page, each panel a 25-row grid.  Boxes the script
# cannot fill from the FlightGroup PDF are left blank for writing in.

from reportlab.lib.colors import HexColor, black

GRID_BLUE = HexColor("#b4c7e7")
GRID_GREEN = HexColor("#c5e0b4")
GRID_YELLOW = HexColor("#ffe699")
GRID_GREY = HexColor("#e4e9f0")

# Relative column widths and row heights of the grid.
GRID_COLS = (62, 66, 56, 71, 67, 70)
GRID_ROWS = [26.6] * 8 + [22] + [20.8] * 12 + [25] * 4

GRID_LIST_LABELS = ("ATLR", "FUEL", "CTOT", "FINAL", "PAX", "INF", "M/A",
                    "UM", "WHC F", "WHC N", "CARGO", "IRG")

# Fixed airport information that is not in the FlightGroup PDF.
# Keyed by IATA code.  Add or correct airports here.
#   atis = ATIS frequency printed in the DEP / ARR ATIS row
#   tl   = transition level printed under the arrival time
AIRPORT_INFO = {
    "JNB": {"atis": "126.20", "tl": "TL90"},
    "CPT": {"atis": "127.60/127.00", "tl": "TL85"},
    "MRU": {"atis": "", "tl": "FL50"},
}

# ICAO -> IATA codes used when the FlightGroup PDF itself does not pair
# them (pairs such as "FAOR/JNB" found in the PDF always take priority).
ICAO_TO_IATA = {
    "FAOR": "JNB", "FACT": "CPT", "FALE": "DUR", "FAPE": "PLZ",
    "FAEL": "ELS", "FAGG": "GRJ", "FABL": "BFN", "FAKN": "MQP",
    "FALA": "HLA", "FAKM": "KIM", "FAUP": "UTN", "FAPP": "PTG",
    "FIMP": "MRU", "FMEE": "RUN", "FMMI": "TNR", "FQMA": "MPM",
    "FVRG": "HRE", "FVFA": "VFA", "FBSK": "GBE", "FYWH": "WDH",
    "FLKK": "LUN", "FDSK": "SHO", "FXMM": "MSU", "FQVL": "VNX",
}


def build_iata_map(all_text):
    mapping = dict(ICAO_TO_IATA)
    for icao, iata in re.findall(r"\b([A-Z]{4})/([A-Z]{3})\b", all_text):
        mapping[icao] = iata
    return mapping


def grid_panel(c, x, y, w, h, d, sector, iata):
    d = d or {}
    diffs = d.get("aircraft_differences") or {}

    total_w = float(sum(GRID_COLS))
    colx = [x]
    for cw in GRID_COLS:
        colx.append(colx[-1] + w * cw / total_w)
    scale = h / float(sum(GRID_ROWS))
    rowtop = [y + h]
    for rh in GRID_ROWS:
        rowtop.append(rowtop[-1] - rh * scale)

    BOLD, VALUE = "Helvetica-Bold", "Helvetica-BoldOblique"

    def box(c0, c1, r0, r1, text=None, size=7, font=BOLD, fill=None,
            align="center", label=None):
        bx, bw = colx[c0], colx[c1 + 1] - colx[c0]
        top, bottom = rowtop[r0], rowtop[r1 + 1]
        bh = top - bottom
        if fill is not None:
            c.setFillColor(fill)
            c.rect(bx, bottom, bw, bh, stroke=0, fill=1)
            c.setFillColor(black)
        c.setLineWidth(0.5)
        c.rect(bx, bottom, bw, bh)
        if label:
            fit_text(c, label, bx + 2.5, top - 7, bw - 5, 6,
                     5, 4, BOLD)
        if text not in (None, ""):
            text = str(text)
            baseline = bottom + (bh - size * 0.72) / 2.0
            if label:
                baseline -= 2
            fit_text(c, text, bx + 2.5, baseline, bw - 5, size * 1.15,
                     size, 4, font, align=align)

    def diff(key):
        return _clean_diff_value(diffs.get(key))

    def code(icao):
        icao = (str(icao or "").split("/")[0]).strip().upper()
        return iata.get(icao, icao)

    dep, arr = code(d.get("departure")), code(d.get("destination"))
    dep_info, arr_info = AIRPORT_INFO.get(dep, {}), AIRPORT_INFO.get(arr, {})
    flight_no = re.sub(r"^[A-Z]+", "", str(d.get("flight") or ""))
    reg = str(d.get("registration") or "").replace("-", "").upper()
    elev = d.get("destination_elevation")

    # Rows 1-2: flight, sector, bays, final fuel, crew.
    box(0, 0, 0, 0, flight_no, 9)
    box(1, 1, 0, 0, sector if d else "", 9)
    box(2, 2, 0, 0)
    box(3, 3, 0, 0)
    box(4, 4, 0, 0, "FINAL FUEL", 5.5, fill=GRID_GREEN)
    box(5, 5, 0, 0)
    box(0, 1, 1, 1, d.get("captain"), 7, align="left")
    box(2, 2, 1, 1, "DEP BAY", 5.5)
    box(3, 3, 1, 1, "ARR BAY", 5.5)
    box(4, 5, 1, 1, "", 7)

    # Rows 3-8: route, times, alternates, clearance.
    box(0, 0, 2, 2, "DEP", 7, fill=GRID_BLUE)
    box(1, 1, 2, 2)
    box(2, 2, 2, 2, "FL", 7, fill=GRID_BLUE)
    box(3, 3, 2, 2, d.get("flight_level"), 9)
    box(4, 4, 2, 2)
    box(5, 5, 2, 2, "ARR", 7, fill=GRID_BLUE)

    box(0, 0, 3, 3, dep, 9, VALUE)
    box(1, 1, 3, 3)
    box(2, 2, 3, 3, "EET", 7, fill=GRID_BLUE)
    box(3, 3, 3, 3, d.get("flight_time"), 9)
    box(4, 4, 3, 3)
    box(5, 5, 3, 3, arr, 9, VALUE)

    box(0, 0, 4, 4, d.get("etd"), 9, VALUE)
    box(1, 1, 4, 4, "PLAN PAX", 5)
    box(2, 2, 4, 4, "ALT 1", 6.5)
    box(3, 3, 4, 4, str(d.get("alt1_airport") or "").split("/")[0], 7.5)
    box(4, 4, 4, 4, d.get("alt1_fuel"), 7.5)
    box(5, 5, 4, 4, d.get("scheduled_arrival"), 9, VALUE)

    box(0, 0, 5, 5, reg[-3:] if reg else "", 7.5)
    box(1, 1, 5, 5, d.get("pax"), 7.5, VALUE)
    box(2, 2, 5, 5, "ALT2", 6.5)
    box(3, 3, 5, 5, str(d.get("alt2_airport") or "").split("/")[0], 7.5)
    box(4, 4, 5, 5, d.get("alt2_fuel"), 7.5)
    box(5, 5, 5, 5, arr_info.get("tl", ""), 7.5)

    box(0, 0, 6, 6)
    box(1, 4, 6, 7, label="CLEARANCE")
    box(5, 5, 6, 6, f"({elev}')" if elev else "", 7.5)
    box(0, 0, 7, 7, fill=GRID_GREEN)
    box(5, 5, 7, 7, _fmt_weight(d.get("max_ldw")), 8, VALUE, fill=GRID_GREEN)

    # Row 9: ATIS / cabin headings.
    box(0, 1, 8, 8, "DEP ATIS", 5, fill=GRID_GREY)
    box(2, 2, 8, 8, dep_info.get("atis", ""), 6)
    box(3, 3, 8, 8, arr_info.get("atis", ""), 6)
    box(4, 4, 8, 8, "ARR ATIS", 5, fill=GRID_GREY)
    box(5, 5, 8, 8, "CABIN", 5.5, fill=GRID_GREEN)

    # Rows 10-21: write-in area with the load list.
    first, last = 9, 9 + len(GRID_LIST_LABELS) - 1
    box(0, 0, first, last)
    box(1, 1, first, last)
    for i, label in enumerate(GRID_LIST_LABELS):
        box(2, 2, first + i, first + i, label, 5.5,
            fill=GRID_GREEN if i < 4 else None)
        box(3, 3, first + i, first + i)
    box(4, 4, first, last)
    box(5, 5, first, last)

    # Rows 22-25: weights and aircraft differences.
    r = last + 1
    italic = "Helvetica-BoldOblique"
    box(0, 0, r, r, diff("Certification"), 6.5, italic, fill=GRID_YELLOW)
    box(1, 1, r, r, "CAT", 6)
    box(2, 2, r, r, diff("Category of Aircraft"), 6.5)
    box(3, 3, r, r, "IFS FUEL", 5.5, italic)
    box(4, 4, r, r, "V1", 6)
    box(5, 5, r, r, diff("V1 Aural enabled"), 6.5, fill=GRID_YELLOW)

    box(0, 0, r + 1, r + 1, _fmt_weight(d.get("max_tow")), 6.5, italic)
    box(1, 1, r + 1, r + 1, "DUAL BATT", 5.5)
    box(2, 2, r + 1, r + 1, diff("Dual Battery"), 6.5)
    box(3, 3, r + 1, r + 1)
    box(4, 4, r + 1, r + 1, "1000", 6)
    box(5, 5, r + 1, r + 1, diff("‘1000ft’ radio call"), 6.5)

    box(0, 0, r + 2, r + 2, _fmt_weight(d.get("max_ldw")), 6.5, italic)
    box(1, 1, r + 2, r + 2, "FLAP 15", 6)
    box(2, 2, r + 2, r + 2, diff("Flap 15 Normal Landing"), 6.5, italic)
    box(3, 3, r + 2, r + 2, "RECOM FUEL", 5, italic)
    box(4, 4, r + 2, r + 2, "500", 6)
    box(5, 5, r + 2, r + 2, diff("‘500ft’ radio call"), 6.5, fill=GRID_YELLOW)

    box(0, 0, r + 3, r + 3, _fmt_weight(d.get("max_zfw")), 6.5, italic)
    box(1, 1, r + 3, r + 3, "SFP", 6)
    box(2, 2, r + 3, r + 3, _display_difference(
        "Short Field Performance (SFP)", diffs.get("Short Field Performance (SFP)")) or "", 6.5)
    box(3, 3, r + 3, r + 3)
    box(4, 4, r + 3, r + 3, "MIN", 6)
    box(5, 5, r + 3, r + 3, diff("‘Minimums’ radio call"), 6.5)

    # Heavier outline around the whole panel.
    c.setLineWidth(1.2)
    c.rect(x, y, w, h)
    c.setLineWidth(1)


def create_grid_yoke(output):
    flights = output["flights"]
    iata = output.get("iata") or dict(ICAO_TO_IATA)
    c = canvas.Canvas("FlightYoke.pdf", pagesize=A4)
    page_w, page_h = A4
    margin = 18
    gap = 10
    panel_w = (page_w - (2 * margin) - gap) / 2
    panel_h = (page_h - (2 * margin) - gap) / 2
    positions = [
        (margin, margin + panel_h + gap),
        (margin + panel_w + gap, margin + panel_h + gap),
        (margin, margin),
        (margin + panel_w + gap, margin),
    ]
    for i in range(4):
        d = flights[i] if i < len(flights) else None
        px, py = positions[i]
        grid_panel(c, px, py, panel_w, panel_h, d, i + 1, iata)
    c.save()


def weight_value(value):
    if value is None:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except Exception:
        return None

# ============================================================
# FINAL BRIEFING RULES / DYNAMIC AIRCRAFT DIFFERENCES
# ============================================================

def find_ng_differences_pdf(folder):
    candidates = sorted(
        Path(folder).glob("NG differences*.pdf"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )
    return candidates[0] if candidates else None


def expand_aircraft_header(token):
    parts = [p.strip().upper() for p in token.split("/") if p.strip()]
    if not parts:
        return []
    first = parts[0]
    prefix = first[:-1]
    result = [first]
    for part in parts[1:]:
        if len(part) == 1:
            result.append(prefix + part)
        elif len(part) == len(first) - 1 and prefix and part.startswith(prefix):
            result.append(part)
        else:
            result.append(part)
    return result


def build_dynamic_aircraft_map(pdf_path):
    mapping = {}
    reader = PdfReader(str(pdf_path))
    for page in reader.pages:
        text = page.extract_text() or ""
        for line in text.splitlines():
            if not re.search(r"\bDESCRIPTION\s+", line, re.IGNORECASE):
                continue
            m = re.search(r"\bDESCRIPTION\s+(.+?)\s*$", line, re.IGNORECASE)
            if not m:
                continue
            groups = m.group(1).strip().split()
            for group in groups:
                for aircraft in expand_aircraft_header(group):
                    mapping[aircraft] = group
    return mapping


# Values used in the CrewBriefing NG configuration tables.
# Longest alternatives come first so e.g. YES (1 Pos) is not split into YES.
# A value must be a whole token.  Without the boundaries below, letters inside
# ordinary words were read as values: the "d" at the end of "installed" (from
# the wrapped "Cargo Compartment Fire Extinguisher bottles installed" label)
# matched the "D" alternative and shifted every value one column to the right.
DIFF_VALUE_RE = re.compile(
    r"""
    (?<![A-Za-z0-9])
    (?:
    YES\s*\(\d+\s*Pos\)|
    Plus\s+\d+|
    YES|NO|
    (?:158|50|\d+)ft\s+AGL|
    \d+\s*mins|
    \d+B1|\d+K|
    CAT\s+III\s+A|
    Baro\s+VNAV(?:\s+\(I\))?|
    FLAP/VREF|FULL\s+EXTEND|FLAP\s*>\s*(?:5|25)|
    ABOVE\s+A/H|BELOW\s+A/H|
    \d+\s+to\s+\d+|
    COMBINED|SEPARATE|ON/OVHT|OFF/OVHT|
    EASA|FAA|Prohibited|Allowed|D|C|
    Quarts|Liters|%|TWO|ONE|Totalizer|DIAL|ND|TRK|HDG|VREF|
    Decide|\d+\s+Above|APR\s+DH|
    \d+
    )
    (?![A-Za-z0-9])
    """,
    re.IGNORECASE | re.VERBOSE
)

# Row descriptions in the supplied NG Differences PDF.
# These are labels, not aircraft-specific values.
DIFF_LABELS = [
    "MTOW",
    "MLW",
    "MZFW",
    "Certification",
    "Single Channel Autopilot Operation",
    "CAT II/III Autoland Tailwind Flap 30 (kts)",
    "Flap 15 Normal Landing",
    "Maximum Tailwind Component (kts)",
    "Category of Aircraft",
    "Short Field Performance (SFP)",
    "Oxygen Bottle Size cu ft",
    "Crew Oxygen mask & smoke goggle",
    "WINDOW HEAT light",
    "ALT INTV",
    "CAT II/IIIA",
    "RNAV",
    "HDG Select Takeoff Roll Mode",
    "VOR/LOC arms LNAV",
    "SPD INTV",
    "Wings Level Takeoff Roll Mode",
    "Intercept G/S BEFORE LOC intercept",
    "Dual Battery",
    "Engine Thrust Rating",
    "Oil Quantity Indicator",
    "Fuel Flow Indications on Upper Display",
    "EGT Readouts, MCT limit exceeded colour",
    "Compact Eng Display After Engine Start",
    "Cargo Compartment Fire Extinguisher",
    "APU fire bottle discharge on ground",
    "Flight Control Surface Position Indicator",
    "Flap Load Relief Light",
    "Flap Load Relief",
    "Leading Edge Slats FULL EXTEND",
    "Speed Brake Load Alleviation System",
    "Current Mach/Groundspeed",
    "Landing Altitude Indication",
    "Voice “Airspeed Low” Alert",
    "Track Up display",
    "Navigation Performance Scales",
    "Radio Altitude on ADI",
    "Range Arcs",
    "Rising Runway",
    "V1 Aural enabled",
    "Vertical Situation Display",
    "VOR Course lines displayed",
    "VREF Indication",
    "VREF + 15 (white bug)",
    "VREF + 20 (white bug)",
    "ALTN DEST",
    "ABEAM points",
    "Arm LNAV for T/O",
    "Arm VNAV for T/O",
    "NEAREST APTS",
    "NEARST APTS",
    "FMC",
    "Dual GPS",
    "Fuel Quanitity Indicator",
    "Gear Down Dispatch (AFM Appendix 11)",
    "Audio Altitude Alert",
    "Predictive Windshear",
    "‘1000ft’ radio call",
    "‘500ft’ radio call",
    "‘Approaching Minimums’ radio call",
    "‘Minimums’ radio call",
]

DIFF_LABELS_SORTED = sorted(set(DIFF_LABELS), key=len, reverse=True)


def _diff_header_groups(line):
    """Return [(group, start, centre)] for a 'DESCRIPTION  FGC  FGD/FGE ...'
    header line of the layout-preserved page text, or []."""
    m = re.search(r"\bDESCRIPTION\b", line)
    if not m:
        return []
    groups = []
    for t in re.finditer(r"\S+", line[m.end():]):
        start = m.end() + t.start()
        end = m.end() + t.end()
        groups.append((t.group(0), start, (start + end) / 2.0))
    return groups


def _diff_row_label(line, first_group_start):
    for label in DIFF_LABELS_SORTED:
        m = re.search(
            r"(?<![A-Za-z0-9])" + re.escape(label) + r"(?![A-Za-z0-9])",
            line,
            re.IGNORECASE
        )
        # The label must sit in the DESCRIPTION column, left of the values.
        if m and m.end() <= first_group_start + 2:
            return label
    return None


def _diff_values_by_column(line, groups):
    """Assign every value on the line to the aircraft column it is printed
    under.  A blank cell therefore stays blank instead of shifting every
    following value one column to the left."""
    found = {}
    region_start = max(0, groups[0][1] - 8)
    for m in DIFF_VALUE_RE.finditer(line, region_start):
        centre = (m.start() + m.end()) / 2.0
        name = min(groups, key=lambda g: abs(g[2] - centre))[0]
        if name not in found:
            found[name] = re.sub(r"\s+", " ", m.group(0)).strip()
    return found


def _diff_split_cell(line, next_line, groups):
    """A few cells hold one value per aircraft letter, e.g. the MTOW of group
    FGX/Y/Z is printed "Y: 71894  X/Z: 79015" (the second number wraps onto
    the next line).  Return {group: {letter: value}} for such a cell."""
    region_start = max(0, groups[0][1] - 8)
    first = re.search(
        r"(?<![A-Za-z0-9])[A-Z](?:/[A-Z])*:", line[region_start:]
    )
    if not first:
        return {}

    seg_start = region_start + first.start()
    seg = line[seg_start:]
    if next_line is not None:
        seg += " " + next_line.strip()

    pairs = re.findall(r"([A-Z](?:/[A-Z])*):\s*(\d+)", seg)
    if not pairs:
        return {}

    centre = (seg_start + len(line.rstrip())) / 2.0
    name = min(groups, key=lambda g: abs(g[2] - centre))[0]

    cell = {}
    for letters, number in pairs:
        for letter in letters.split("/"):
            cell[letter] = number
    return {name: cell}


def _extract_diff_table(page_text):
    lines = page_text.splitlines()

    groups = []
    header_index = None
    for i, line in enumerate(lines):
        groups = _diff_header_groups(line)
        if groups:
            header_index = i
            break

    if not groups:
        return {}

    first_start = groups[0][1]
    rows = {}

    for i in range(header_index + 1, len(lines)):
        line = lines[i]
        label = _diff_row_label(line, first_start)
        if label is None:
            continue

        values = _diff_values_by_column(line, groups)

        # If a wrapped description pushed the values onto the next line.
        if not values and i + 1 < len(lines):
            nxt = lines[i + 1]
            if _diff_row_label(nxt, first_start) is None:
                values = _diff_values_by_column(nxt, groups)

        nxt = lines[i + 1] if i + 1 < len(lines) else None
        if nxt is not None and _diff_row_label(nxt, first_start) is not None:
            nxt = None
        values.update(_diff_split_cell(line, nxt, groups))

        if values:
            rows.setdefault(label, {}).update(values)

    return rows


def parse_ng_differences(pdf_path):
    reader = PdfReader(str(pdf_path))
    tables = {}
    for page in reader.pages:
        # Layout mode keeps the column positions, which is what lets each
        # value be matched to the right aircraft group.
        text = page.extract_text(extraction_mode="layout") or ""
        table = _extract_diff_table(text)
        for description, values_by_group in table.items():
            if description not in tables:
                tables[description] = {}
            tables[description].update(values_by_group)
    return tables


def aircraft_difference_data(registration, pdf_path, ng_tables=None, aircraft_map=None):
    if not registration or not pdf_path:
        return {"group": None, "rows": {}}

    reg = registration.upper().replace("-", "")
    suffix = reg[-3:] if len(reg) >= 3 else reg

    if aircraft_map is None:
        aircraft_map = build_dynamic_aircraft_map(pdf_path)

    group = aircraft_map.get(suffix)
    if not group:
        return {"group": None, "rows": {}}

    if ng_tables is None:
        ng_tables = parse_ng_differences(pdf_path)

    rows = {}
    letter = suffix[-1:]
    for description, values_by_group in ng_tables.items():
        if group in values_by_group:
            value = values_by_group[group]
            if isinstance(value, dict):
                # e.g. group FGX/Y/Z: "Y: 71894  X/Z: 79015"
                value = value.get(letter)
            if value is not None:
                rows[description] = value

    return {"group": group, "rows": rows}


def apply_underload(data, diff_rows=None):
    # Limits come directly from the NG Differences table.
    data["max_tow"] = weight_value((diff_rows or {}).get("MTOW"))
    data["max_ldw"] = weight_value((diff_rows or {}).get("MLW"))
    data["max_zfw"] = weight_value((diff_rows or {}).get("MZFW"))

    zfw = weight_value(data.get("zfw"))
    tow = weight_value(data.get("towt"))
    ldw = weight_value(data.get("lndwt"))

    data["zfw_underload"] = (
        data["max_zfw"] - zfw
        if data["max_zfw"] is not None and zfw is not None else None
    )
    data["tow_underload"] = (
        data["max_tow"] - tow
        if data["max_tow"] is not None and tow is not None else None
    )
    data["ldw_underload"] = (
        data["max_ldw"] - ldw
        if data["max_ldw"] is not None and ldw is not None else None
    )

    candidates = [
        ("TOW", data["tow_underload"]),
        ("LDW", data["ldw_underload"]),
    ]
    candidates = [(name, value) for name, value in candidates if value is not None]

    if candidates:
        controlling, underload = min(candidates, key=lambda item: item[1])
    else:
        controlling, underload = None, None

    data["underload"] = underload
    data["underload_limit"] = controlling
    return data


# ============================================================
# NOTAMS — AIRPORT GROUPED, ONE LOGICAL NOTAM PER LINE
# ============================================================

# NOTAMs whose text matches any of these patterns are removed from the
# briefing.  To remove another kind of NOTAM, add one line to this list
# (regular expression, not case sensitive).  \b means "whole word".
NOTAM_REMOVE_PATTERNS = [
    r"grass\s+cutting",
    r"uas\s+ops",
    r"unmanned\s+(?:aerial\s+)?(?:vehicle|aircraft)",
    r"unmanned\s+aircraft\s+systems",
    r"\buav\b.*\bops\b",
    r"\bdrone\b",
    r"training\s+(?:flight|ops|operation|exercise)",
    r"flight\s+training",
    r"\bTRG\b",
    r"\bRPAS\b",
]

NOTAM_IGNORE_TEXT = re.compile(
    "|".join(NOTAM_REMOVE_PATTERNS),
    re.IGNORECASE
)


def extract_notam_section(all_text):
    match = re.search(
        r"NOTAMs are presented for following ICAO list:",
        all_text,
        re.IGNORECASE
    )
    if not match:
        return ""

    tail = all_text[match.start():]

    fir_match = re.search(
        r"\nFIR\(s\):|\nFIR\s+",
        tail,
        re.IGNORECASE
    )
    if fir_match:
        # Airport NOTAM headings follow the FIR line, so do not cut there.
        pass

    # End airport NOTAM extraction at the first FIR heading that is
    # followed by an actual FIR airport list, not the introductory sentence.
    marker = re.search(
        r"\nFIR\(s\):\s*[A-Z0-9 ]+\s*\n\s*(?:Flight group apt|FIR)",
        tail,
        re.IGNORECASE
    )
    if marker:
        return tail[:marker.start()]

    # Safer fallback: airport NOTAMs end when the first "FIR " heading
    # is followed by NOTAM blocks rather than an airport heading.
    return tail


def extract_grouped_notams(notam_text):
    if not notam_text:
        return []

    lines = notam_text.splitlines()
    groups = []
    current_airport = None
    current = None

    airport_re = re.compile(
        r"^\s*(?:Flight group apt|Adequate airport)\s+([A-Z]{4})\b",
        re.IGNORECASE
    )
    notam_re = re.compile(
        r"^\s*(?P<number>[A-Z]?\d+/\d+)\s+NOTAM[NRC]?\s*"
        r"(?:[A-Z]?\d+/\d+\s*)?"
        r"(?:\[(?P<category>[^\|\]]+)\s*\|\s*(?P<count>[^\]]+)\])?",
        re.IGNORECASE
    )

    def finish():
        nonlocal current
        if not current:
            return

        body = re.sub(r"\s+", " ", current["body"]).strip()

        # Remove the Q-code itself; retain the useful B/C/D/E/F/G information.
        body = re.sub(r"Q\)\s*\S+\s*", "", body, flags=re.IGNORECASE)
        body = re.sub(r"\s*A\)\s*[A-Z]{4}\s*", " ", body, flags=re.IGNORECASE)

        # Keep validity/date, schedule and operational text.
        body = re.sub(r"\s+", " ", body).strip()

        if body:
            current["text"] = body
            groups.append(current)

        current = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        am = airport_re.match(line)
        if am:
            finish()
            current_airport = am.group(1).upper()
            continue

        # CrewBriefing sometimes puts the separator at the end of the
        # preceding E) line instead of on its own line.
        separator = re.search(r"\|\#\d+\|[-\s()IVX,]+", line, re.IGNORECASE)
        if separator:
            before = line[:separator.start()].strip()
            if before:
                line = before
            else:
                line = ""
            finish()
            if not line:
                continue

        nm = notam_re.match(line)
        if nm:
            finish()
            if current_airport is None:
                continue
            current = {
                "airport": current_airport,
                "number": nm.group("number"),
                "category": re.sub(
                    r"\s+", " ",
                    (nm.group("category") or "").strip().lower()
                ),
                "count": (nm.group("count") or "").strip(),
                "body": line[nm.end():].strip(),
            }
            continue

        if current is not None:
            # Ignore page counters and separator-only lines.
            if re.match(r"^NOTAMs Page \d+", line, re.IGNORECASE):
                continue
            if re.match(r"^\|\#\d+\|", line):
                finish()
                continue
            current["body"] += " " + line

    finish()
    return groups


def filter_notams(notams):
    retained = []
    for notam in notams:
        category = notam.get("category", "").lower()
        text = notam.get("text", "")

        if category == "obst" or re.search(r"\bobstacle\b", text, re.IGNORECASE):
            continue
        if NOTAM_IGNORE_TEXT.search(text):
            continue

        retained.append(notam)

    return retained


def extract_and_filter_notams(all_text):
    return filter_notams(extract_grouped_notams(extract_notam_section(all_text)))


# ============================================================
# WEATHER — AIRPORT GROUPED
# ============================================================

# ============================================================
# WEATHER COLOUR HIGHLIGHTS
# ============================================================
# The source PDF prints significant weather (BKN010, BR, FG, CAVOK ...) in
# colour.  The briefing is printed in black and white, so every word that is
# drawn in any non-black colour is wrapped in WX_START / WX_END markers and
# later written in bold with an underline.  The colour itself is not copied.

WX_START = "\ue000"
WX_END = "\ue001"


def _wx_is_colour(rgb):
    # Black, white and greys are not "colour"; red, yellow, green ... are.
    return (max(rgb) - min(rgb)) > 0.15


def _wx_to_rgb(kind, args):
    try:
        v = [float(a) for a in args]
    except Exception:
        return None
    if kind == "g" and len(v) == 1:
        return (v[0],) * 3
    if kind == "rg" and len(v) == 3:
        return tuple(v)
    if kind == "k" and len(v) == 4:
        c, m, y, k = v
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return None


def _wx_op_text(item):
    raw = getattr(item, "original_bytes", None)
    if raw is None:
        raw = str(item).encode("latin-1", "replace")
    return raw.decode("latin-1")


def page_text_with_colour_marks(page):
    """Return (marked_text, plain_text) for one page.  Words drawn in a
    non-black colour are wrapped in WX_START / WX_END."""
    state = {"colour": False}
    stack = []
    shows = []

    def before(op, args, cm, tm):
        o = op.decode("latin-1") if isinstance(op, bytes) else op
        if o == "q":
            stack.append(state["colour"])
        elif o == "Q":
            if stack:
                state["colour"] = stack.pop()
        elif o in ("g", "rg", "k"):
            rgb = _wx_to_rgb(o, args)
            if rgb is not None:
                state["colour"] = _wx_is_colour(rgb)
        elif o in ("sc", "scn"):
            rgb = _wx_to_rgb({1: "g", 3: "rg", 4: "k"}.get(len(args), ""), args)
            if rgb is not None:
                state["colour"] = _wx_is_colour(rgb)
        elif o in ("Tj", "'", '"', "TJ"):
            if o == "TJ":
                items = list(args[0])
            elif o == '"':
                items = [args[2]]
            else:
                items = [args[0]]
            for item in items:
                if isinstance(item, (int, float)):
                    continue
                shows.append((_wx_op_text(item), state["colour"]))

    plain = page.extract_text(visitor_operand_before=before) or ""
    mask = [False] * len(plain)

    # Line the individual text-drawing commands up with the extracted text.
    pos = 0
    for text, coloured in shows:
        if not text.strip():
            continue
        idx = plain.find(text, pos)
        if idx < 0:
            text = text.strip()
            idx = plain.find(text, pos)
        if idx < 0:
            continue
        if coloured:
            for k in range(idx, idx + len(text)):
                mask[k] = True
        pos = idx + len(text)

    out, inside = [], False
    for ch, flagged in zip(plain, mask):
        on = flagged and not ch.isspace()
        if on and not inside:
            out.append(WX_START)
            inside = True
        elif not on and inside:
            out.append(WX_END)
            inside = False
        out.append(ch)
    if inside:
        out.append(WX_END)

    return "".join(out), plain


def extract_weather_groups(page_texts, marked_text=None):
    start_page = None

    for i, text in enumerate(page_texts):
        if re.search(r"WX\s+for\s+Flight\s+Group", text, re.IGNORECASE):
            start_page = i
            break

    if start_page is None:
        return {
            "airports": [],
            "chart_pages": find_first_flight_chart_pages(page_texts),
        }

    airports = []
    current = None
    in_wx = False

    weather_finished = False

    for page_index in range(start_page, len(page_texts)):
        text = page_texts[page_index]
        if marked_text is not None:
            try:
                text = marked_text(page_index)
            except Exception:
                text = page_texts[page_index]

        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            if not line:
                continue

            # Markers must never confuse the keyword tests below.
            probe = line.replace(WX_START, "").replace(WX_END, "")

            # The airport weather section ends dynamically when FlightGroup
            # starts its SIGMET/advisory material.  Do not allow any of that
            # material, or anything after it, into the weather output.
            if re.search(
                r"^(?:SIGMET\(s\)|SIGMET\s+REPORTS?|No Volcanic Ash Advisories|No Tropical Cyclone Advisories|End of WX information)(?:\s|$)",
                probe,
                re.IGNORECASE
            ):
                weather_finished = True
                break

            # Do not allow chart/map text or unrelated WX material to become
            # a continuation of the last TAF.
            if not line:
                continue

            hm = re.match(
                r"^\s*(?:Flight group apt|Adequate airport)\s+([A-Z]{4})\b",
                probe,
                re.IGNORECASE
            )

            if hm:
                if current is not None:
                    airports.append(current)
                current = {
                    "airport": hm.group(1).upper(),
                    "metars": [],
                    "tafs": [],
                }
                in_wx = True
                continue

            if not in_wx or current is None:
                continue

            if re.match(r"^METAR\b", probe, re.IGNORECASE):
                value = re.sub(r"^METAR\s+", "METAR ", line, flags=re.IGNORECASE)
                value = re.sub(r"^(METAR\s+\d{6}Z)\s+METAR\s+", r"\1 ", value, flags=re.IGNORECASE)
                current["metars"].append(value)
                continue

            if re.match(r"^TAF\b", probe, re.IGNORECASE):
                if re.match(r"^TAF\s+No TAF found\.?$", probe, re.IGNORECASE):
                    continue
                current["tafs"].append(line)
                continue

            # Continuation lines belong to the most recent TAF.
            if current["tafs"] and not re.match(
                r"^(?:METAR|TAF|Flight group apt|Adequate airport|The following|WX messages)\b",
                probe,
                re.IGNORECASE
            ):
                current["tafs"][-1] += " " + line

        if weather_finished:
            break

    if current is not None:
        airports.append(current)

    # Remove duplicates while preserving source order.
    clean = []
    seen = set()
    for airport in airports:
        key = airport["airport"]
        if key in seen:
            continue
        seen.add(key)
        clean.append(airport)

    return {
        "airports": clean,
        "chart_pages": find_first_flight_chart_pages(page_texts),
    }


def find_flight_chart_blocks(page_texts):
    """Each flight has its own group of weather chart pages (wind/temperature
    prognostic chart, vertical cross section, significant weather chart),
    followed by a SIGMET chart page that is not used.  Return one entry per
    flight: {"pages": [...], "route": "FAOR-FALE", "valid": "0400"}."""
    blocks = []
    current = None

    for i, text in enumerate(page_texts):
        starts_block = (
            re.search(r"WIND/TEMPERATURE", text)
            and re.search(r"PROGNOSTIC\s+CHART", text)
        )

        if starts_block:
            m = re.search(
                r"PROGNOSTIC\s+CHART\s+([A-Z]{4})\s*-\s*([A-Z]{4})\s+VALID\s+(\d{4})",
                text
            )
            current = {
                "pages": [i],
                "route": f"{m.group(1)}-{m.group(2)}" if m else None,
                "valid": m.group(3) if m else None,
            }
            blocks.append(current)
            continue

        if current is None:
            continue

        # The SIGMET chart (and anything after it) ends the block.
        if re.search(
            r"SIGMET\s+REPORTS|SIGMET CHART|End of displayed on the chart SIGMET reports",
            text,
            re.IGNORECASE
        ):
            current = None
            continue

        if re.search(
            r"VERTICAL CROSS SECTION|FIXED TIME PROGNOSTIC CHART|SIGNIFICANT WEATHER",
            text,
            re.IGNORECASE
        ):
            current["pages"].append(i)
        else:
            current = None

    return blocks


def _flight_minutes(value):
    m = re.match(r"^\s*(\d+):(\d{2})\s*$", str(value or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else -1


def choose_chart_pages(page_texts, flights):
    """Pages of the weather charts for the flight with the longest flight
    time (the earliest of them if several are equal)."""
    blocks = find_flight_chart_blocks(page_texts)

    if not blocks or not flights:
        return find_first_flight_chart_pages(page_texts), None

    best = max(
        range(len(flights)),
        key=lambda i: (_flight_minutes(flights[i].get("flight_time")), -i)
    )
    flight = flights[best]
    route = f'{flight.get("departure")}-{flight.get("destination")}'
    etd = re.sub(r"\D", "", str(flight.get("etd") or ""))

    # 1. same route and same valid time as the flight's departure time
    for block in blocks:
        if block["route"] == route and block["valid"] == etd:
            return block["pages"], flight

    # 2. same route (only if that is unambiguous)
    same_route = [b for b in blocks if b["route"] == route]
    if len(same_route) == 1:
        return same_route[0]["pages"], flight

    # 3. charts are in flight order
    if best < len(blocks):
        return blocks[best]["pages"], flight

    return blocks[0]["pages"], flights[0]


def find_first_flight_chart_pages(page_texts):
    chart_start = None
    sigmet_start = None

    for i, text in enumerate(page_texts):
        if chart_start is None and re.search(
            r"\bWIND/TEMPERATURE\b|\bVERTICAL CROSS SECTION\b|\bPROGNOSTIC CHART\b",
            text,
            re.IGNORECASE
        ):
            chart_start = i

        if chart_start is not None and re.search(
            r"SIGMET\s+REPORTS|SIGMET CHART|End of displayed on the chart SIGMET reports",
            text,
            re.IGNORECASE
        ):
            sigmet_start = i
            break

    if chart_start is None:
        return []

    end = sigmet_start if sigmet_start is not None else len(page_texts)
    return list(range(chart_start, end))


# ============================================================
# EQUIPMENT STRING FROM THE INDIVIDUAL FLIGHT PLAN
# ============================================================

def extract_equipment(text):
    match = re.search(
        r"-B738/[A-Z0-9]+\-(?P<equipment>[A-Z0-9/]+)",
        text,
        re.IGNORECASE
    )
    if match:
        return match.group("equipment").upper()

    match = re.search(
        r"-B738/M-(?P<equipment>[A-Z0-9/]+)",
        text,
        re.IGNORECASE
    )
    return match.group("equipment").upper() if match else None


# ============================================================
# BUILD FINAL DATA — KEEP FLIGHTYOKE DATA UNCHANGED
# ============================================================

def build_results(pdf_file):
    reader = PdfReader(pdf_file)
    page_texts = [page.extract_text() or "" for page in reader.pages]
    all_text = "\n".join(page_texts)

    flights = find_flight_sections(all_text)

    ng_pdf = find_ng_differences_pdf(Path(pdf_file).parent)
    ng_tables = parse_ng_differences(ng_pdf) if ng_pdf else {}
    aircraft_map = build_dynamic_aircraft_map(ng_pdf) if ng_pdf else {}

    results = []

    for flight in flights:
        data = extract_flight(flight["text"], flight)
        data["equipment"] = extract_equipment(flight["text"])

        diff_data = aircraft_difference_data(
            data.get("registration"),
            ng_pdf,
            ng_tables=ng_tables,
            aircraft_map=aircraft_map,
        )
        data["aircraft_group"] = diff_data["group"]
        data["aircraft_differences"] = diff_data["rows"]

        apply_underload(data, diff_data["rows"])
        results.append(data)

    notams = extract_and_filter_notams(all_text)
    def marked_text(page_index):
        return page_text_with_colour_marks(reader.pages[page_index])[0]

    weather = extract_weather_groups(page_texts, marked_text)

    chart_pages, chart_flight = choose_chart_pages(page_texts, results)
    weather["chart_pages"] = chart_pages
    weather["chart_flight"] = chart_flight

    return {
        "flights": results,
        "notams": notams,
        "weather": weather,
        "ng_pdf": str(ng_pdf) if ng_pdf else None,
        "iata": build_iata_map(all_text),
    }


# ============================================================
# BRIEFING OUTPUT — AGREED STRUCTURE
# ============================================================

def _fmt_weight(value):
    if value is None:
        return ""
    try:
        if float(value).is_integer():
            return str(int(value))
    except Exception:
        pass
    return str(value)


# ============================================================
# LOCKED NG DIFFERENCES FILTER RULES
# ============================================================
# The parser/extractor and aircraft identification are unchanged.
# These rules operate only on the DESCRIPTION column and decide
# what is displayed after extraction.
#
# value            = display the value only (no description prefix)
# certification    = display EASA/FAA only
# sfp              = YES 2 POS / YES 1 POS / NO
# yes_if           = display only when the value is YES
# no_if            = display only when the value is NO
# one_only         = ONE is kept; TWO is ignored
# not_yes          = YES ignored; any other value kept
# cargo_fire       = "Cargo fire bottles" + value
#
DIFF_RULES = {label: "ignore" for label in DIFF_LABELS}
DIFF_RULES.update({
    # Values retained for the underload/RTOW calculations.
    "MTOW": "value",
    "MLW": "value",
    "MZFW": "value",

    # Reviewed display rules.
    "Certification": "certification",
    "Category of Aircraft": "value",
    "Short Field Performance (SFP)": "sfp",
    "Crew Oxygen mask & smoke goggle": "value",
    "ALT INTV": "value",
    "SPD INTV": "value",
    "Intercept G/S BEFORE LOC intercept": "yes_if",
    "Dual Battery": "value",
    "Engine Thrust Rating": "value",
    "Cargo Compartment Fire Extinguisher": "cargo_fire",
    "Track Up display": "value",
    "V1 Aural enabled": "no_if",
    "ABEAM points": "no_if",
    "FMC": "one_only",
    "Dual GPS": "no_if",
    "Audio Altitude Alert": "no_if",
    "‘1000ft’ radio call": "no_if",
    "‘Approaching Minimums’ radio call": "not_yes",
    "‘Minimums’ radio call": "no_if",
    "Voice “Airspeed Low” Alert": "no_if",
})

# Additional locked filter rule: Category of Aircraft = KEEP.
DIFF_RULES["Category of Aircraft"] = "value"


def _clean_diff_value(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _display_difference(description, value):
    rule = DIFF_RULES.get(description, "ignore")
    value = _clean_diff_value(value)
    if rule == "ignore" or not value:
        return None

    upper = value.upper()

    if rule == "value":
        return value

    if rule == "certification":
        if upper in {"EASA", "FAA"}:
            return upper
        return value

    if rule == "sfp":
        # Source values are normally YES (2 Pos), YES (1 Pos), or NO.
        m = re.match(r"YES\s*\(\s*(\d+)\s*POS\s*\)", value, re.IGNORECASE)
        if m:
            return f"YES {m.group(1)} POS"
        m = re.match(r"YES\s+(?:PLUS\s+)?(\d+)\s*POS", value, re.IGNORECASE)
        if m:
            return f"YES {m.group(1)} POS"
        if upper == "YES":
            return "YES"
        if upper == "NO":
            return "NO"
        return value

    if rule == "yes_if":
        return value if upper == "YES" else None

    if rule == "no_if":
        return value if upper == "NO" else None

    if rule == "one_only":
        return value if upper == "ONE" else None

    if rule == "not_yes":
        return None if upper == "YES" else value

    if rule == "cargo_fire":
        return f"Cargo fire bottles {value}"

    return None


def _filtered_difference_rows(rows):
    result = []
    for description, value in rows.items():
        shown = _display_difference(description, value)
        if shown is not None and description not in {"MTOW", "MLW", "MZFW"}:
            # MTOW/MLW/MZFW are retained by the parser and used by the
            # underload/RTOW calculations, but are not repeated in the
            # AIRCRAFT DIFFERENCES text block.
            result.append((description, shown))
    return result


def _difference_blocks(output):
    """Build aircraft-difference blocks once per aircraft registration.

    NG differences are aircraft-based, not flight-based.  The reviewed
    filter rules decide what is displayed for each registration.
    """
    groups = {}
    order = []

    for d in output.get("flights", []):
        reg = (d.get("registration") or "").strip().upper()
        if not reg:
            continue
        if reg not in groups:
            groups[reg] = d
            order.append(reg)

    blocks = []
    for reg in order:
        d = groups[reg]
        rows = _filtered_difference_rows(d.get("aircraft_differences") or {})
        if rows:
            blocks.append((reg, rows))

    return blocks


def _underload_row(flights, max_key, actual_key, under_key):
    cells = []
    for d in flights:
        maximum = _fmt_weight(d.get(max_key))
        actual = _fmt_weight(d.get(actual_key))
        under = _fmt_weight(d.get(under_key))
        cells.append(f"{maximum} - {actual} = {under} KG" if maximum and actual and under else "--")
    return "    ".join(cells)


def _brief_notam(n):
    """Compact NOTAM: number | validity | operational effect."""
    text = re.sub(r"\s+", " ", n.get("text", "")).strip()
    number = n.get("number", "")

    dates = re.search(r"\bB\)\s*(\d{10})\s*C\)\s*(\d{10})", text, re.IGNORECASE)
    date_part = f"{dates.group(1)}-{dates.group(2)}" if dates else ""
    if not date_part and re.search(r"\bC\)\s*PERM\b", text, re.IGNORECASE):
        date_part = "PERM"

    operational = text
    operational = re.sub(r"\bB\)\s*\d{10}", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bC\)\s*\d{10}", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bD\)\s*.*?(?=\bE\))", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bE\)\s*", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bC\)\s*PERM\b", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bPage\s+\d+\s+of\s+\d+\s+Total\s+Pages\b", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bQ\)\s*\S+", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\bA\)\s*[A-Z]{4}", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"\s+", " ", operational).strip(" -")
    operational = re.sub(r"^EST\s+", "", operational, flags=re.IGNORECASE)
    operational = re.sub(r"^PERM\s+", "", operational, flags=re.IGNORECASE)
    first = re.split(r"(?<=[.!?])\s+|\s+REF\s+NOTAM\b", operational, maxsplit=1, flags=re.IGNORECASE)[0].strip(" .")
    if len(first) > 180:
        first = first[:177].rsplit(" ", 1)[0] + "..."
    return " | ".join(p for p in (number, date_part, first) if p)


UNDERLOAD_TABLE_MARKER = "@@UNDERLOAD_TABLE@@"


def briefing_logical_lines(output):
    lines = ["FLIGHT BRIEFING", "", "UNDERLOAD", ""]
    flights = output.get("flights", [])[:4]

    if flights:
        lines.append(UNDERLOAD_TABLE_MARKER)
        lines.append("")

    blocks = _difference_blocks(output)
    if blocks:
        lines.append("AIRCRAFT DIFFERENCES")
        lines.append("")
        for registration, rows in blocks:
            lines.append(registration)
            for description, shown in rows:
                lines.append(f"{description} | {shown}")
            lines.append("")

    weather_airports = output.get("weather", {}).get("airports", [])
    if weather_airports:
        lines.append("WEATHER")
        lines.append("")
        for airport in weather_airports:
            lines.append(airport["airport"])
            for metar in airport.get("metars", []):
                lines.append(metar)
            for taf in airport.get("tafs", []):
                if re.match(r"^TAF\s+No TAF found\.?$", taf, re.IGNORECASE):
                    continue
                lines.append(taf)
            lines.append("")

    notams = output.get("notams", [])
    if notams:
        lines.append("NOTAMS")
        lines.append("")
        current_airport = None
        for n in notams:
            airport = n.get("airport") or "UNKNOWN"
            if airport != current_airport:
                if current_airport is not None:
                    lines.append("")
                lines.append(airport)
                current_airport = airport
            lines.append(_brief_notam(n))
            lines.append("")

    return lines

def create_briefing(output, source_pdf):
    from reportlab.lib.units import mm
    from pypdf import PdfReader as PR, PdfWriter

    base_pdf = "Briefing_base.pdf"
    c = canvas.Canvas(base_pdf, pagesize=A4)
    page_w, page_h = A4
    left = 12 * mm
    right = 12 * mm
    top = page_h - 12 * mm
    bottom = 12 * mm

    font_size = 8
    leading = 10
    y = top

    def write_wrapped(text, bold=False, size=None, indent=0):
        nonlocal y

        size = size or font_size
        font = "Helvetica-Bold" if bold else "Helvetica"
        max_width = page_w - left - right - indent

        words = str(text).split()
        current = ""

        for word in words:
            trial = word if not current else current + " " + word
            if stringWidth(trial, font, size) <= max_width:
                current = trial
                continue

            if current:
                if y < bottom:
                    c.showPage()
                    y = top
                c.setFont(font, size)
                c.drawString(left + indent, y, current)
                y -= leading

            # Break very long tokens if necessary.
            if stringWidth(word, font, size) > max_width:
                piece = ""
                for ch in word:
                    trial = piece + ch
                    if stringWidth(trial, font, size) <= max_width:
                        piece = trial
                    else:
                        if y < bottom:
                            c.showPage()
                            y = top
                        c.setFont(font, size)
                        c.drawString(left + indent, y, piece)
                        y -= leading
                        piece = ch
                current = piece
            else:
                current = word

        if current:
            if y < bottom:
                c.showPage()
                y = top
            c.setFont(font, size)
            c.drawString(left + indent, y, current)
            y -= leading

    def write_marked(text, size=None, indent=0):
        """Like write_wrapped, but words between WX_START and WX_END are
        written in bold and underlined (the print-friendly highlight)."""
        nonlocal y

        size = size or font_size
        max_width = page_w - left - right - indent
        space_w = stringWidth(" ", "Helvetica", size)

        words, word, piece, styled = [], [], "", False
        for ch in str(text) + " ":
            if ch in (WX_START, WX_END) or ch.isspace():
                if piece:
                    word.append((piece, styled))
                    piece = ""
                if ch == WX_START:
                    styled = True
                elif ch == WX_END:
                    styled = False
                elif word:
                    words.append(word)
                    word = []
            else:
                piece += ch

        def word_width(w):
            return sum(
                stringWidth(p, "Helvetica-Bold" if s else "Helvetica", size)
                for p, s in w
            )

        lines, current, current_w = [], [], 0.0
        for w in words:
            ww = word_width(w)
            add = ww if not current else space_w + ww
            if current and current_w + add > max_width:
                lines.append(current)
                current, current_w = [w], ww
            else:
                current.append(w)
                current_w += add
        if current:
            lines.append(current)

        for line_words in lines:
            if y < bottom:
                c.showPage()
                y = top
            x = left + indent
            for k, w in enumerate(line_words):
                if k:
                    x += space_w
                for p, s in w:
                    font = "Helvetica-Bold" if s else "Helvetica"
                    c.setFont(font, size)
                    c.drawString(x, y, p)
                    pw = stringWidth(p, font, size)
                    if s:
                        c.setLineWidth(0.7)
                        c.line(x, y - 1.4, x + pw, y - 1.4)
                        c.setLineWidth(1)
                    x += pw
            y -= leading

    # --------------------------------------------------------
    # LOCKED MANUAL RTOW / OPERATIONAL BLOCK
    # --------------------------------------------------------
    def manual_text(x, yy, value, bold=False, size=8):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(x, yy, str(value))

    # Manual write-in lines: all start at the same x, are one third of the
    # page width, and have generous spacing for writing with a pen.
    manual_labels = ("Parking Bay", "Tankering", "Snags", "Autoland")
    manual_line_x = left + max(
        stringWidth(t, "Helvetica-Bold", 8) for t in manual_labels
    ) + 3 * mm
    manual_line_w = (page_w - left - right) / 3.0
    manual_spacing = 26

    def manual_line(label):
        nonlocal y
        manual_text(left, y, label, bold=True, size=8)
        c.line(manual_line_x, y - 1.5, manual_line_x + manual_line_w, y - 1.5)
        y -= manual_spacing

    manual_text(left, y, "RTOW", bold=True, size=10)
    y -= 4

    box_w = (page_w - left - right) / 4.0
    box_h = 8 * mm
    num_h = 6 * mm
    total_h = num_h + 2 * box_h
    x0 = left
    top_box = y

    c.rect(x0, top_box - total_h, page_w - left - right, total_h)
    for i in range(1, 4):
        c.line(x0 + i * box_w, top_box, x0 + i * box_w, top_box - total_h)
    c.line(x0, top_box - num_h, page_w - right, top_box - num_h)
    c.line(x0, top_box - num_h - box_h, page_w - right, top_box - num_h - box_h)

    for i in range(4):
        cx = x0 + i * box_w
        label = str(i + 1)
        w = stringWidth(label, "Helvetica-Bold", 8)
        manual_text(cx + (box_w - w) / 2, top_box - num_h + 3, label, bold=True, size=8)

    # One complete empty row between the RTOW box and the manual rows.
    # This provides a clear separation without changing the RTOW box itself.
    empty_row_h = 8 * mm
    empty_row_top = top_box - total_h - 2
    empty_row_bottom = empty_row_top - empty_row_h

    y = empty_row_bottom - 6
    manual_line("Parking Bay")
    manual_line("Tankering")
    manual_line("Snags")
    manual_line("Autoland")
    y -= 4

    def draw_underload_table():
        """Underload as a table: flight numbers centred over their own
        column, with vertical lines separating the columns."""
        nonlocal y
        flights = output.get("flights", [])[:4]
        if not flights:
            return

        rows = (
            ("ZFW", "max_zfw", "zfw", "zfw_underload"),
            ("TOW", "max_tow", "towt", "tow_underload"),
            ("LDW", "max_ldw", "lndwt", "ldw_underload"),
        )
        row_h = 17
        label_w = 34
        table_w = page_w - left - right
        col_w = (table_w - label_w) / 4.0
        ncols = len(flights)
        x_cols = left + label_w
        x_end = x_cols + col_w * ncols
        total_h = row_h * (len(rows) + 1)

        if y - total_h < bottom:
            c.showPage()
            y = top

        table_top = y + 4
        table_bottom = table_top - total_h

        c.setLineWidth(0.6)
        for i in range(ncols + 1):
            xl = x_cols + col_w * i
            c.line(xl, table_top, xl, table_bottom)
        c.line(left, table_top - row_h, x_end, table_top - row_h)
        c.line(left, table_bottom, x_end, table_bottom)

        for i, d in enumerate(flights):
            cx = x_cols + col_w * (i + 0.5)
            c.setFont("Helvetica-Bold", 9.5)
            c.drawCentredString(cx, table_top - row_h + 5, d.get("flight", ""))

        for r, (label, max_key, actual_key, under_key) in enumerate(rows):
            base = table_top - row_h * (r + 2) + 5
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(left + 2, base, label)
            for i, d in enumerate(flights):
                cx = x_cols + col_w * (i + 0.5)
                maximum = _fmt_weight(d.get(max_key))
                actual = _fmt_weight(d.get(actual_key))
                under = _fmt_weight(d.get(under_key))
                if maximum and actual and under:
                    part1 = f"{maximum} - {actual} = "
                    part2 = f"{under} KG"
                    w1 = stringWidth(part1, "Helvetica", 8)
                    w2 = stringWidth(part2, "Helvetica-Bold", 8)
                    sx = cx - (w1 + w2) / 2.0
                    c.setFont("Helvetica", 8)
                    c.drawString(sx, base, part1)
                    c.setFont("Helvetica-Bold", 8)
                    c.drawString(sx + w1, base, part2)
                else:
                    c.setFont("Helvetica", 8)
                    c.drawCentredString(cx, base, "--")

        c.setLineWidth(1)
        y = table_bottom - 16

    for line_text in briefing_logical_lines(output):
        if line_text == UNDERLOAD_TABLE_MARKER:
            draw_underload_table()
            continue

        if line_text == "":
            y -= leading * 0.45
            continue

        if line_text in {
            "FLIGHT BRIEFING",
            "UNDERLOAD",
            "WEATHER",
            "NOTAMS",
        }:
            write_wrapped(line_text, bold=True, size=11)
        elif line_text.startswith("AIRCRAFT DIFFERENCES"):
            write_wrapped(line_text, bold=True, size=9)
        elif re.match(r"^[A-Z]{4}$", line_text):
            write_wrapped(line_text, bold=True, size=9)
        elif re.match(r"^[A-Z]{2,4}\d{3,4}$", line_text):
            write_wrapped(line_text, bold=True, size=11)
        elif WX_START in line_text:
            write_marked(line_text)
        else:
            write_wrapped(line_text)

    c.save()

    # Append the first-flight weather chart block only.
    writer = PdfWriter()
    base_reader = PR(base_pdf)

    for page in base_reader.pages:
        writer.add_page(page)

    source_reader = PR(source_pdf)
    for page_index in output["weather"].get("chart_pages", []):
        if 0 <= page_index < len(source_reader.pages):
            writer.add_page(source_reader.pages[page_index])

    with open("Briefing.pdf", "wb") as f:
        writer.write(f)

    try:
        Path(base_pdf).unlink()
    except Exception:
        pass


# ============================================================
# MAIN
# ============================================================

def find_flightgroup_pdf(folder):
    preferred = Path(folder) / "FlightGroup.pdf"
    if preferred.exists():
        return preferred

    candidates = sorted(
        Path(folder).glob("FlightGroup*.pdf"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    if not candidates:
        return None

    return candidates[0]


def main():
    folder = Path(".")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    style = "standard"
    for a in sys.argv[1:]:
        if a.startswith("--yoke="):
            style = a.split("=", 1)[1].strip().lower()
    pdf_file = Path(args[0]) if args else find_flightgroup_pdf(folder)

    if pdf_file is None or not pdf_file.exists():
        raise FileNotFoundError("No FlightGroup PDF found.")

    output = build_results(str(pdf_file))

    # FlightYoke uses the current shared four-panel layout.
    if style == "grid":
        create_grid_yoke(output)
    else:
        create_yoke(output)
    create_briefing(output, str(pdf_file))

    print()
    print("==========================================")
    print("       FLIGHTBRIEF COMPLETE")
    print("==========================================")
    print("FlightGroup:", pdf_file.name)
    print("Yoke style:", style)
    print("Flights found:", len(output["flights"]))
    print("Aircraft differences PDF:", output.get("ng_pdf") or "NOT FOUND")
    print("NOTAMs retained:", len(output["notams"]))
    print(
        "Weather airports:",
        len(output["weather"].get("airports", []))
    )
    print(
        "METARs retained:",
        sum(len(a["metars"]) for a in output["weather"].get("airports", []))
    )
    print(
        "TAFs retained:",
        sum(len(a["tafs"]) for a in output["weather"].get("airports", []))
    )
    chart_flight = output["weather"].get("chart_flight")
    print(
        "Weather chart pages:",
        len(output["weather"].get("chart_pages", [])),
        (
            "(longest flight: %s %s-%s %s)" % (
                chart_flight.get("flight"),
                chart_flight.get("departure"),
                chart_flight.get("destination"),
                chart_flight.get("flight_time"),
            )
            if chart_flight else ""
        )
    )
    print("FlightYoke.pdf created")
    print("Briefing.pdf created")


if __name__ == "__main__":
    main()
