"""GPU Switchboard v11 — use set_media with PIL images to force background repaints."""

import json
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image as PILImage

from src.backend.PluginManager.ActionBase import ActionBase
from loguru import logger as log

log.info("=== GPU SWITCHBOARD V11 LOADED ===")

_STATUS_JSON = Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/status.json"
_POLL_SCRIPT = str(Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/poll_status.py")
_HOST_CWD = str(Path.home())
_CACHE_TTL = 2
_POLL_INTERVAL = 3
_KEY_SIZE = 72  # StreamDeck Original key size

# Colors (R, G, B)
_GREEN_ON = (38, 162, 105)         # #26A269
_GREEN_ON_BG = (12, 45, 20)
_GREEN_ON_LABEL = [160, 210, 170, 255]
_YELLOW = (245, 194, 17)           # #F5C211
_YELLOW_BG = (60, 50, 10)
_ORANGE_RESERVED = [245, 194, 17, 255]
_ORANGE_RESERVED_BG = (50, 42, 8)
_ERR_RED = [255, 80, 80, 255]
_ERR_BG = (50, 15, 15)
_GRAY_LABEL = [150, 150, 150, 255]
_GRAY_BG = (50, 50, 50)
_WHITE = [255, 255, 255, 255]


def _make_bg(color_rgb):
    """Create a solid color PIL image for key background."""
    return PILImage.new("RGB", (_KEY_SIZE, _KEY_SIZE), color_rgb)


# Pre-generate static backgrounds
_BG_CACHE = {}


def _get_bg(color_rgb):
    if color_rgb not in _BG_CACHE:
        _BG_CACHE[color_rgb] = _make_bg(color_rgb)
    return _BG_CACHE[color_rgb].copy()


def _host_cmd(args, timeout=15):
    try:
        subprocess.run(
            ["flatpak-spawn", "--host"] + args,
            capture_output=True, timeout=timeout, cwd=_HOST_CWD,
        )
        return True
    except Exception as e:
        log.warning(f"GPU host: {e}")
        return False


def _host_fire(args):
    def _run():
        try:
            subprocess.run(
                ["flatpak-spawn", "--host"] + args,
                capture_output=True, timeout=300, cwd=_HOST_CWD,
            )
        except Exception as e:
            log.warning(f"GPU fire: {e}")
    threading.Thread(target=_run, daemon=True).start()


def _read_status(plugin):
    now = time.time()
    last_poll = getattr(plugin, "_gp_poll_t", 0)
    if (now - last_poll) >= _POLL_INTERVAL:
        plugin._gp_poll_t = now
        threading.Thread(target=_host_cmd, args=(["python3", _POLL_SCRIPT],), daemon=True).start()

    cache_t = getattr(plugin, "_gp_cache_t", 0)
    if (now - cache_t) < _CACHE_TTL:
        return getattr(plugin, "_gp_cache", None)

    try:
        data = json.loads(_STATUS_JSON.read_text())
        if data.get("_ok"):
            plugin._gp_cache = data
            plugin._gp_cache_t = now
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return getattr(plugin, "_gp_cache", None)


class GPUAction(ActionBase):
    PROFILE = ""
    LABEL = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_configuration = False
        self._last_bg = None

    def on_ready(self):
        threading.Thread(target=self._boot_poll, daemon=True).start()

    def _boot_poll(self):
        _host_cmd(["python3", _POLL_SCRIPT], timeout=10)
        self._safe_render()

    def on_tick(self):
        self._safe_render()

    def _get_cmd(self):
        return ["python3", _POLL_SCRIPT, "switch", self.PROFILE]

    def on_key_down(self):
        st = _read_status(self.plugin_base)
        if st and st.get("profile") == self.PROFILE:
            return
        self.plugin_base._gp_switching_to = self.PROFILE
        self.plugin_base._gp_switching_since = time.time()
        _host_fire(self._get_cmd())
        self.plugin_base._gp_cache_t = 0
        self.plugin_base._gp_poll_t = 0

    def _safe_render(self):
        try:
            self._render()
        except Exception:
            pass

    def _set_bg(self, color_rgb):
        """Set background via PIL image, skip if unchanged."""
        if self._last_bg == color_rgb:
            return
        self._last_bg = color_rgb
        self.set_media(image=_get_bg(color_rgb), update=False)

    def _render(self):
        st = _read_status(self.plugin_base)

        switching_to = getattr(self.plugin_base, "_gp_switching_to", None)
        switching_since = getattr(self.plugin_base, "_gp_switching_since", 0)

        if switching_to and st:
            if st.get("profile") == switching_to:
                self.plugin_base._gp_switching_to = None
                switching_to = None
            elif (time.time() - switching_since) > 180:
                self.plugin_base._gp_switching_to = None
                switching_to = None

        # ERROR
        if st is None:
            self._set_bg(_ERR_BG)
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="ERR", font_size=18, color=_ERR_RED)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_GRAY_LABEL)
            return

        active = st.get("profile", "")
        is_on = (active == self.PROFILE)
        reservation = st.get("reservation")
        has_reservation = reservation is not None

        # SWITCHING — yellow #F5C211
        if switching_to == self.PROFILE and not is_on:
            self._set_bg(_YELLOW_BG)
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="...", font_size=22, color=list(_YELLOW) + [255])
            self.set_bottom_label(text=self.LABEL, font_size=12, color=list(_YELLOW) + [255])
            return

        if is_on:
            # ON — green #26A269
            self._set_bg(_GREEN_ON_BG)
            gpu = st.get("gpu", {})
            used = gpu.get("memory_used_mb", 0)
            vg = f"{used / 1024:.1f}G" if used else ""

            if has_reservation and reservation.get("shots", 0) > 0:
                shots_left = reservation.get("shots_remaining", 0)
                top_text = f"{vg} [{shots_left}]"
            else:
                top_text = vg

            self.set_top_label(text=top_text, font_size=10, color=_GREEN_ON_LABEL)
            self.set_center_label(text="ON", font_size=22, color=list(_GREEN_ON) + [255])
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_GREEN_ON_LABEL)
        else:
            # OFF
            if has_reservation:
                self._set_bg(_ORANGE_RESERVED_BG)
                self.set_top_label(text="", font_size=1)
                self.set_center_label(text="OFF", font_size=18, color=_ORANGE_RESERVED)
                self.set_bottom_label(text=self.LABEL, font_size=12, color=_ORANGE_RESERVED)
            else:
                self._set_bg(_GRAY_BG)
                self.set_top_label(text="", font_size=1)
                self.set_center_label(text="OFF", font_size=18, color=_WHITE)
                self.set_bottom_label(text=self.LABEL, font_size=12, color=_GRAY_LABEL)


GPUShotAction = GPUAction
