import sys, os
sys.path.append(os.path.join(os.path.dirname(__file__), "..", ".."))
from gpu_sw_v16 import GPUAction


class SwitchFlux2(GPUAction):
    PROFILE = "flux2"
    LABEL = "FLUX.2"
