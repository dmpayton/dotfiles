from __future__ import annotations

import calendar
import datetime
import subprocess

from libqtile import hook
from libqtile.backend.x11.xkeysyms import keysyms
from libqtile.configurable import Configurable
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText


def _lighten(hex_color: str, amount: float = 0.15) -> str:
    """Blend hex_color toward white by `amount` (0-1). There's no lighter
    shade in the theme's palette to hover-highlight with, so derive one
    instead of hardcoding an unrelated color."""
    hex_color = hex_color.lstrip('#')
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (int(c + (255 - c) * amount) for c in (r, g, b))
    return f'#{r:02x}{g:02x}{b:02x}'


def _trim_trailing_blank_rows(lines: list[str]) -> list[str]:
    """cal always pads its output to a fixed 6-week-row height with blank
    trailing lines, even for months that only need 4 or 5 weeks. Drop
    that padding so short months don't reserve popup height for weeks
    that don't exist."""
    last = len(lines) - 1
    while last > 0 and not lines[last].strip():
        last -= 1
    return lines[:last + 1]


def grid_row_count(cal_output: str) -> int:
    """Number of lines format_calendar_grid will render for this cal
    output: the header row plus however many week rows the month
    actually needs."""
    lines = cal_output.splitlines()
    if not lines:
        return 0
    return len(_trim_trailing_blank_rows(lines[1:]))


PAGE_KEYS = {
    keysyms['comma']: (-1, 0),
    keysyms['period']: (1, 0),
    keysyms['less']: (0, -1),
    keysyms['greater']: (0, 1),
}

ROW_ORDER = ('prev_year', 'prev_month', 'title', 'next_month', 'next_year')


class _ClickableText(PopupText):
    """A PopupText with a click action: shows a pointer/hand cursor while
    the mouse (not keyboard Tab-focus, which doesn't move the pointer)
    hovers over it. X11 cursors are set per-window, not per-region, so
    this swaps the popup's whole-window cursor as the real pointer
    enters/leaves this control's own hitbox."""

    def mouse_enter(self, x, y):
        super().mouse_enter(x, y)
        self.win.window.set_cursor('hand2')

    def mouse_leave(self, x, y):
        super().mouse_leave(x, y)
        self.win.window.set_cursor('left_ptr')


class _HoverBoldText(_ClickableText):
    """A PopupText that renders bold while focused (mouse-hover or
    keyboard Tab focus both go through focus()/unfocus()), instead of
    qtile_extras's colour-based highlight_method -- there's no built-in
    'bold' highlight_method, so this swaps the rendered markup directly."""

    def focus(self):
        super().focus()
        self.layout.text = f'<b>{self._text}</b>'

    def unfocus(self):
        super().unfocus()
        self.layout.text = self._text


class CalendarPopup(Configurable):
    """Build and show the clock-click calendar popup."""

    defaults = [
        ("margin", 15, "Margin around the popup's edge"),
        ("x_offset", -9, "Horizontal popup offset relative to the bar"),
        ("y_offset", 47, "Vertical popup offset relative to the bar"),
        ("title_bar_padding", 6, "Gap between the title container's edge and its buttons/text"),
        ("title_bar_radius", 8, "Corner rounding of the title container"),
        ("fontsize", 18, "Font size for arrows, title, and day grid"),
        ("mono_font", "monospace", "Day-grid font family"),
        ("month_color", "#ffffff", "Colour of the month/year title text"),
        ("today_color", "#ffffff", "Colour of today's highlighted day number"),
        ("weekend_color", "#ffffff", "Colour of Saturday/Sunday columns"),
        ("weekday_color", "#ffffff", "Colour of Monday-Friday columns and weekday headers"),
        ("foreground", "#ffffff", "Default text colour for arrows and title"),
        ("background", "#000000", "Popup background colour"),
        ("alt_background", "#111111", "Title container background colour"),
        ("border", "#ffffff", "Popup border colour, and title/arrow hover accent colour"),
        ("prev_year_label", '«', "Label for the 'previous year' button"),
        ("prev_month_label", '‹', "Label for the 'previous month' button"),
        ("next_month_label", '›', "Label for the 'next month' button"),
        ("next_year_label", '»', "Label for the 'next year' button"),
    ]

    # Both of these are just the initial construction guess -- real usage
    # (a live qtile instance) immediately overrides them in
    # _fit_popup_to_content with the actual measured content width/height,
    # so their values only matter for the qtile=None path tests use (no
    # real X connection to measure against). Not configurable: not a real
    # user-facing setting.
    _POPUP_WIDTH = 230
    _ROW_HEIGHT = 22
    _TITLE_ROW_SPAN = 1

    def __init__(self, **config):
        Configurable.__init__(self, **config)
        self.add_defaults(CalendarPopup.defaults)
        self.arrow_hover_background = _lighten(self.background)
        self._popup: PopupGridLayout | None = None

    @property
    def _title_body_gap(self) -> int:
        """Gap between the title row and the day grid."""
        return self.margin // 2

    def _format_line(self, line: str, is_header: bool, highlight_day: int | None) -> str:
        line = line.rstrip('\n').ljust(20)
        cells = [line[i * 3:(i + 1) * 3] for i in range(7)]
        out = []

        for col, cell in enumerate(cells):
            is_weekend = col in (0, 6)
            color = self.weekend_color if is_weekend else self.weekday_color

            raw = cell.strip()

            if not raw:
                out.append(cell)
                continue

            if is_header:
                out.append(f'<span foreground="{color}"><b>{cell}</b></span>')
                continue

            if raw.isdigit():
                day = int(raw)
                if highlight_day is not None and day == highlight_day:
                    out.append(f'<b><span foreground="{self.today_color}">{cell}</span></b>')
                else:
                    out.append(f'<span foreground="{color}">{cell}</span>')
            else:
                out.append(cell)

        # Not rstripped: every formatted line must stay the same width so the
        # grid's h_align='center' block-centers consistently across rows --
        # a short trailing week (e.g. the last row of a month) would otherwise
        # shift left/right relative to full rows.
        return ''.join(out)

    def format_month_title(self, month: int, year: int) -> str:
        title = f'{calendar.month_abbr[month]} {year}'
        return f'<span foreground="{self.month_color}"><b>{title}</b></span>'

    def format_calendar_grid(
        self,
        month: int | None = None,
        year: int | None = None,
        today: datetime.date | None = None,
        cal_output: str | None = None,
    ) -> str:
        if today is None:
            today = datetime.date.today()
        if month is None:
            month = today.month
        if year is None:
            year = today.year

        if cal_output is None:
            cal_output = subprocess.check_output(
                ['cal', str(month), str(year)], text=True,
            )

        lines = cal_output.splitlines()
        if not lines:
            return ''

        lines = _trim_trailing_blank_rows(lines[1:])

        is_current_month = (month, year) == (today.month, today.year)
        highlight_day = today.day if is_current_month else None

        grid = '\n'.join(
            self._format_line(line, is_header=(i == 0), highlight_day=highlight_day)
            for i, line in enumerate(lines)
        )
        return f'<span font_desc="{self.mono_font}">{grid}</span>'

    def _fit_popup_to_content(self, popup, qtile) -> None:
        """Resize the popup -- both width and height -- to a consistent
        margin around its actual rendered content, measured from each
        control's real Pango text layout, instead of estimating fixed
        pixel dimensions that drift out of sync whenever fontsize
        changes. Requires a real X connection to measure: a no-op when
        building without one (e.g. tests with qtile=None), which just
        keeps whatever size PopupGridLayout's row/col-based estimate
        produced."""
        if qtile is None:
            return

        popup._configure(qtile)
        by_name = {c.name: c for c in popup.controls}
        body = by_name['body']

        # The grid is monospace and by far the widest control (7 columns of
        # day numbers) -- measure its natural, unwrapped width and size
        # every control's column off of that, so width tracks fontsize
        # the same way height already tracks row count.
        body.layout.reset_width()
        body_width = body.layout.width
        col_width = body_width / 7

        for control in popup.controls:
            control.offsetx = int(control.col * col_width) + self.margin
            control.width = int(control.col_span * col_width)
            control.layout.width = control.width

        new_width = 2 * self.margin + body_width
        popup.popup.width = new_width
        popup.width = new_width

        title_height = by_name['title'].layout.height
        body_height = body.layout.height
        title_bar_height = title_height + 2 * self.title_bar_padding

        title_bg = by_name['title_bg']
        title_bg.offsetx = self.margin
        title_bg.offsety = self.margin
        title_bg.width = new_width - 2 * self.margin
        title_bg.height = title_bar_height

        # Buttons/title are inset from the container's edges by
        # title_bar_padding on every side (not filling the bar) --
        # computed with their own, slightly narrower column width so all
        # 4 arrow buttons stay exactly the same width as each other,
        # rather than only shrinking the outermost two and leaving the
        # inner two full width.
        row0_usable_width = title_bg.width - 2 * self.title_bar_padding
        row0_col_width = row0_usable_width / 7
        for name in ROW_ORDER:
            control = by_name[name]
            control.offsetx = self.margin + self.title_bar_padding + int(control.col * row0_col_width)
            control.width = int(control.col_span * row0_col_width)
            control.layout.width = control.width
            control.offsety = self.margin + self.title_bar_padding
            control.height = title_height

        body.offsety = self.margin + title_bar_height + self._title_body_gap
        body.height = body_height

        new_height = self.margin + title_bar_height + self._title_body_gap + body_height + self.margin
        popup.popup.height = new_height
        popup.height = new_height

    def _arrow(self, text, name, col, callback):
        return _HoverBoldText(
            text=text,
            name=name,
            markup=True,
            row=0, col=col,
            h_align='center',
            v_align='middle',
            fontsize=self.fontsize,
            foreground=self.foreground,
            # Matches title_bg's own colour exactly -- a control's paint()
            # always fills its own background first (falling back to the
            # popup's outer background if unset, which would otherwise punch
            # a dark-navy hole in the container at rest), and since this
            # matches the container underneath, the button's own corner
            # rounding is invisible at rest and only shows on hover, where
            # `highlight`'s different colour makes the rounded chip visible.
            background=self.alt_background,
            highlight=self.arrow_hover_background,
            mouse_callbacks={'Button1': callback},
        )

    def _build_popup(self, qtile, month=None, year=None, on_navigate=None) -> PopupGridLayout:
        """Build a popup sized for exactly one month's grid. Paging
        doesn't redraw this popup in place -- since qtile_extras popups
        don't support reflowing content after they're shown, a month
        with a different number of week rows needs a differently-sized
        window, so _page/_go_to_today call on_navigate(month, year)
        instead, and show() builds and shows a fresh popup for that
        month, then kills this one."""
        today = datetime.date.today()
        if month is None:
            month = today.month
        if year is None:
            year = today.year

        cal_output = subprocess.check_output(
            ['cal', str(month), str(year)], text=True,
        )
        grid_rows = grid_row_count(cal_output)
        total_rows = self._TITLE_ROW_SPAN + grid_rows
        popup_height = 2 * self.margin + total_rows * self._ROW_HEIGHT

        def _navigate(new_month: int, new_year: int) -> None:
            if on_navigate is not None:
                on_navigate(new_month, new_year)

        def _page(delta_months: int = 0, delta_years: int = 0) -> None:
            total = (year * 12 + (month - 1)) + delta_months + delta_years * 12
            new_year, new_month0 = divmod(total, 12)
            _navigate(new_month0 + 1, new_year)

        def _go_to_today() -> None:
            _navigate(today.month, today.year)

        def _arrow_callback(delta_months: int = 0, delta_years: int = 0):
            return lambda: _page(delta_months=delta_months, delta_years=delta_years)

        popup = PopupGridLayout(
            qtile,
            rows=total_rows,
            cols=7,
            width=self._POPUP_WIDTH,
            height=popup_height,
            margin=self.margin,
            background=self.background,
            border=self.border,
            border_width=2,
            close_on_click=False,
            # Without this, PopupGridLayout auto-focuses (and thus
            # hover/focus-highlights) controls[0] -- prev_year -- at
            # construction time, with no real hover involved.
            initial_focus=None,
            # TEMPORARY: disable Escape-to-close so the popup only closes via
            # a clock re-click, to hold it open for screenshots.
            keymap={
                'close': [],
                'left': ['Left', 'h'],
                'right': ['Right', 'l'],
                'up': ['Up', 'j'],
                'down': ['Down', 'k'],
                'select': ['Return', 'space'],
                'step': ['Tab'],
            },
            controls=[
                # Drawn first (bottom layer) -- the shared title-row container
                # background, with the buttons/title painted over it.
                PopupText(
                    text='',
                    name='title_bg',
                    row=0, col=0, col_span=7,
                    background=self.alt_background,
                    highlight_radius=self.title_bar_radius,
                ),
                self._arrow(self.prev_year_label, 'prev_year', 0, _arrow_callback(delta_years=-1)),
                self._arrow(self.prev_month_label, 'prev_month', 1, _arrow_callback(delta_months=-1)),
                _ClickableText(
                    text=self.format_month_title(month, year),
                    name='title',
                    markup=True,
                    row=0, col=2, col_span=3,
                    h_align='center',
                    v_align='middle',
                    fontsize=self.fontsize,
                    foreground=self.foreground,
                    # See the matching comment in _arrow().
                    background=self.alt_background,
                    # Force this control focusable so the popup grabs keyboard
                    # focus (PopupGridLayout only wires up Escape/keyboard
                    # handling when it has at least one focusable control).
                    can_focus=True,
                    # Recolors and gets a lightened background on hover/
                    # keyboard-focus, as a click affordance (matching the
                    # arrow controls' background hover in _arrow()).
                    highlight=self.arrow_hover_background,
                    foreground_highlighted=self.border,
                    # Click the title to jump back to the current month.
                    mouse_callbacks={'Button1': _go_to_today},
                ),
                self._arrow(self.next_month_label, 'next_month', 5, _arrow_callback(delta_months=1)),
                self._arrow(self.next_year_label, 'next_year', 6, _arrow_callback(delta_years=1)),
                PopupText(
                    text=self.format_calendar_grid(month, year, today=today, cal_output=cal_output),
                    name='body',
                    markup=True,
                    row=1, col=0, col_span=7,
                    row_span=grid_rows,
                    h_align='center',
                    v_align='top',
                    fontsize=self.fontsize,
                    foreground=self.foreground,
                ),
            ],
        )
        popup._page = _page
        self._fit_popup_to_content(popup, qtile)
        return popup

    def _wrap_key_press(self, popup, page) -> None:
        """Intercept comma/period/less/greater on the popup's own key
        handler to page months/years, falling through to the original
        handler (Tab/Escape/click-to-select navigation) for every other
        key. Only affects key presses while this popup owns X input
        focus -- never registered as a global qtile Key() binding, so it
        can't swallow typing anywhere else."""
        original = popup.popup.win.process_key_press

        def process_key_press(keycode):
            delta = PAGE_KEYS.get(keycode)
            if delta is not None:
                page(*delta)
                return
            original(keycode)

        popup.popup.win.process_key_press = process_key_press

    def show(self):
        """Build the clock-click callback. Toggle behaviour: if a popup
        from a previous call is still open, closes it instead of opening
        a second one (mirrors LayoutHelpPopup.show()).

        TEMPORARY: click-outside/focus-change and Escape are disabled
        below so the popup only closes via a clock re-click, to hold it
        open for screenshots while the design is finalized."""

        def _open(qtile, month=None, year=None) -> None:
            old_popup = self._popup

            popup = self._build_popup(
                qtile, month=month, year=year,
                on_navigate=lambda new_month, new_year: _open(qtile, new_month, new_year),
            )
            self._popup = popup
            popup.show(x=self.x_offset, y=self.y_offset, relative_to=3, relative_to_bar=False)
            self._wrap_key_press(popup, popup._page)
            # PopupGridLayout.show() subscribes client_focus/focus_change,
            # which fire on ANY focus change (e.g. focus-follows-mouse) and
            # close the popup. Undo that.
            hook.unsubscribe.client_focus(popup.focus_change)
            hook.unsubscribe.focus_change(popup.focus_change)

            # Kill the old popup (if paging triggered this rebuild) only after
            # the new one is shown, so there's no gap with nothing displayed.
            if old_popup is not None:
                old_popup.kill()

        @lazy.function
        def _show(qtile):
            popup = self._popup
            if popup is not None and not popup._killed:
                popup.kill()
                self._popup = None
                return

            _open(qtile)

        return _show()
