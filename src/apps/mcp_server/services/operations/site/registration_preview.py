"""Return the registration detail tables shown in the signed-in Admin preview."""


def preview_details(inv, data, detail):
    offset = inv.params.get("offset", 0)
    if detail == "canvas":
        canvas = data["canvas"]
        column = inv.params.get("column_offset", 0)
        rows = canvas["rows"][offset : offset + 10]
        inv.ctx.count_rows(len(rows))
        sections = {
            "canvas": {**canvas, "rows": [row[column : column + 25] for row in rows]},
            "next_offset": offset + 10 if offset + 10 < len(canvas["rows"]) else None,
            "next_column_offset": column + 25 if column + 25 < canvas["columns"] else None,
        }
    elif detail == "layout":
        layout = data["layout"]
        segments = layout["segments"]
        sections = {
            "layout": {**layout, "segments": segments[offset : offset + 10]},
            "next_offset": offset + 10 if offset + 10 < len(segments) else None,
        }
    else:
        matches, stale = data["legacy_matches"], data["stale_rows"]
        sections = {
            "legacy_matches": [
                {key: row[key] for key in ("row", "ticket_code", "registration_id")}
                for row in matches[offset : offset + 10]
            ],
            "stale_rows": stale[offset : offset + 10],
            "next_offset": offset + 10 if offset + 10 < max(len(matches), len(stale)) else None,
        }
        inv.ctx.count_rows(len(sections["legacy_matches"]) + len(sections["stale_rows"]))
    return {"connection": data["connection"], "fingerprint": data["fingerprint"], **sections}
