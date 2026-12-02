"""Inline SVG charts, drawn here with the standard library. No script, no external file.

Every chart carries a <title> and a <desc> with its figures in words, and the same
figures again as text or a table beside it, so that colour is never the only way to
read it. Colours: the origin chart uses a categorical set that was checked for colour
vision deficiency; the other two use tints of the report's teal.
"""

import math

from .figures import count_noun, count_text, hours, hours_range, number, percent
from .markup import Raw, esc, table

INK = "#0f172a"
LIGHT_INK = "#ffffff"
TEAL = "#0f5e59"
TEAL_SOFT = "#e6f4f2"

# User records, attachments, messages: three kinds of count, one hue, light to dark.
DATA_SERIES = (
    ("user_records", "user record", "#0f5e59"),
    ("attachments", "attachment", "#3f8c85"),
    ("messages", "message", "#74b3ad"),
)

# Fixed order, never cycled. Checked with a colour vision deficiency validator.
ORIGINS = (
    ("enterprise", "Enterprise", "#0d9488"),
    ("odoo_community", "Odoo Community", "#2a78d6"),
    ("oca", "OCA", "#d9468a"),
    ("third_party_proprietary", "Third party, proprietary", "#d9730d"),
    ("custom_or_other", "Custom or other third party", "#7a5ccf"),
)

EFFORT_GROUPS = (
    ("fixed", "Fixed part: staging and cut-over"),
    ("application", "Enterprise applications"),
    ("dependent_module", "Modules depending on Enterprise"),
    ("removed_field", "Removed fields holding data"),
    ("studio", "Studio and manual customizations"),
)

_WIDTH = 440
_FONT = 12.5


def _fmt(value):
    return ("%.1f" % value).rstrip("0").rstrip(".")


def _channel(hex_color, index):
    value = int(hex_color[1 + 2 * index : 3 + 2 * index], 16) / 255.0
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def _luminance(hex_color):
    red, green, blue = (_channel(hex_color, i) for i in range(3))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first, second):
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def label_color(fill):
    """White or near-black, whichever reads better on this fill."""
    return LIGHT_INK if _contrast(LIGHT_INK, fill) >= _contrast(INK, fill) else INK


def _text_width(content, size=_FONT):
    return 0.6 * size * len(content)


def _shorten(content, limit=46):
    return content if len(content) <= limit else content[: limit - 1].rstrip() + "…"


def _bar(x, y, width, height, fill, radius=4):
    """A bar square at its baseline (left) and rounded at the data end (right)."""
    if width < 2 * radius:
        return '<rect x="%s" y="%s" width="%s" height="%s" fill="%s"/>' % (
            _fmt(x),
            _fmt(y),
            _fmt(width),
            _fmt(height),
            fill,
        )
    right = x + width
    path = "M%s,%s H%s a%d,%d 0 0 1 %d,%d V%s a%d,%d 0 0 1 -%d,%d H%s Z" % (
        _fmt(x),
        _fmt(y),
        _fmt(right - radius),
        radius,
        radius,
        radius,
        radius,
        _fmt(y + height - radius),
        radius,
        radius,
        radius,
        radius,
        _fmt(x),
    )
    return '<path d="%s" fill="%s"/>' % (path, fill)


def _svg(uid, height, title, description, body, defs=""):
    return (
        '<svg class="chart-svg" viewBox="0 0 %d %s" role="img" aria-labelledby="%s-t %s-d" '
        'focusable="false"><title id="%s-t">%s</title><desc id="%s-d">%s</desc>%s%s</svg>'
        % (
            _WIDTH,
            _fmt(height),
            uid,
            uid,
            uid,
            esc(title),
            uid,
            esc(description),
            "<defs>%s</defs>" % defs if defs else "",
            body,
        )
    )


def _swatch(color, label, css_class=""):
    return '<li><span class="swatch%s"%s></span>%s</li>' % (
        " " + css_class if css_class else "",
        ' style="background:%s"' % color if color else "",
        label,
    )


def _figure(uid, heading, note, content):
    return Raw(
        '<figure class="chart" id="%s"><figcaption><strong>%s</strong>%s</figcaption>%s</figure>'
        % (uid, esc(heading), '<span class="muted"> %s</span>' % esc(note) if note else "", content)
    )


# -- records, attachments and messages per application --------------------------


def records_chart(applications):
    """Grouped horizontal bars for the applications that hold anything countable."""
    rows = []
    for application in applications:
        data = application["data"]
        values = [data[key] for key, _noun, _color in DATA_SERIES]
        if any(values):
            rows.append((application, values))
    if not rows:
        return Raw("")
    rows.sort(key=lambda row: (-sum(row[1]), row[0]["module"]))
    maximum = max(max(values) for _application, values in rows)
    plot = _WIDTH - 160
    pitch, thickness = 18, 12
    y = 0
    parts, words = [], []
    for application, values in rows:
        data = application["data"]
        name = application["title"] or application["module"]
        parts.append(
            '<text class="c-name" x="0" y="%s">%s</text>' % (_fmt(y + 13), esc(_shorten(name)))
        )
        y += 22
        figures = []
        for (key, noun, color), value in zip(DATA_SERIES, values):
            if not value:
                continue
            width = max(3.0, plot * float(value) / maximum)
            parts.append(_bar(0, y, width, thickness, color))
            flags = {
                "user_records": (data["user_records_estimated"], data["user_records_unknown"])
            }.get(key, (False, False))
            label = "%s %s" % (
                count_text(value, *flags),
                noun if value == 1 else noun + "s",
            )
            figures.append(label)
            parts.append(
                '<text class="c-value" x="%s" y="%s">%s</text>'
                % (_fmt(width + 6), _fmt(y + thickness - 2), esc(label))
            )
            y += pitch
        words.append("%s: %s" % (name, ", ".join(figures)))
        y += 12
    height = y - 6
    parts.insert(0, '<line class="axis" x1="0.5" y1="0" x2="0.5" y2="%s"/>' % _fmt(height))
    body = "".join(parts)
    description = "Records that users created, attachments and chatter messages in the models "
    description += "removed with Enterprise, per application. " + "; ".join(words) + "."
    svg = _svg(
        "chart-records", height, "Data to move, by Enterprise application", description, body
    )
    legend = '<ul class="legend">%s</ul>' % "".join(
        _swatch(color, esc(noun + "s")) for _key, noun, color in DATA_SERIES
    )
    figures = table(
        ["Application", "User records", "Attachments", "Messages"],
        [
            [
                application["title"] or application["module"],
                count_text(
                    values[0],
                    application["data"]["user_records_estimated"],
                    application["data"]["user_records_unknown"],
                ),
                number(values[1]),
                number(values[2]),
            ]
            for application, values in rows
        ],
        numeric=(1, 2, 3),
        css_class="compact",
    )
    side = (
        '<div class="chart-side">%s'
        '<p class="muted small">User records are those that no module installed. Counts of '
        "records, attachments and messages share one scale.</p></div>" % figures
    )
    return _figure(
        "chart-data",
        "Data to move, by application",
        "records, attachments and messages in models removed with Enterprise",
        '<div class="chart-grid"><div>%s%s</div>%s</div>' % (legend, svg, side),
    )


# -- effort ----------------------------------------------------------------------


def _nice_ceiling(value):
    """A round number at or above ``value`` and a tick step that divides it."""
    if value <= 0:
        return 10.0, 5.0
    exponent = 10 ** math.floor(math.log10(value))
    for factor, divisions in ((1, 5), (2, 4), (2.5, 5), (3, 3), (4, 4), (5, 5), (6, 3), (8, 4)):
        ceiling = factor * exponent
        if ceiling >= value:
            return ceiling, ceiling / divisions
    return 10.0 * exponent, 2.0 * exponent


def effort_groups(estimate):
    """The estimate lines added up by kind: ``[(label, low, high), ...]``."""
    totals = {}
    for line in estimate["lines"]:
        low, high = totals.get(line["category"], (0.0, 0.0))
        totals[line["category"]] = (low + line["low_h"], high + line["high_h"])
    return [
        (label, totals[key][0], totals[key][1]) for key, label in EFFORT_GROUPS if key in totals
    ]


def effort_chart(estimate):
    if not estimate["applicable"]:
        return Raw("")
    groups = effort_groups(estimate)
    if not groups:
        return Raw("")
    ceiling, step = _nice_ceiling(max(high for _label, _low, high in groups))
    plot = _WIDTH - 96
    thickness, top = 14, 0
    y = top
    grid, bars, words = [], [], []
    rows_height = len(groups) * 44
    for index in range(int(round(ceiling / step)) + 1):
        value = index * step
        x = plot * value / ceiling
        grid.append(
            '<line class="grid" x1="%s" y1="0" x2="%s" y2="%s"/>' % (_fmt(x), _fmt(x), rows_height)
        )
        grid.append(
            '<text class="c-axis" x="%s" y="%s" text-anchor="middle">%s</text>'
            % (_fmt(x), rows_height + 16, number(value))
        )
    for label, low, high in groups:
        bars.append('<text class="c-name" x="0" y="%s">%s</text>' % (_fmt(y + 13), esc(label)))
        y += 20
        low_width = plot * low / ceiling
        high_width = plot * high / ceiling
        if low_width > 0:
            bars.append(_bar(0, y, low_width, thickness, TEAL, radius=4 if high <= low else 0))
        if high_width - low_width > 0.5:
            start = low_width + 2 if low_width > 0 else 0
            bars.append(
                _bar(start, y, max(2.0, high_width - start), thickness, "url(#effort-hatch)")
            )
        bars.append(
            '<text class="c-value" x="%s" y="%s">%s</text>'
            % (_fmt(high_width + 6), _fmt(y + thickness - 2), esc(hours_range(low, high)))
        )
        words.append("%s: %s" % (label, hours_range(low, high)))
        y += 24
    height = rows_height + 24
    low_total, high_total = estimate["total_low_h"], estimate["total_high_h"]
    defs = (
        '<pattern id="effort-hatch" width="6" height="6" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><rect width="6" height="6" fill="%s"/>'
        '<line x1="0" y1="0" x2="0" y2="6" stroke="%s" stroke-width="2.5"/></pattern>'
        % (TEAL_SOFT, TEAL)
    )
    description = (
        "Indicative effort in hours by kind of work, from the low to the high estimate. "
        + "; ".join(words)
        + ". Total: %s." % hours_range(low_total, high_total)
    )
    svg = _svg(
        "chart-effort",
        height,
        "Indicative effort by kind of work",
        description,
        "".join(grid) + "".join(bars),
        defs,
    )
    legend = '<ul class="legend">%s%s</ul>' % (
        _swatch(TEAL, "Low estimate"),
        _swatch("", "Added in the high estimate", "hatched"),
    )
    spread = [(high - low, label) for label, low, high in groups]
    total_spread = sum(value for value, _label in spread)
    insight = ""
    if total_spread >= 1:
        biggest, label = max(spread)
        insight = (
            '<p class="small">The gap between the low and the high estimate is %s h. '
            "Largest share of it: %s, %s h.</p>" % (hours(total_spread), esc(label), hours(biggest))
        )
    side = (
        '<div class="chart-side"><p class="figure-total"><span class="muted small">Total, '
        "indicative</span><br><strong>%s</strong></p>%s"
        '<p class="muted small">Hours are rounded to whole hours. The estimate is an '
        "indication, not a quote.</p></div>" % (esc(hours_range(low_total, high_total)), insight)
    )
    return _figure(
        "chart-effort-figure",
        "Indicative effort, by kind of work",
        "low to high estimate, in hours",
        '<div class="chart-grid"><div>%s%s</div>%s</div>' % (legend, svg, side),
    )


# -- installed modules by origin --------------------------------------------------


def origin_chart(overview):
    counts = [
        (key, label, color, overview["modules_by_category"].get(key, 0))
        for key, label, color in ORIGINS
    ]
    total = sum(count for _key, _label, _color, count in counts)
    if not total:
        return Raw("")
    height_bar = 28
    gap = 2
    usable = _WIDTH - gap * (sum(1 for item in counts if item[3]) - 1)
    x = 0.0
    parts, words = [], []
    for _key, label, color, count in counts:
        if not count:
            continue
        width = usable * count / total
        parts.append(
            '<rect x="%s" y="0" width="%s" height="%d" rx="4" fill="%s"/>'
            % (_fmt(x), _fmt(width), height_bar, color)
        )
        printed = number(count)
        if width >= _text_width(printed, 13) + 14:
            parts.append(
                '<text class="c-inside" x="%s" y="%s" fill="%s">%s</text>'
                % (_fmt(x + 7), height_bar // 2 + 5, label_color(color), printed)
            )
        words.append("%s: %s (%s)" % (label, number(count), percent(count, total)))
        x += width + gap
    description = "Installed modules by origin, %s in all. %s." % (number(total), "; ".join(words))
    svg = _svg(
        "chart-origin", height_bar, "Installed modules by origin", description, "".join(parts)
    )
    legend = '<ul class="legend legend-wide">%s</ul>' % "".join(
        _swatch(
            color,
            '%s <span class="muted">%s · %s</span>'
            % (esc(label), number(count), percent(count, total)),
        )
        for _key, label, color, count in counts
        if count
    )
    return _figure(
        "chart-origin-figure",
        "Installed modules, by origin",
        "%s in all" % count_noun(total, "module"),
        '<div class="chart-wide">%s%s</div>' % (svg, legend),
    )
