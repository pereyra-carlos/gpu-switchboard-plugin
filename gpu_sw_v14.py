"""GPU Switchboard v14 — full PIL rendering, bypass set_background_color entirely."""

import json
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image as PILImage, ImageDraw, ImageFont

from src.backend.PluginManager.ActionBase import ActionBase
from loguru import logger as log

log.info("=== GPU SWITCHBOARD V14 LOADED ===")

_STATUS_JSON = Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/status.json"
_POLL_SCRIPT = str(Path.home() / "Trabajo/IA/claude/labs/gpu-switchboard/poll_status.py")
_HOST_CWD = str(Path.home())
_CACHE_TTL = 2
_POLL_INTERVAL = 3
_KEY_SIZE = 72

# Background colors (RGB tuples)
_BG_GREEN   = (20, 80, 52)       # ON — dark #26A269
_BG_YELLOW  = (60, 48, 5)        # switching
_BG_RESERVED = (50, 42, 8)       # OFF with reservation
_BG_GRAY    = (44, 44, 48)       # OFF default (matches StreamDeck dark)
_BG_ERR     = (50, 15, 15)       # error

# Text colors (RGB tuples)
_TC_GREEN      = (38, 162, 105)  # #26A269 — ON center
_TC_GREEN_L    = (180, 230, 200) # ON top/bottom
_TC_YELLOW     = (245, 194, 17)  # #F5C211
_TC_WHITE      = (255, 255, 255)
_TC_GRAY       = (150, 150, 150)
_TC_ERR        = (255, 80, 80)

# Try to load a font, fall back to default
_FONT_SM = None
_FONT_MD = None
_FONT_LG = None
try:
    _FONT_SM = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 10)
    _FONT_MD = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    _FONT_LG = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
except Exception:
    try:
        _FONT_SM = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 10)
        _FONT_MD = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 14)
        _FONT_LG = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 22)
    except Exception:
        _FONT_SM = ImageFont.load_default()
        _FONT_MD = ImageFont.load_default()
        _FONT_LG = ImageFont.load_default()


def _render_key(bg_color, center_text, center_color, bottom_text, bottom_color,
                top_text="", top_color=_TC_GRAY):
    """Render a complete key image with PIL."""
    img = PILImage.new("RGB", (_KEY_SIZE, _KEY_SIZE), bg_color)
    draw = ImageDraw.Draw(img)

    # Top label
    if top_text:
        bbox = draw.textbbox((0, 0), top_text, font=_FONT_SM)
        tw = bbox[2] - bbox[0]
        draw.text(((_KEY_SIZE - tw) // 2, 4), top_text, fill=top_color, font=_FONT_SM)

    # Center label
    bbox = draw.textbbox((0, 0), center_text, font=_FONT_LG)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(((_KEY_SIZE - tw) // 2, (_KEY_SIZE - th) // 2 - 2), center_text,
              fill=center_color, font=_FONT_LG)

    # Bottom label
    bbox = draw.textbbox((0, 0), bottom_text, font=_FONT_MD)
    tw = bbox[2] - bbox[0]
    draw.text(((_KEY_SIZE - tw) // 2, _KEY_SIZE - 18), bottom_text,
              fill=bottom_color, font=_FONT_MD)

    return img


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
        self._prev_render_key = None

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
        except Exception as e:
            log.warning(f"GPU render err: {e}")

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

        # Build render params based on state
        if st is None:
            render_key = ("error",)
            img = _render_key(_BG_ERR, "ERR", _TC_ERR, self.LABEL, _TC_GRAY)

        elif switching_to == self.PROFILE and st.get("profile") != self.PROFILE:
            render_key = ("switching",)
            img = _render_key(_BG_YELLOW, "...", _TC_YELLOW, self.LABEL, _TC_YELLOW)

        elif st.get("profile") == self.PROFILE:
            gpu = st.get("gpu", {})
            used = gpu.get("memory_used_mb", 0)
            vg = f"{used / 1024:.1f}G" if used else ""
            reservation = st.get("reservation")
            if reservation and reservation.get("shots", 0) > 0:
                shots_left = reservation.get("shots_remaining", 0)
                top_text = f"{vg} [{shots_left}]"
            else:
                top_text = vg
            render_key = ("on", top_text)
            img = _render_key(_BG_GREEN, "ON", _TC_GREEN, self.LABEL, _TC_GREEN_L,
                              top_text=top_text, top_color=_TC_GREEN_L)

        elif st.get("reservation") is not None:
            render_key = ("reserved",)
            img = _render_key(_BG_RESERVED, "OFF", _TC_YELLOW, self.LABEL, _TC_YELLOW)

        else:
            render_key = ("off",)
            img = _render_key(_BG_GRAY, "OFF", _TC_WHITE, self.LABEL, _TC_GRAY)

        # Only update if visual changed
        if render_key != self._prev_render_key:
            self._prev_render_key = render_key
            self.set_media(image=img, size=1.0)


GPUShotAction = GPUAction
