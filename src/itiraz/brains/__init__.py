"""The replaceable language part: understanding the customer and phrasing policy answers."""

from ..config import Settings
from .base import Brain
from .offline import OfflineBrain


def build_brain(settings: Settings) -> Brain:
    if settings.llm_provider == "offline":
        return OfflineBrain()
    from .llm import LLMBrain, ResilientBrain, build_chat_model

    return ResilientBrain(LLMBrain(build_chat_model(settings)), OfflineBrain(), timeout_s=settings.llm_timeout_s)
