"""Rows of a table or list the planner has been shown and can no longer see.

A long list is read screen by screen, and a planner that scrolls on without
writing a row down has lost it: it then reports the row as missing. The rows
come from the element tables it was shown anyway. Kept for one job, in memory
only, and never logged."""

from collections import OrderedDict

from ..elements import ElementTable

MAX_ROWS = 160
MAX_CHARS = 6000
ROW_PX = 8  # texts whose centres are this close are on one line


EDITABLE = ("AXPopUpButton", "AXTextField")


def rows(table: ElementTable) -> list[tuple[str, str, bool]]:
    """(what identifies it, the text, whether it is a record that opens) of each line with two cells or more,
    from top to bottom. A record's link names it; else its fixed text does, so
    a row whose drop-down changed replaces its older self."""
    cells = []
    for el in table.elements.values():
        text = " ".join(str(el.get("value") or el.get("title") or "").split())[:80]
        if text and el.get("role") in ("AXStaticText", "AXLink", *EDITABLE):
            cells.append((el["y"] + el["h"] // 2, el["x"], text, el["role"]))
    lines: list[tuple[int, list]] = []
    for cell in sorted(cells):
        if lines and cell[0] - lines[-1][0] <= ROW_PX:
            lines[-1][1].append(cell[1:])
        else:
            lines.append((cell[0], [cell[1:]]))
    out = []
    for _, line in lines:
        line.sort()
        if len(line) > 1:
            link = next((text for _, text, role in line if role == "AXLink"), "")
            fixed = " | ".join(text for _, text, role in line if role not in EDITABLE)
            opens = bool(link) and any(role == "AXStaticText" for _, _, role in line)
            out.append((link or fixed, " | ".join(text for _, text, _ in line), opens))
    return out


class SeenRows:
    def __init__(self) -> None:
        self._rows: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._first: dict[tuple[str, str], str] = {}  # each row as it was first shown
        self._now: set[tuple[str, str]] = set()
        self._records: OrderedDict[tuple[str, str], str] = OrderedDict()  # rows whose link opens them
        self._opened: set[tuple[str, str]] = set()
        self._page = ""
        self._cut: dict[str, bool] = {}  # page -> its last rows were never on the screen

    def show(self, table: ElementTable | None) -> None:
        """The planner is about to see `table`."""
        if table is None or not len(table):
            return
        page = (table.page.title if table.page else "") or table.app
        self._page = page
        lines = rows(table)
        found = [((page, key), row) for key, row, _ in lines]
        for key, row, opens in lines:
            if opens and ((page, key) in self._records or len(self._records) < MAX_ROWS):
                self._records[(page, key)] = row
        self._now = {key for key, _ in found}
        if found:
            self._cut[page] = table.below > 0 and self._cut.get(page, True)
        for key, row in found:
            self._rows.pop(key, None)
            self._rows[key] = row
            if len(self._first) < MAX_ROWS:
                self._first.setdefault(key, row)
        while len(self._rows) > MAX_ROWS:
            self._rows.popitem(last=False)

    def press(self, name: str) -> None:
        """A link of this name is pressed on the page shown last."""
        self._opened.add((self._page, " ".join(name.split())[:80]))

    def cut_short(self) -> list[str]:
        """Pages with rows whose end was never shown."""
        return [page for page, cut in self._cut.items() if cut][:10]

    def unopened(self) -> list[str]:
        """Records never opened, in lists where the planner opened others."""
        used = {page for page, key in self._opened if (page, key) in self._records}
        return [row for (page, key), row in self._records.items() if page in used and (page, key) not in self._opened][:40]

    def changed(self) -> list[str]:
        """Rows that read differently now, as they were first shown: what to
        put back when the user takes a change back."""
        return [row for key, row in self._first.items() if self._rows.get(key, row) != row][-40:]

    def earlier(self) -> list[str]:
        """Rows shown before and not now, oldest first, under their page."""
        kept, used = [], 0
        for key, row in reversed(self._rows.items()):
            if key in self._now:
                continue
            used += len(row) + 1
            if used > MAX_CHARS:
                break
            kept.append((key[0], row))
        lines: list[str] = []
        last = None
        for page, row in reversed(kept):
            if page != last:
                lines.append(f"[{page}]")
                last = page
            lines.append(row)
        return lines
