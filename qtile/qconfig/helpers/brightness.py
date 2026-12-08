'''
Keep the laptop panel and external monitors at the same brightness.

The laptop backlight is the source of truth at startup: its level is rounded to
the nearest 10 and pushed to every screen. After that we track the level
ourselves and always send absolute values.

External monitors are driven over DDC/CI. Some (e.g. the BOE portable display)
report garbage when brightness is read back, so ddcutil's write verification
always fails and getvcp can't be trusted; hence --noverify and the internal
counter. Steps are 10 because that monitor maps DDC values to a 0-10 menu.
'''
import subprocess
from functools import partial
from pathlib import Path

DRM_ROOT = Path('/sys/class/drm')
LAPTOP_DEVICE = 'amdgpu_bl1'
STEP = 10
FADE_STEP_SECONDS = 0.02  # 10 steps ~= 200ms, roughly matching a DDC write


def external_ddc_buses(drm_root=DRM_ROOT):
    '''Return i2c bus numbers of connected, non-laptop displays.'''
    buses = []
    for conn in sorted(Path(drm_root).glob('card*-*')):
        if '-eDP-' in conn.name:
            continue
        try:
            if (conn / 'status').read_text().strip() != 'connected':
                continue
        except OSError:
            continue
        for i2c in conn.glob('i2c-*'):
            buses.append(int(i2c.name.removeprefix('i2c-')))
    return sorted(buses)


def read_laptop_percent(device=LAPTOP_DEVICE):
    # Machine-readable output: device,class,current,percent,max
    out = subprocess.run(
        ['brightnessctl', '-d', device, '-m'], capture_output=True, text=True, check=True
    ).stdout.strip()
    fields = out.split(',')
    return int(fields[2]) * 100 / int(fields[4])


def set_laptop_percent(percent, device=LAPTOP_DEVICE):
    subprocess.run(
        ['brightnessctl', '-d', device, 'set', f'{percent}%'],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def qtile_call_later(delay, fn):
    from libqtile import qtile
    qtile.call_later(delay, fn)


def set_ddc_brightness(bus, value):
    subprocess.Popen(
        ['ddcutil', '--bus', str(bus), '--noverify', 'setvcp', '10', str(value)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class Brightness:
    def __init__(
        self,
        drm_root=DRM_ROOT,
        read_laptop=read_laptop_percent,
        set_laptop=set_laptop_percent,
        set_ddc=set_ddc_brightness,
        schedule=qtile_call_later,
    ):
        self.drm_root = drm_root
        self.read_laptop = read_laptop
        self.set_laptop = set_laptop
        self.set_ddc = set_ddc
        self.schedule = schedule
        self.level = None
        self._laptop_pct = None
        self._fade_gen = 0

    def _set_external(self, level):
        for bus in external_ddc_buses(self.drm_root):
            self.set_ddc(bus, level)

    def sync(self):
        '''Round the laptop's brightness to the nearest 10 and apply it everywhere.'''
        self._fade_gen += 1  # cancel any fade in flight
        self.level = int(self.read_laptop() / STEP + 0.5) * STEP
        self._laptop_pct = self.level
        self.set_laptop(self.level)
        self._set_external(self.level)

    def adjust(self, direction):
        '''Step all screens up (+1) or down (-1), fading the laptop in 1% steps.'''
        if self.level is None:
            self.sync()
        current = self.level
        assert current is not None
        target = max(0, min(100, current + direction * STEP))
        if target == current:
            return
        # External first: ddcutil runs in the background, so it changes
        # alongside the laptop fade instead of after it.
        self._set_external(target)
        self._fade_laptop(target)
        self.level = target

    def _fade_laptop(self, target):
        '''
        Schedule 1% steps from wherever the laptop is now (which may be partway
        through an earlier fade) to target. Starting a new fade cancels the old one.
        '''
        self._fade_gen += 1
        gen = self._fade_gen
        start = self._laptop_pct
        sign = 1 if target > start else -1
        for i, pct in enumerate(range(start + sign, target + sign, sign)):
            self.schedule(i * FADE_STEP_SECONDS, partial(self._fade_step, gen, pct))

    def _fade_step(self, gen, pct):
        if gen != self._fade_gen:
            return
        self.set_laptop(pct)
        self._laptop_pct = pct


brightness = Brightness()
