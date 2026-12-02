"""Small HTML building blocks.

Every value goes through html.escape. Table cells are escaped unless they are
wrapped in :class:`Raw`, which is only used for markup built in this package.
"""

import html


class Raw(str):
    """A string that is already safe HTML."""


def esc(value):
    if isinstance(value, Raw):
        return value
    return Raw(html.escape("" if value is None else str(value), quote=True))


def code(value):
    """A technical name, allowed to wrap after "_", "." and "/" in narrow columns."""
    text = str(esc(value))
    for separator in ("_", ".", "/"):
        text = text.replace(separator, separator + "<wbr>")
    return Raw("<code>%s</code>" % text)


def badge(text, tone="neutral"):
    return Raw('<span class="badge %s">%s</span>' % (esc(tone), esc(text)))


def strong(text):
    return Raw("<strong>%s</strong>" % esc(text))


def join(parts, separator=" "):
    return Raw(separator.join(str(esc(p)) for p in parts))


def text(*parts):
    """Concatenate escaped strings and Raw fragments."""
    return Raw("".join(str(esc(p)) for p in parts))


def bullet_list(items, empty="—"):
    if not items:
        return Raw(empty)
    return Raw('<ul class="plain">%s</ul>' % "".join("<li>%s</li>" % esc(item) for item in items))


def paragraph(content, css_class=""):
    attribute = ' class="%s"' % css_class if css_class else ""
    return Raw("<p%s>%s</p>" % (attribute, esc(content)))


def name_cell(title, technical):
    """The name a person knows first, the technical name small underneath."""
    parts = []
    if title and title != technical:
        parts.append('<span class="name">%s</span>' % esc(title))
    parts.append(str(code(technical)))
    return Raw("<br>".join(parts))


def table(headers, rows, numeric=(), total=None, css_class=""):
    """``numeric`` holds the indexes of right-aligned columns. No rows: no markup."""
    if not rows:
        return Raw("")

    def cells(values, tag):
        return "".join(
            "<%s%s>%s</%s>" % (tag, ' class="num"' if i in numeric else "", esc(v), tag)
            for i, v in enumerate(values)
        )

    body = "".join("<tr>%s</tr>" % cells(row, "td") for row in rows)
    if total is not None:
        body += '<tr class="total">%s</tr>' % cells(total, "td")
    attribute = ' class="%s"' % css_class if css_class else ""
    return Raw(
        '<div class="scroll"><table%s><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
        % (attribute, cells(headers, "th"), body)
    )


def section(anchor, title, parts, css_class=""):
    attribute = ' class="%s"' % css_class if css_class else ""
    return Raw(
        '<section id="%s"%s><h2>%s</h2>%s</section>'
        % (anchor, attribute, esc(title), "".join(str(esc(p)) for p in parts))
    )


def subsection(anchor, title, parts):
    return Raw(
        '<section id="%s" class="sub"><h3>%s</h3>%s</section>'
        % (anchor, esc(title), "".join(str(esc(p)) for p in parts))
    )
