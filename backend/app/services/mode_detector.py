from dataclasses import dataclass
from typing import Protocol

from app.services.task_classifier import classify_task


@dataclass(frozen=True)
class ResolvedMode:
    """Normalized optimization mode and backend routing type.

    Attributes:
        mode: Canonical optimization mode used for prompt template selection.
        task_type: Internal task type used by model routing and future template
        enhancement. It is not required to match a frontend option.
    """

    mode: str
    task_type: str


class IModeDetector(Protocol):
    def detect(self, raw_prompt: str, requested_mode: str) -> ResolvedMode:
        """Resolve frontend input into backend routing metadata.

        Args:
            raw_prompt: Original user text, available for lightweight internal
            detection when the selected mode is ``auto``.
            requested_mode: Mode value sent by the frontend.

        Returns:
            ResolvedMode: Canonical mode and internal task type.
        """


class ManualModeDetector:
    """Resolve optimization modes without introducing complex classification.

    Args:
        raw_prompt: Passed to ``detect`` for lightweight keyword-based internal
        task type detection.
        requested_mode: Frontend-selected optimization mode.

    Returns:
        ResolvedMode: Normalized mode plus internal task type.

    Notes:
        Frontend choices stay focused on optimization style. Engineering and
        document task labels remain internal so they can enhance prompts later
        without increasing user selection cost.
    """

    MODE_ALIASES = {
        "concise": "basic",
        "structured": "professional",
        "codex": "professional",
        "document": "professional",
    }
    LEGACY_TASK_TYPE_BY_MODE = {
        "codex": "engineering_task",
        "document": "document_task",
    }

    def detect(self, raw_prompt: str, requested_mode: str) -> ResolvedMode:
        """Normalize a selected mode and preserve internal task signals.

        Args:
            raw_prompt: User's original requirement text.
            requested_mode: Raw mode value from the request body.

        Returns:
            ResolvedMode: Canonical mode and task type for downstream template
            selection and model routing.
        """
        raw_mode = (requested_mode or "auto").strip().lower() or "auto"
        mode = self.MODE_ALIASES.get(raw_mode, raw_mode)
        task_type = self.LEGACY_TASK_TYPE_BY_MODE.get(raw_mode)

        if task_type is None:
            # 前端 mode 只决定优化方式；任务类型始终从原始输入识别，用于可选模板增强。
            task_type = classify_task(raw_prompt, "auto")

        return ResolvedMode(mode=mode, task_type=task_type)
