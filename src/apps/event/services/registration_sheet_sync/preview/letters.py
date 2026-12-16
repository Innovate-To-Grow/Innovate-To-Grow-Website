"""Columns named as Google Sheets names them (A1 notation): one column's letters, and spans of neighbouring columns."""


def column_letter(column):
    """The A1 letters of a 1-based column: 1 is A, 27 is AA, 31 is AE."""
    letters = ""
    while column > 0:
        column, remainder = divmod(column - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _span(first, last):
    return column_letter(first) if first == last else f"{column_letter(first)}–{column_letter(last)}"


def _spans(columns):
    """Sorted columns as spans of neighbours: [1, 2, 3, 27] is "A–C, AA"."""
    spans = []
    for column in columns:
        if spans and column == spans[-1][1] + 1:
            spans[-1][1] = column
        else:
            spans.append([column, column])
    return ", ".join(_span(first, last) for first, last in spans)
