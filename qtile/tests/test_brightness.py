from qconfig.helpers.brightness import Brightness, external_ddc_buses


def make_connector(root, name, status, bus=None):
    conn = root / name
    conn.mkdir()
    (conn / "status").write_text(f"{status}\n")
    if bus is not None:
        (conn / f"i2c-{bus}").mkdir()


def make_brightness(tmp_path, laptop_percent, external=True):
    make_connector(tmp_path, "card1-eDP-1", "connected", bus=11)
    if external:
        make_connector(tmp_path, "card1-DP-2", "connected", bus=13)
    calls = {"laptop": [], "ddc": []}
    b = Brightness(
        drm_root=tmp_path,
        read_laptop=lambda: laptop_percent,
        set_laptop=lambda pct: calls["laptop"].append(pct),
        set_ddc=lambda bus, value: calls["ddc"].append((bus, value)),
        schedule=lambda delay, fn: fn(),
    )
    return b, calls


def test_finds_connected_external_buses_only(tmp_path):
    make_connector(tmp_path, "card1-eDP-1", "connected", bus=11)
    make_connector(tmp_path, "card1-DP-1", "disconnected", bus=12)
    make_connector(tmp_path, "card1-DP-2", "connected", bus=13)
    make_connector(tmp_path, "card1-HDMI-A-1", "connected")  # no i2c child

    assert external_ddc_buses(tmp_path) == [13]


def test_sync_rounds_laptop_to_nearest_ten_and_sets_both(tmp_path):
    b, calls = make_brightness(tmp_path, laptop_percent=64.6)
    b.sync()
    assert b.level == 60
    assert calls["laptop"] == [60]
    assert calls["ddc"] == [(13, 60)]


def test_sync_rounds_half_up(tmp_path):
    b, _ = make_brightness(tmp_path, laptop_percent=45)
    b.sync()
    assert b.level == 50


def test_adjust_fades_laptop_and_sends_absolute_ddc(tmp_path):
    b, calls = make_brightness(tmp_path, laptop_percent=50)
    b.sync()
    calls["laptop"].clear(); calls["ddc"].clear()

    b.adjust(+1)
    assert b.level == 60
    assert calls["laptop"] == list(range(51, 61))
    assert calls["ddc"] == [(13, 60)]

    calls["laptop"].clear(); calls["ddc"].clear()
    b.adjust(-1)
    assert calls["laptop"] == list(range(59, 49, -1))
    assert calls["ddc"] == [(13, 50)]


def test_adjust_clamps_and_skips_no_ops(tmp_path):
    b, calls = make_brightness(tmp_path, laptop_percent=100)
    b.sync()
    calls["laptop"].clear(); calls["ddc"].clear()

    b.adjust(+1)
    assert b.level == 100
    assert calls == {"laptop": [], "ddc": []}


def test_adjust_without_external_monitor_only_touches_laptop(tmp_path):
    b, calls = make_brightness(tmp_path, laptop_percent=50, external=False)
    b.sync()
    b.adjust(+1)
    assert calls["ddc"] == []
    assert calls["laptop"][-1] == 60


def test_adjust_before_sync_syncs_first(tmp_path):
    b, calls = make_brightness(tmp_path, laptop_percent=30)
    b.adjust(+1)
    assert b.level == 40
    assert calls["ddc"][-1] == (13, 40)


def test_adjust_sets_external_before_laptop_fade(tmp_path):
    make_connector(tmp_path, "card1-eDP-1", "connected", bus=11)
    make_connector(tmp_path, "card1-DP-2", "connected", bus=13)
    order = []
    b = Brightness(
        drm_root=tmp_path,
        read_laptop=lambda: 50,
        set_laptop=lambda pct: order.append(("laptop", pct)),
        set_ddc=lambda bus, value: order.append(("ddc", value)),
        schedule=lambda delay, fn: fn(),
    )
    b.sync()
    order.clear()
    b.adjust(+1)
    assert order[0] == ("ddc", 60)
    assert order[1:] == [("laptop", p) for p in range(51, 61)]


def test_fade_is_scheduled_over_time(tmp_path):
    make_connector(tmp_path, "card1-eDP-1", "connected", bus=11)
    scheduled = []
    b = Brightness(
        drm_root=tmp_path,
        read_laptop=lambda: 50,
        set_laptop=lambda pct: None,
        set_ddc=lambda bus, value: None,
        schedule=lambda delay, fn: scheduled.append(delay),
    )
    b.sync()
    b.adjust(+1)
    assert len(scheduled) == 10
    assert scheduled[0] == 0
    assert scheduled == sorted(scheduled)
    assert 0.15 <= scheduled[-1] <= 0.25


def test_new_press_mid_fade_continues_from_current_laptop_level(tmp_path):
    make_connector(tmp_path, "card1-eDP-1", "connected", bus=11)
    pending = []
    laptop = []
    b = Brightness(
        drm_root=tmp_path,
        read_laptop=lambda: 50,
        set_laptop=laptop.append,
        set_ddc=lambda bus, value: None,
        schedule=lambda delay, fn: pending.append(fn),
    )
    b.sync()
    laptop.clear()

    b.adjust(+1)                 # fade 51..60 queued
    first_fade = pending[:]
    pending.clear()
    for fn in first_fade[:3]:    # only 51, 52, 53 run before the next press
        fn()
    b.adjust(+1)                 # new fade 54..70; old steps now stale
    for fn in first_fade[3:] + pending:
        fn()

    assert laptop == list(range(51, 71))
    assert b.level == 70
