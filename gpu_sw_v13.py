"""GPU Switchboard v13 — track state changes, only repaint bg on transition."""

import json
import subprocess
import threading
import time
from pathlib import Path

from src.backend.PluginManager.ActionBase import ActionBase
from loguru import logger as log

log.info("=== GPU SWITCHBOARD V13 LOADED ===")

_STATUS_JSON = Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/status.json"
_POLL_SCRIPT = str(Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/poll_status.py")
_HOST_CWD = str(Path.home())
_CACHE_TTL = 2
_POLL_INTERVAL = 3

# Colors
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
_BG_GRAY       = [0, 0, 0, 0]         # transparent = default dark gray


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
        self._prev_visual_state = None  # track to detect transitions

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

        # Determine current visual state
        if st is None:
            vs = "error"
        elif switching_to == self.PROFILE:
            vs = "switching"
        elif st.get("profile") == self.PROFILE:
            vs = "on"
        elif st.get("reservation") is not None:
            vs = "reserved"
        else:
            vs = "off"

        # Only repaint background on state change (avoids flicker)
        state_changed = (vs != self._prev_visual_state)
        self._prev_visual_state = vs

        if vs == "error":
            if state_changed:
                self.set_background_color(color=_BG_ERR)
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="ERR", font_size=18, color=_C_ERR)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_C_GRAY)
            return

        if vs == "switching":
            if state_changed:
                self.set_background_color(color=_BG_YELLOW)
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="...", font_size=22, color=_C_YELLOW)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_C_YELLOW)
            return

        if vs == "on":
            if state_changed:
                self.set_background_color(color=_BG_GREEN)

            gpu = st.get("gpu", {})
            used = gpu.get("memory_used_mb", 0)
            vg = f"{used / 1024:.1f}G" if used else ""

            reservation = st.get("reservation")
            if reservation and reservation.get("shots", 0) > 0:
                shots_left = reservation.get("shots_remaining", 0)
                top_text = f"{vg} [{shots_left}]"
            else:
                top_text = vg

            self.set_top_label(text=top_text, font_size=10, color=_C_GREEN_LIGHT)
            self.set_center_label(text="ON", font_size=22, color=_C_GREEN)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_C_GREEN_LIGHT)

        elif vs == "reserved":
            if state_changed:
                self.set_background_color(color=_BG_RESERVED)
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="OFF", font_size=18, color=_C_RESERVED)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_C_RESERVED)

        else:  # off
            if state_changed:
                self.set_background_color(color=_BG_GRAY)
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="OFF", font_size=18, color=_C_WHITE)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=_C_GRAY)


GPUShotAction = GPUAction
