"""GPU Switchboard v16 — 4 botones (flux1/flux2/gemma4/qwen), whisper-large eliminado."""

import json
import subprocess
import threading
import time
from pathlib import Path

from src.backend.PluginManager.ActionBase import ActionBase
from loguru import logger as log

log.info("=== GPU SWITCHBOARD V16 LOADED ===")

_STATUS_JSON = Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/status.json"
_POLL_SCRIPT = str(Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/poll_status.py")
_HOST_CWD = str(Path.home())
_CACHE_TTL = 2
_POLL_INTERVAL = 3

# Colors — all RGBA
_C_GREEN       = [38, 162, 105, 255]   # #26A269 — ON text
_C_GREEN_LIGHT = [180, 230, 200, 255]  # ON labels
_BG_GREEN      = [20, 80, 52, 255]     # dark shade of #26A269

_C_YELLOW      = [245, 194, 17, 255]   # #F5C211
_BG_YELLOW     = [60, 48, 5, 255]

_C_RESERVED    = [245, 194, 17, 255]
_BG_RESERVED   = [50, 42, 8, 255]

_C_ERR         = [255, 80, 80, 255]
_BG_ERR        = [50, 15, 15, 255]

_C_WHITE       = [255, 255, 255, 255]
_C_GRAY        = [150, 150, 150, 255]
_BG_GRAY       = [55, 55, 62, 255]    # StreamDeck default dark gray (solid)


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
        self._cache = {}

    def _set_bg(self, color):
        """Set background via page_color (has priority over action_color in composed)."""
        if self._cache.get("bg") == color:
            return
        try:
            self.get_state().background_manager.set_page_color(color, update=True, update_ui=False)
            self._cache["bg"] = color
        except Exception:
            pass

    def _cset_top(self, **kw):
        if self._cache.get("top") != kw:
            self.set_top_label(**kw)
            self._cache["top"] = dict(kw)

    def _cset_center(self, **kw):
        if self._cache.get("center") != kw:
            self.set_center_label(**kw)
            self._cache["center"] = dict(kw)

    def _cset_bottom(self, **kw):
        if self._cache.get("bottom") != kw:
            self.set_bottom_label(**kw)
            self._cache["bottom"] = dict(kw)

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
            self._set_bg(_BG_ERR)
            self._cset_top(text="", font_size=1)
            self._cset_center(text="ERR", font_size=18, color=_C_ERR)
            self._cset_bottom(text=self.LABEL, font_size=11, color=_C_GRAY)
            return

        active = st.get("profile", "")
        is_on = (active == self.PROFILE)
        reservation = st.get("reservation")
        has_reservation = reservation is not None

        # SWITCHING — yellow #F5C211
        if switching_to == self.PROFILE and not is_on:
            self._set_bg(_BG_YELLOW)
            self._cset_top(text="", font_size=1)
            self._cset_center(text="...", font_size=22, color=_C_YELLOW)
            self._cset_bottom(text=self.LABEL, font_size=11, color=_C_YELLOW)
            return

        if is_on:
            # ON — green #26A269
            self._set_bg(_BG_GREEN)

            gpu = st.get("gpu", {})
            used = gpu.get("memory_used_mb", 0)
            vg = f"{used / 1024:.1f}G" if used else ""

            if has_reservation and reservation.get("shots", 0) > 0:
                shots_left = reservation.get("shots_remaining", 0)
                top_text = f"{vg} [{shots_left}]"
            else:
                top_text = vg

            self._cset_top(text=top_text, font_size=10, color=_C_GREEN_LIGHT)
            self._cset_center(text="ON", font_size=22, color=_C_GREEN)
            self._cset_bottom(text=self.LABEL, font_size=11, color=_C_GREEN_LIGHT)
        else:
            # OFF — gray background always, yellow text if reserved
            self._set_bg(_BG_GRAY)
            self._cset_top(text="", font_size=1)
            if has_reservation:
                self._cset_center(text="OFF", font_size=18, color=_C_RESERVED)
                self._cset_bottom(text=self.LABEL, font_size=11, color=_C_RESERVED)
            else:
                self._cset_center(text="OFF", font_size=18, color=_C_WHITE)
                self._cset_bottom(text=self.LABEL, font_size=11, color=_C_GRAY)


GPUShotAction = GPUAction
