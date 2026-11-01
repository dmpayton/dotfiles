"""
Claude plan usage as three stacked horizontal bars: the 5-hour session
window, the all-models weekly limit, and one model-scoped weekly limit
(Fable by default).

Data comes from the undocumented endpoint Claude Code itself uses, which
accepts the OAuth token Claude Code keeps in ~/.claude/.credentials.json.
The token is re-read on every poll and never refreshed here: refresh
tokens are single-use, so refreshing from the widget would race Claude
Code and log it out. If the token has gone stale the widget just shows
an error until Claude Code next runs and refreshes it.
"""
from __future__ import annotations

import datetime
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from libqtile.log_utils import logger
from libqtile.widget import base
from qtile_extras.widget.mixins import TooltipMixin

USAGE_URL = 'https://api.anthropic.com/api/oauth/usage'
CREDENTIALS_PATH = '~/.claude/.credentials.json'


@dataclass
class Limit:
    label: str
    percent: float | None
    resets_at: datetime.datetime | None


class UsageError(Exception):
    pass


def read_token(path: str = CREDENTIALS_PATH) -> str:
    try:
        with open(os.path.expanduser(path)) as f:
            return json.load(f)['claudeAiOauth']['accessToken']
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise UsageError(f'no Claude credentials ({e.__class__.__name__})') from e


def fetch_usage(token: str, timeout: float = 10) -> dict:
    request = urllib.request.Request(USAGE_URL, headers={
        'Authorization': f'Bearer {token}',
        'anthropic-beta': 'oauth-2025-04-20',
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise UsageError('token expired; run claude to refresh it') from e
        raise UsageError(f'HTTP {e.code}') from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise UsageError(str(getattr(e, 'reason', e))) from e


def _parse_time(value) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def parse_limits(data: dict, scoped_model: str = 'Fable') -> list[Limit]:
    """Pick the session, weekly and model-scoped weekly entries out of the
    response's `limits` array, always returning all three in that order.
    The response format is undocumented and shifts, so anything missing
    comes back with percent=None rather than raising."""
    session = weekly = scoped = None
    for entry in (data or {}).get('limits') or []:
        if not isinstance(entry, dict):
            continue
        kind = entry.get('kind')
        if kind == 'session':
            session = entry
        elif kind == 'weekly_all':
            weekly = entry
        elif kind == 'weekly_scoped':
            model = ((entry.get('scope') or {}).get('model') or {}).get('display_name')
            if model == scoped_model:
                scoped = entry

    def limit(label, entry):
        entry = entry or {}
        percent = entry.get('percent')
        if not isinstance(percent, (int, float)):
            percent = None
        return Limit(label, percent, _parse_time(entry.get('resets_at')))

    return [
        limit('Session', session),
        limit('Week', weekly),
        limit(scoped_model, scoped),
    ]


def format_reset(resets_at: datetime.datetime | None, now: datetime.datetime) -> str:
    if resets_at is None:
        return ''
    # resets_at arrives a fraction of a second shy of the boundary
    # (16:59:59.67), so round to the nearest minute before display.
    local = (resets_at + datetime.timedelta(seconds=30)).astimezone(now.tzinfo)
    clock = local.strftime('%I:%M %p').lstrip('0')
    if local.date() == now.date():
        return f'resets {clock}'
    return f'resets {local.strftime("%a")} {clock}'


def format_tooltip(limits: list[Limit], now: datetime.datetime) -> str:
    width = max(len(l.label) for l in limits)
    lines = []
    for l in limits:
        percent = '?' if l.percent is None else f'{l.percent:.0f}%'
        reset = format_reset(l.resets_at, now)
        lines.append(f'{l.label:<{width}}  {percent:>4}  {reset}'.rstrip())
    return '\n'.join(lines)


class ClaudeUsage(base._Widget, TooltipMixin):
    """Three stacked bars showing Claude session / weekly / scoped-model
    usage. Hover for exact numbers and reset times; click to refresh."""

    defaults = [
        ('update_interval', 180, 'Seconds between usage polls'),
        ('credentials_path', CREDENTIALS_PATH, 'Claude Code OAuth credentials file'),
        ('scoped_model', 'Fable', 'Model name for the third (model-scoped weekly) bar'),
        ('bar_height', 4, 'Height of each usage bar in pixels'),
        ('bar_gap', 3, 'Vertical gap between bars in pixels'),
        ('margin_x', 10, 'Horizontal margin inside the widget'),
        ('track_color', '#1c2a4a', 'Unfilled portion of each bar'),
        ('fill_color', '#44D6E3', 'Fill below warn_percent'),
        ('warn_color', '#F2C03B', 'Fill at or above warn_percent'),
        ('critical_color', '#E31677', 'Fill at or above critical_percent'),
        ('warn_percent', 75, 'Percent at which a bar turns warn_color'),
        ('critical_percent', 90, 'Percent at which a bar turns critical_color'),
    ]

    def __init__(self, width=60, **config):
        base._Widget.__init__(self, width, **config)
        self.add_defaults(ClaudeUsage.defaults)
        TooltipMixin.__init__(self, **config)
        self.add_defaults(TooltipMixin.defaults)
        self.limits = parse_limits({}, self.scoped_model)
        self.error = None
        self._fetching = False
        self.add_callbacks({'Button1': self.refresh})
        self.tooltip_text = 'Loading Claude usage…'

    def timer_setup(self):
        self.refresh()
        self.timeout_add(self.update_interval, self._tick)

    def _tick(self):
        self.refresh()
        self.timeout_add(self.update_interval, self._tick)

    def _fetch(self):
        return fetch_usage(read_token(self.credentials_path))

    def refresh(self):
        if self._fetching:
            return
        self._fetching = True
        future = self.qtile.run_in_executor(self._fetch)
        future.add_done_callback(self._on_fetched)

    def _on_fetched(self, future):
        self._fetching = False
        try:
            self.limits = parse_limits(future.result(), self.scoped_model)
            self.error = None
        except UsageError as e:
            self.error = str(e)
        except Exception as e:
            logger.exception('ClaudeUsage: unexpected error fetching usage')
            self.error = str(e)
        now = datetime.datetime.now().astimezone()
        self.tooltip_text = format_tooltip(self.limits, now)
        if self.error:
            self.tooltip_text += f'\n\n{self.error}'
        self.draw()

    def color_for(self, percent):
        if percent >= self.critical_percent:
            return self.critical_color
        if percent >= self.warn_percent:
            return self.warn_color
        return self.fill_color

    def draw(self):
        if not self.configured:
            return
        self.drawer.clear(self.background or self.bar.background)

        count = len(self.limits)
        total = count * self.bar_height + (count - 1) * self.bar_gap
        y = (self.bar.height - total) / 2
        x = self.margin_x
        width = self.length - 2 * self.margin_x

        for l in self.limits:
            self.drawer.set_source_rgb(self.track_color)
            self.drawer.ctx.rectangle(x, y, width, self.bar_height)
            self.drawer.ctx.fill()
            if l.percent is not None and l.percent > 0:
                fill = width * min(l.percent, 100) / 100
                self.drawer.set_source_rgb(self.color_for(l.percent))
                self.drawer.ctx.rectangle(x, y, fill, self.bar_height)
                self.drawer.ctx.fill()
            y += self.bar_height + self.bar_gap

        self.drawer.draw(offsetx=self.offsetx, offsety=self.offsety, width=self.length)
