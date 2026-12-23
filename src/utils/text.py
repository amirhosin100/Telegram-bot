"""Text helpers shared by bot features."""

import html


def escape_html(value):
    return html.escape(str(value), quote=False)


def normalize_whitespace(value):
    return " ".join(value.split())
