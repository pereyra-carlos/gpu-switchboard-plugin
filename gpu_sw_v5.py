"""GPU Switchboard v5 — try/except on render, fire-and-forget switching."""

import json
import subprocess
import threading
import time
from pathlib import Path

from src.backend.PluginManager.ActionBase import ActionBase
from loguru import logger as log

log.info("=== GPU SWITCHBOARD V5 LOADED ===")

_STATUS_JSON = Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/status.json"
_POLL_SCRIPT = str(Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/poll_status.py")
_CACHE_TTL = 2
_POLL_INTERVAL = 3


def _host_cmd(args, timeout=15):
    try:
        subprocess.run(
            ["flatpak-spawn", "--host"] + args,
            capture_output=True, timeout=timeout,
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
                capture_output=True, timeout=300,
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
            pass  # UI not ready yet, will retry on next tick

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

        if st is None:
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="ERR", font_size=18, color=[255, 80, 80, 255])
            self.set_bottom_label(text=self.LABEL, font_size=12, color=[150, 150, 150, 255])
            self.set_background_color(color=[50, 15, 15, 255])
            return

        active = st.get("profile", "")
        is_on = (active == self.PROFILE)
        reservation = st.get("reservation")
        has_reservation = reservation is not None

        # Switching animation
        if switching_to == self.PROFILE and not is_on:
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="...", font_size=22, color=[255, 200, 50, 255])
            self.set_bottom_label(text=self.LABEL, font_size=12, color=[255, 200, 50, 255])
            self.set_background_color(color=[60, 50, 10, 255])
            return

        if is_on:
            gpu = st.get("gpu", {})
            used = gpu.get("memory_used_mb", 0)
            vg = f"{used / 1024:.1f}G" if used else ""

            if has_reservation and reservation.get("shots", 0) > 0:
                shots_left = reservation.get("shots_remaining", 0)
                top_text = f"{vg} [{shots_left}]"
            else:
                top_text = vg

            self.set_top_label(text=top_text, font_size=10, color=[180, 220, 180, 255])
            self.set_center_label(text="ON", font_size=22, color=[50, 255, 110, 255])
            self.set_bottom_label(text=self.LABEL, font_size=12, color=[180, 220, 180, 255])
            self.set_background_color(color=[12, 45, 20, 255])
        else:
            c_off = [180, 140, 60, 255] if has_reservation else [255, 255, 255, 255]
            c_lbl = [180, 140, 60, 255] if has_reservation else [255, 255, 255, 255]
            bg = [40, 35, 15, 255] if has_reservation else [55, 55, 62, 255]
            self.set_top_label(text="", font_size=1)
            self.set_center_label(text="OFF", font_size=18, color=c_off)
            self.set_bottom_label(text=self.LABEL, font_size=12, color=c_lbl)
            self.set_background_color(color=bg)


# Alias for backwards compatibility (old actions may reference this)
GPUShotAction = GPUAction
