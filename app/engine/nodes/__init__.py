"""Node registry: maps preset-JSON type strings to node classes."""

from .basic import (
    GainNode, HpfNode, LpfNode, PeakNode, BandpassNode, NoiseGateNode,
    RingModNode, BitcrushNode, DistortionNode, TremoloNode, StutterNode,
    LimiterNode,
)
from .chorus import ChorusNode
from .detune import DetuneLayerNode
from .delay import DelayNode
from .reverb import ReverbNode
from .vocoder import VocoderNode
from .whisper import WhisperizeNode
from ..spectral import SpectralNode

NODE_REGISTRY: dict[str, type] = {
    "gain": GainNode,
    "hpf": HpfNode,
    "lpf": LpfNode,
    "peak": PeakNode,
    "bandpass": BandpassNode,
    "noise_gate": NoiseGateNode,
    "spectral": SpectralNode,
    "detune_layer": DetuneLayerNode,
    "ring_mod": RingModNode,
    "bitcrush": BitcrushNode,
    "distortion": DistortionNode,
    "chorus": ChorusNode,
    "tremolo": TremoloNode,
    "vocoder": VocoderNode,
    "whisperize": WhisperizeNode,
    "reverb": ReverbNode,
    "delay": DelayNode,
    "stutter": StutterNode,
    "limiter": LimiterNode,
}
