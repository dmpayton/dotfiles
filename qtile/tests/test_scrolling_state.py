import json

from qconfig.helpers import scrolling_state
from qconfig.scrolling import Column, Row, Scrolling


class FakeWindow:
    def __init__(self, wid, name=""):
        self.wid = wid
        self.name = name or f"window-{wid}"

    def __repr__(self):
        return f"FakeWindow({self.wid!r})"


class FakeGroup:
    def __init__(self, name, layouts):
        self.name = name
        self.layouts = layouts
        self.focused = None
        self.focus_calls = []
        self.layout_all_calls = 0

    def focus(self, window, warp=True):
        self.focused = window
        self.focus_calls.append((window, warp))

    def layout_all(self):
        self.layout_all_calls += 1


class FakeQtile:
    def __init__(self, groups):
        self.groups = groups
        self.groups_map = {g.name: g for g in groups}
        self.windows_map = {}


def make_scrolling_with_rows(rows_spec):
    """rows_spec: list of rows, each a list of (wid, width_fraction)
    tuples. Builds a real Scrolling instance with those rows (plus the
    trailing empty row Scrolling always keeps) and a dict of
    wid -> FakeWindow it used."""
    layout = Scrolling()
    windows = {}
    rows = []
    for row_spec in rows_spec:
        row = Row()
        for wid, fraction in row_spec:
            window = FakeWindow(wid)
            windows[wid] = window
            row.columns.append(Column(window, fraction))
        rows.append(row)
    rows.append(Row())
    layout.rows = rows
    return layout, windows


def test_save_scrolling_state_writes_rows_columns_and_active_indices(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([
        [(100, 0.5), (200, 0.5)],
        [(300, 1.0)],
    ])
    layout.rows[0].active_index = 1
    layout.rows[1].active_index = 0
    layout.active_row_index = 1

    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))

    scrolling_state.save_scrolling_state()

    with open(tmp_path / "state.json") as f:
        saved = json.load(f)

    assert saved == {
        "sjvair": {
            "active_row_index": 1,
            "rows": [
                {
                    "active_index": 1,
                    "columns": [
                        {"wid": 100, "width_fraction": 0.5},
                        {"wid": 200, "width_fraction": 0.5},
                    ],
                },
                {
                    "active_index": 0,
                    "columns": [{"wid": 300, "width_fraction": 1.0}],
                },
            ],
        }
    }


def test_save_scrolling_state_skips_groups_without_a_scrolling_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    group = FakeGroup("chat", layouts=[object()])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))

    scrolling_state.save_scrolling_state()

    with open(tmp_path / "state.json") as f:
        saved = json.load(f)

    assert saved == {}
