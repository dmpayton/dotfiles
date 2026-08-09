import json
import os

from qconfig.helpers import scrolling_state
from qconfig.scrolling import Column, Row, Scrolling


class FakeWindow:
    def __init__(self, wid, name="", floating=False):
        self.wid = wid
        self.name = name or f"window-{wid}"
        self.floating = floating

    def __repr__(self):
        return f"FakeWindow({self.wid!r})"


class FakeGroup:
    def __init__(self, name, layouts, windows=None):
        self.name = name
        self.layouts = layouts
        self.windows = windows if windows is not None else []
        self.focused = None
        self.focus_calls = []
        self.layout_all_calls = 0

    def focus(self, window, warp=True):
        self.focused = window
        self.focus_calls.append((window, warp))
        self.layout_all()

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


def test_find_scrolling_layout_matches_by_class_name_not_identity():
    # qtile's restart command calls self.config.load() (Config.load(), a
    # pre-flight validation reload) BEFORE hook.fire("restart") -- and
    # Config.load() calls importlib.reload() on every module under the
    # config directory, including qconfig/scrolling.py. That creates a
    # NEW Scrolling class object, distinct (by identity) from the class
    # the already-running layout instances were originally built from.
    # isinstance(layout, Scrolling) against the freshly re-imported name
    # then fails for every live instance, even though it's genuinely a
    # Scrolling layout in every way that matters. Match by class name
    # instead, which survives a reload.
    class FakeReloadedScrolling:
        pass

    FakeReloadedScrolling.__name__ = "Scrolling"
    layout = FakeReloadedScrolling()
    group = FakeGroup("sjvair", layouts=[layout])

    found = scrolling_state._find_scrolling_layout(group)

    assert found is layout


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
                        {"wid": 100, "width_fraction": 0.5, "pre_maximize_fraction": None},
                        {"wid": 200, "width_fraction": 0.5, "pre_maximize_fraction": None},
                    ],
                },
                {
                    "active_index": 0,
                    "columns": [{"wid": 300, "width_fraction": 1.0, "pre_maximize_fraction": None}],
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
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=list(new_windows.values()))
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
    surviving_window = FakeWindow(100)
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=[surviving_window])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = {100: surviving_window}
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


def test_load_and_apply_scrolling_state_places_surviving_window_not_in_saved_state(tmp_path, monkeypatch):
    # Finding 1: a window that's currently tiled in the group but wasn't
    # named in the saved state (e.g. it was floating at save time and
    # came back tiled after restart, since qtile doesn't preserve float
    # state across a restart) must still end up in some row -- not
    # silently dropped into no row at all, where Scrolling.configure()
    # would hide it permanently.
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 0.5)]])
    layout.active_row_index = 0
    layout.rows[0].active_index = 0
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # "After restart": window 100 survives as saved, plus window 999 is
    # now tiled in the group despite never appearing in the saved state.
    new_layout = Scrolling()
    window_100 = FakeWindow(100)
    window_999 = FakeWindow(999)
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=[window_100, window_999])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = {100: window_100, 999: window_999}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    all_windows = [col.window for row in new_layout.rows for col in row.columns]
    assert window_999 in all_windows, "surviving untracked window must be placed in a row, not dropped"
    # And it must be in an actual row (findable via _find_row), not left homeless.
    row_index, row = new_layout._find_row(window_999)
    assert row is not None
    assert row_index is not None


def test_load_and_apply_scrolling_state_skips_a_saved_window_now_in_a_different_group(tmp_path, monkeypatch):
    # Finding 2: qtile.windows_map is global, not scoped to a group. If a
    # window moved to a different group between save and restart (e.g. a
    # sticky window, or one moved via togroup), the saved column must be
    # skipped rather than placed in a row for a group it doesn't actually
    # belong to.
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 0.5)]])
    layout.active_row_index = 0
    layout.rows[0].active_index = 0
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # "After restart": window 100 now actually belongs to a different
    # group ("other"), even though windows_map still resolves its wid.
    new_layout = Scrolling()
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=[])
    moved_window = FakeWindow(100)
    other_group = FakeGroup("other", layouts=[], windows=[moved_window])
    fake_qtile = FakeQtile([new_group, other_group])
    fake_qtile.windows_map = {100: moved_window}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    # The moved window must not have been placed into sjvair's rebuilt rows.
    all_windows = [col.window for row in new_layout.rows for col in row.columns]
    assert moved_window not in all_windows
    # With no windows to place at all, the layout falls back to a single
    # empty trailing row, same as when a group has nothing saved.
    assert len(new_layout.rows) == 1
    assert new_layout.rows[0].columns == []


def test_load_and_apply_scrolling_state_active_row_on_trailing_empty_row(tmp_path, monkeypatch):
    # Finding 3: restarting while sitting on the trailing empty row (e.g.
    # right after pressing `down()` to start a new row, before opening a
    # window in it) is a routine, everyday state, not an edge case. The
    # saved active_row_index then points past the end of the filtered
    # content rows, and load must fall back to the last surviving content
    # row rather than landing out of bounds or on the wrong row.
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([
        [(100, 0.5), (200, 0.5)],
        [(300, 1.0)],
    ])
    layout.rows[0].active_index = 1
    layout.rows[1].active_index = 0
    # Sit on the trailing empty row -- its index in the *unfiltered* rows.
    layout.active_row_index = len(layout.rows) - 1
    assert layout.rows[layout.active_row_index].columns == []  # sanity check
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    new_layout = Scrolling()
    new_windows = {wid: FakeWindow(wid) for wid in (100, 200, 300)}
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=list(new_windows.values()))
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = new_windows
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    # Last surviving content row is the [300] row -- must land there, not
    # out of bounds and not silently on the wrong row.
    last_content_row_index = len(new_layout.rows) - 2
    assert new_layout.active_row_index == last_content_row_index
    assert [col.window.wid for col in new_layout.rows[last_content_row_index].columns] == [300]
    assert new_group.focused is new_windows[300]
    assert new_group.focus_calls == [(new_windows[300], False)]


def test_load_and_apply_scrolling_state_round_trips_pre_maximize_fraction(tmp_path, monkeypatch):
    # A column that was maximized at save time has pre_maximize_fraction
    # set to the width it should restore to on un-maximize. If that
    # weren't persisted, the column would come back with width_fraction
    # 1.0 and pre_maximize_fraction None, and maximize()'s un-maximize
    # path would get stuck re-recording 1.0 as its own restore value.
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 1.0)]])
    layout.rows[0].columns[0].pre_maximize_fraction = 0.5
    layout.active_row_index = 0
    layout.rows[0].active_index = 0
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    new_layout = Scrolling()
    new_windows = {100: FakeWindow(100)}
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=list(new_windows.values()))
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = new_windows
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert new_layout.rows[0].columns[0].width_fraction == 1.0
    assert new_layout.rows[0].columns[0].pre_maximize_fraction == 0.5


def test_load_and_apply_scrolling_state_deletes_state_file_after_loading(tmp_path, monkeypatch):
    # A stale snapshot from a much earlier restart shouldn't be silently
    # reapplied on a later, unrelated reload (`startup` also fires on a
    # plain config reload, not just a restart) -- the state file must be
    # removed once it's been successfully read and applied.
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(state_file))

    layout, _ = make_scrolling_with_rows([[(100, 0.5)]])
    layout.active_row_index = 0
    layout.rows[0].active_index = 0
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()
    assert os.path.exists(state_file)

    new_layout = Scrolling()
    window_100 = FakeWindow(100)
    new_group = FakeGroup("sjvair", layouts=[new_layout], windows=[window_100])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = {100: window_100}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert not os.path.exists(state_file)


def test_load_and_apply_scrolling_state_handles_two_groups_independently(tmp_path, monkeypatch):
    # The original design doc's testing section called for round-trip
    # coverage across a multi-row, multi-column Scrolling instance in
    # two distinct groups -- confirm each group's rebuilt layout reflects
    # only what was saved for that group, not its sibling's.
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout_a, _ = make_scrolling_with_rows([
        [(100, 0.5), (200, 0.5)],
        [(300, 1.0)],
    ])
    layout_a.rows[0].active_index = 1
    layout_a.rows[1].active_index = 0
    layout_a.active_row_index = 0

    layout_b, _ = make_scrolling_with_rows([
        [(400, 1.0)],
        [(500, 0.3), (600, 0.7)],
    ])
    layout_b.rows[0].active_index = 0
    layout_b.rows[1].active_index = 1
    layout_b.active_row_index = 1

    group_a = FakeGroup("sjvair", layouts=[layout_a])
    group_b = FakeGroup("chat", layouts=[layout_b])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group_a, group_b]))
    scrolling_state.save_scrolling_state()

    new_layout_a = Scrolling()
    new_windows_a = {wid: FakeWindow(wid) for wid in (100, 200, 300)}
    new_group_a = FakeGroup("sjvair", layouts=[new_layout_a], windows=list(new_windows_a.values()))

    new_layout_b = Scrolling()
    new_windows_b = {wid: FakeWindow(wid) for wid in (400, 500, 600)}
    new_group_b = FakeGroup("chat", layouts=[new_layout_b], windows=list(new_windows_b.values()))

    fake_qtile = FakeQtile([new_group_a, new_group_b])
    fake_qtile.windows_map = {**new_windows_a, **new_windows_b}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert [col.window.wid for col in new_layout_a.rows[0].columns] == [100, 200]
    assert [col.window.wid for col in new_layout_a.rows[1].columns] == [300]
    assert new_layout_a.active_row_index == 0
    assert new_group_a.focused is new_windows_a[200]

    assert [col.window.wid for col in new_layout_b.rows[0].columns] == [400]
    assert [col.window.wid for col in new_layout_b.rows[1].columns] == [500, 600]
    assert new_layout_b.active_row_index == 1
    assert new_group_b.focused is new_windows_b[600]


def test_load_and_apply_scrolling_state_isolates_a_malformed_group_entry(tmp_path, monkeypatch):
    # A hand-edited or otherwise malformed saved group entry (e.g. missing
    # a "columns" key on one of its rows) must not abort loading the rest
    # of the file -- other, well-formed groups should still be rebuilt,
    # and no exception should propagate out.
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(state_file))

    saved = {
        "broken": {
            "active_row_index": 0,
            "rows": [
                {"active_index": 0},  # missing "columns"
            ],
        },
        "sjvair": {
            "active_row_index": 0,
            "rows": [
                {
                    "active_index": 0,
                    "columns": [{"wid": 100, "width_fraction": 0.5, "pre_maximize_fraction": None}],
                },
            ],
        },
    }
    os.makedirs(os.path.dirname(state_file), exist_ok=True)
    with open(state_file, "w") as f:
        json.dump(saved, f)

    broken_layout = Scrolling()
    broken_window = FakeWindow(999)
    broken_group = FakeGroup("broken", layouts=[broken_layout], windows=[broken_window])

    good_layout = Scrolling()
    good_window = FakeWindow(100)
    good_group = FakeGroup("sjvair", layouts=[good_layout], windows=[good_window])

    fake_qtile = FakeQtile([broken_group, good_group])
    fake_qtile.windows_map = {999: broken_window, 100: good_window}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()  # must not raise

    assert [col.window.wid for col in good_layout.rows[0].columns] == [100]
    assert good_layout.active_row_index == 0
    assert good_group.focused is good_window
