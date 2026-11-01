import datetime
import json

import pytest

from qconfig.widgets import claude_usage
from qconfig.widgets.claude_usage import ClaudeUsage, Limit, UsageError

PACIFIC = datetime.timezone(datetime.timedelta(hours=-7))
NOW = datetime.datetime(2026, 10, 8, 19, 0, tzinfo=PACIFIC)

RESPONSE = {
    'five_hour': {'utilization': 5.0},
    'limits': [
        {'kind': 'session', 'percent': 5, 'resets_at': '2026-10-09T04:20:00.256374+00:00'},
        {'kind': 'weekly_all', 'percent': 25, 'resets_at': '2026-10-11T16:59:59.672468+00:00'},
        {'kind': 'weekly_scoped', 'percent': 40, 'resets_at': '2026-10-11T17:00:00+00:00',
         'scope': {'model': {'id': None, 'display_name': 'Fable'}, 'surface': None}},
        {'kind': 'weekly_scoped', 'percent': 99, 'resets_at': None,
         'scope': {'model': {'id': None, 'display_name': 'Other'}, 'surface': None}},
    ],
}


def test_parse_limits_picks_session_week_and_scoped_model_in_order():
    limits = claude_usage.parse_limits(RESPONSE)
    assert [(l.label, l.percent) for l in limits] == [('Session', 5), ('Week', 25), ('Fable', 40)]
    assert limits[0].resets_at == datetime.datetime(
        2026, 10, 9, 4, 20, 0, 256374, tzinfo=datetime.timezone.utc)


def test_parse_limits_scoped_model_is_configurable():
    limits = claude_usage.parse_limits(RESPONSE, scoped_model='Other')
    assert (limits[2].label, limits[2].percent, limits[2].resets_at) == ('Other', 99, None)


@pytest.mark.parametrize('data', [
    {},
    None,
    {'limits': None},
    {'limits': ['junk', {'kind': 'session', 'percent': 'lots'}]},
    {'limits': [{'kind': 'weekly_scoped', 'scope': None, 'percent': 3}]},
])
def test_parse_limits_tolerates_missing_or_malformed_data(data):
    limits = claude_usage.parse_limits(data)
    assert [(l.label, l.percent, l.resets_at) for l in limits] == [
        ('Session', None, None), ('Week', None, None), ('Fable', None, None)]


def test_format_reset_same_day_shows_time_only():
    resets = datetime.datetime(2026, 10, 9, 4, 20, tzinfo=datetime.timezone.utc)
    assert claude_usage.format_reset(resets, NOW) == 'resets 9:20 PM'


def test_format_reset_other_day_shows_weekday_and_rounds_to_minute():
    resets = datetime.datetime(2026, 10, 11, 16, 59, 59, 672468, tzinfo=datetime.timezone.utc)
    assert claude_usage.format_reset(resets, NOW) == 'resets Sun 10:00 AM'


def test_format_reset_none_is_blank():
    assert claude_usage.format_reset(None, NOW) == ''


def test_format_tooltip_aligns_columns_and_marks_unknown():
    limits = [
        Limit('Session', 5, datetime.datetime(2026, 10, 9, 4, 20, tzinfo=datetime.timezone.utc)),
        Limit('Week', 25.4, None),
        Limit('Fable', None, None),
    ]
    assert claude_usage.format_tooltip(limits, NOW) == (
        'Session    5%  resets 9:20 PM\n'
        'Week      25%\n'
        'Fable       ?'
    )


def test_read_token(tmp_path):
    path = tmp_path / 'creds.json'
    path.write_text(json.dumps({'claudeAiOauth': {'accessToken': 'abc'}}))
    assert claude_usage.read_token(str(path)) == 'abc'


@pytest.mark.parametrize('content', [None, 'not json', '{}', '{"claudeAiOauth": null}'])
def test_read_token_errors_become_usage_error(tmp_path, content):
    path = tmp_path / 'creds.json'
    if content is not None:
        path.write_text(content)
    with pytest.raises(UsageError):
        claude_usage.read_token(str(path))


@pytest.mark.parametrize('percent, expected', [
    (0, 'fill'), (74.9, 'fill'), (75, 'warn'), (89, 'warn'), (90, 'critical'), (100, 'critical'),
])
def test_color_for_thresholds(percent, expected):
    widget = ClaudeUsage(fill_color='fill', warn_color='warn', critical_color='critical')
    assert widget.color_for(percent) == expected
