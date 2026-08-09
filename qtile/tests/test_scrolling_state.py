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


def test_load_and_apply_scrolling_state_round_trips_through_save(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    # "Before restart": build the real state and save it.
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

    # "After restart": a fresh Scrolling instance and fresh (but
    # same-wid) window objects, as if qtile just re-managed the
    # surviving X11 windows in some arbitrary order.
    new_layout = Scrolling()
    new_windows = {wid: FakeWindow(wid) for wid in (100, 200, 300)}
    new_group = FakeGroup("sjvair", layouts=[new_layout])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = new_windows
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert [col.window.wid for col in new_layout.rows[0].columns] == [100, 200]
    assert [col.width_fraction for col in new_layout.rows[0].columns] == [0.5, 0.5]
    assert new_layout.rows[0].active_index == 1
    assert [col.window.wid for col in new_layout.rows[1].columns] == [300]
    assert new_layout.rows[1].active_index == 0
    assert new_layout.active_row_index == 1
    assert new_layout.rows[-1].columns == []  # trailing empty row preserved
    assert new_group.focused is new_windows[300]
    assert new_group.focus_calls == [(new_windows[300], False)]
    assert new_group.layout_all_calls == 1


def test_load_and_apply_scrolling_state_skips_a_window_that_no_longer_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 0.5), (200, 0.5)]])
    layout.active_row_index = 0
    layout.rows[0].active_index = 0
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # Window 200 closed before the restart landed -- only 100 survives.
    new_layout = Scrolling()
    new_group = FakeGroup("sjvair", layouts=[new_layout])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = {100: FakeWindow(100)}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert [col.window.wid for col in new_layout.rows[0].columns] == [100]
    assert new_layout.rows[0].active_index == 0


def test_load_and_apply_scrolling_state_skips_a_group_removed_from_config(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 0.5)]])
    group = FakeGroup("old-project", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # "old-project" no longer exists after a config edit -- only an
    # unrelated group is present now.
    other_layout = Scrolling()
    other_group = FakeGroup("new-project", layouts=[other_layout])
    fake_qtile = FakeQtile([other_group])
    fake_qtile.windows_map = {100: FakeWindow(100)}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()  # must not raise

    assert len(other_layout.rows) == 1
    assert other_layout.rows[0].columns == []
    assert other_group.focus_calls == []
    assert other_group.layout_all_calls == 0


def test_load_and_apply_scrolling_state_is_a_noop_when_file_is_missing_or_corrupt(tmp_path, monkeypatch):
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(state_file))

    layout = Scrolling()
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))

    scrolling_state.load_and_apply_scrolling_state()  # file missing entirely
    assert len(layout.rows) == 1 and layout.rows[0].columns == []

    state_file.write_text("{not valid json")
    scrolling_state.load_and_apply_scrolling_state()  # corrupt file
    assert len(layout.rows) == 1 and layout.rows[0].columns == []
