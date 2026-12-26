"""Optional domain rule packs for the deterministic memory safety net.

A pack encodes domain-specific facts and constraints (for example the physics rules of a
projectile-motion calculator). Packs are only consulted when the session's topic belongs to the
domain, so their rules can never leak into unrelated conversations. The generic project-state
extraction lives in ``extraction.py``.
"""

import re
from collections.abc import Sequence

from app.context.schemas import MemoryChange

PROJECTILE_TOPIC = "Projectile Motion Calculator"
PROJECTILE_LABEL = "projectile-motion calculator"  # wording used inside goal sentences


def projectile_pack_active(
    lowered_message: str, topic: str | None, known_topics: Sequence[str] = ()
) -> bool:
    """True when the session is about a projectile-motion calculator.

    The router's per-turn topic wobbles ("gravity constant", "unit testing"), so activation is
    sticky: any remembered session topic, not only this turn's, keeps the pack on.
    """
    if any("projectile" in candidate.lower() for candidate in (topic, *known_topics) if candidate):
        return True
    return "projectile" in lowered_message and (
        "calculator" in lowered_message
        or "maximum height" in lowered_message
        or "horizontal range" in lowered_message
        or "flight time" in lowered_message
    )


def projectile_changes(
    lowered: str,
    *,
    gravity: str | None,
    topic: str | None,
) -> list[MemoryChange]:
    """Domain facts, constraints, and test tasks for a projectile-motion calculator."""
    topic_name = topic or PROJECTILE_TOPIC
    changes: list[MemoryChange] = []
    if gravity:
        changes.append(
            MemoryChange(
                category="facts",
                id="projectile-gravity",
                key="physics.gravity",
                text=f"Gravity = {gravity} m/s².",
                topic=topic_name,
            )
        )
    if "initial velocity" in lowered and "launch angle" in lowered:
        changes.append(
            MemoryChange(
                category="facts",
                id="projectile-inputs",
                key="physics.projectile_inputs",
                text="Inputs: initial velocity and launch angle.",
                topic=topic_name,
            )
        )
    if all(term in lowered for term in ("maximum height", "horizontal range", "flight time")):
        changes.append(
            MemoryChange(
                category="facts",
                id="projectile-outputs",
                key="physics.projectile_outputs",
                text="Outputs: maximum height, horizontal range, and total flight time.",
                topic=topic_name,
            )
        )
    if re.search(r"velocity\s+(?:is|must be)\s+positive", lowered):
        changes.append(
            MemoryChange(
                category="constraints",
                id="velocity-positive",
                key="physics.velocity_positive",
                text="Initial velocity must be positive.",
                topic=topic_name,
            )
        )
    if re.search(
        r"angle\s+(?:is|must be)\s+(?:between|in the range of)\s+0\s*(?:and|to|-)\s*90",
        lowered,
    ) or re.search(r"angle[^.\n]{0,80}\b0\s*(?:to|-)\s*90\b", lowered):
        changes.append(
            MemoryChange(
                category="constraints",
                id="angle-range",
                key="physics.angle_range",
                text="Launch angle must be between 0 and 90 degrees.",
                topic=topic_name,
            )
        )

    test_text = lowered.replace("°", " degrees").replace("-", " ")
    if "unit test" in test_text and ("tests for" in test_text or "test " in test_text):
        candidates = (
            (
                "zero-degree",
                "Test a 0-degree input.",
                bool(re.search(r"\b0\s*degrees?\b", test_text)),
            ),
            (
                "45-degree",
                "Test a 45-degree input.",
                bool(re.search(r"\b45\s*degrees?\b", test_text)),
            ),
            ("negative-velocity", "Reject negative velocity.", "negative velocity" in test_text),
            (
                "angle-over-90",
                "Reject an angle above 90 degrees.",
                "above 90" in test_text or ">90" in test_text,
            ),
            ("normal-case", "Test 30 m/s at 40 degrees.", "30 m/s" in test_text),
        )
        for task_id, text, present in candidates:
            if present:
                changes.append(
                    MemoryChange(
                        category="open_tasks",
                        id=task_id,
                        key=f"project.task.{task_id}",
                        text=text,
                        topic=topic_name,
                    )
                )
    return changes
