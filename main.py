import sys
import os

from src.backend.PluginManager.PluginBase import PluginBase
from src.backend.PluginManager.ActionHolder import ActionHolder
from src.backend.DeckManagement.InputIdentifier import Input
from src.backend.PluginManager.ActionInputSupport import ActionInputSupport

sys.path.append(os.path.dirname(__file__))

from actions.SwitchFlux1.SwitchFlux1 import SwitchFlux1
from actions.SwitchFlux2.SwitchFlux2 import SwitchFlux2
from actions.SwitchQwen.SwitchQwen import SwitchQwen
from actions.SwitchDefault.SwitchDefault import SwitchDefault

KEY_ONLY = {
    Input.Key: ActionInputSupport.SUPPORTED,
    Input.Dial: ActionInputSupport.UNSUPPORTED,
    Input.Touchscreen: ActionInputSupport.UNSUPPORTED,
}


class GPUSwitchboard(PluginBase):
    def __init__(self):
        self.PLUGIN_NAME = "GPU Switchboard"
        self.GITHUB_REPO = ""
        super().__init__()

        actions = [
            ("SwitchFlux1", SwitchFlux1, "FLUX.1 Switch"),
            ("SwitchFlux2", SwitchFlux2, "FLUX.2 Switch"),
            ("SwitchQwen", SwitchQwen, "Qwen Switch"),
            ("SwitchDefault", SwitchDefault, "Gemma4 Switch"),
        ]

        for suffix, action_cls, name in actions:
            holder = ActionHolder(
                plugin_base=self,
                action_base=action_cls,
                action_id_suffix=suffix,
                action_name=name,
                action_support=KEY_ONLY,
            )
            self.add_action_holder(holder)

        self.register(
            plugin_name="GPU Switchboard",
            github_repo="https://github.com/pereyra-carlos/gpu-switchboard-streamdeck",
            plugin_version="1.1.0",
            app_version="1.0.0-alpha",
        )
