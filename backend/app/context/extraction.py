"""Small deterministic memory safety net for weak structured Router output."""

import re
from collections.abc import Iterable, Sequence

from app.context.domain_rules import (
    PROJECTILE_LABEL,
    PROJECTILE_TOPIC,
    projectile_changes,
    projectile_pack_active,
)
from app.context.schemas import MemoryChange, MemoryUpdate
from app.context.text import user_statements

_GRAVITY_BEFORE_VALUE = re.compile(
    r"(?:gravity|gravitational acceleration)(?:\s+constant)?\s*"
    r"(?:as|=|of|to|from|is)?\s*"
    r"(?P<value>\d+(?:\.\d+)?)"
)
_GRAVITY_AFTER_VALUE = re.compile(
    r"(?:use|using|set(?:ting)?(?:\s+gravity)?\s+to)\s+"
    r"(?P<value>\d+(?:\.\d+)?)\s*(?:m/s(?:\^?2|²))?\s*(?:as\s+)?gravity"
)
_CODENAME = re.compile(
    r"\b(?:project\s+)?codename\s*(?:is|=|:)?\s*(?P<value>[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)"
)
_BUDGET = re.compile(
    r"\b(?P<project>project\s+)?budget\s*(?:is(?:\s+now)?|=|:|of|to)\s*"
    r"(?P<value>(?:₹|\$|€|£|rs\.?|inr|usd|eur|gbp)\s*[\d,]+(?:\.\d+)?(?:\s*(?:k|lakhs?|crores?|"
    r"million)\b)?)",
    re.IGNORECASE,
)
# Only names of real databases: "my database is not connecting" is a problem, not a decision.
_DATABASE_NAME = (
    r"(?:mongodb|postgresql|postgres|mysql|sqlite|mariadb|redis|dynamodb|cassandra|firestore|"
    r"firebase|supabase|neo4j|duckdb|couchdb|cockroachdb|clickhouse|elasticsearch|bigquery|"
    r"snowflake|oracle|sql\s+server)"
)
_DATABASE = re.compile(
    r"\bdatabase\s*(?:is(?:\s+now)?|=|:|will\s+(?:be|use)|to|should\s+be|must\s+be)\s*"
    rf"(?P<value>{_DATABASE_NAME})\b",
    re.IGNORECASE,
)
_DATABASE_REPLACEMENT = re.compile(
    r"\b(?:(?:replace|change|swap)\s+(?:the\s+)?[A-Za-z][\w.-]*(?:\s+database)?\s+(?:with|to|for)|"
    r"(?:switch|move|migrate)\s+(?:the\s+database\s+)?(?:from\s+[A-Za-z][\w.-]*\s+)?to)\s+"
    rf"(?P<new>{_DATABASE_NAME})\b",
    re.IGNORECASE,
)
_MONTH = (
    r"(?:january|february|march|april|(?-i:May)|june|july|august|september|october|november|"
    r"december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b"
)
_WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_DATE = (
    rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:,?\s+\d{{4}}\b)?"
    rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s+\d{{4}}\b)?"
    rf"|(?:(?:the\s+)?(?:end|middle|start)\s+of\s+)?{_MONTH}(?:\s+\d{{4}}\b)?"
    r"|\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?"
    rf"|(?:next|this|coming)\s+(?:week|month|quarter|year|{_WEEKDAY})"
    r"|(?:the\s+)?end\s+of\s+(?:the\s+|this\s+|next\s+)?(?:week|month|quarter|year)"
    rf"|in\s+\d+\s+(?:days|weeks|months)|q[1-4](?:\s+\d{{4}})?\b|tomorrow|{_WEEKDAY})"
)
_DEADLINE = re.compile(
    r"\b(?:deadline|launch\s+date|release\s+date|due\s+date)\s*"
    r"(?:is(?:\s+now)?|=|:|on|to|will\s+be|(?:has\s+)?(?:moved|changed)\s+to|"
    r"(?:was|is|has\s+been)\s+(?:moved|changed|extended|set)\s+to)\s*(?:on\s+)?"
    rf"(?P<value>{_DATE})",
    re.IGNORECASE,
)
# "Our goal is to launch the beta by 15 February", "the app now goes live on 1 March".
_LAUNCH = re.compile(
    r"\b(?:we|i|our|my|the\s+(?:new\s+|first\s+)?(?:app|application|beta|mvp|version|product|"
    r"project|site|website|game|tool|service|platform|store|shop|launch|release))\b"
    r"(?:(?!\b(?:not|never)\b|n['’]t\b)[^.!?\n]){0,60}?"
    r"\b(?:launch(?:es)?|releases?|ships?|go(?:es)?\s+live)\b"
    r"(?:(?!\b(?:not|never)\b|n['’]t\b)[^.!?\n]){0,40}?"
    rf"\b(?:(?:on|by|in|at|to|before)\s+)?(?P<value>{_DATE})",
    re.IGNORECASE,
)
_CONCURRENCY = re.compile(
    r"\b(?:concurrency|concurrent\s+users)\s*(?:is|=|:|of|set\s+to)?\s*"
    r"(?P<value>\d[\d,]*)",
    re.IGNORECASE,
)
_CONCURRENT_USERS_BEFORE_LABEL = re.compile(
    r"\b(?P<value>\d[\d,]*)\s+concurrent\s+users\b", re.IGNORECASE
)
_PLATFORM = r"(?:android|ios|iphone|ipad|web|windows|macos|mac|linux|desktop|mobile)"
_PLATFORMS = re.compile(
    r"\bplatforms?\s*(?:are|is|=|:|to|include|will\s+be)\s*(?:only\s+)?"
    rf"(?P<value>{_PLATFORM}(?:\s*(?:,|and|&|\+|/|,\s*and)\s*{_PLATFORM})*(?:\s+only)?)\b",
    re.IGNORECASE,
)
_LANGUAGES = {
    "python": "Python",
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "c++": "C++",
    "c#": "C#",
    "golang": "Go",
    "go": "Go",
    "rust": "Rust",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "php": "PHP",
    "ruby": "Ruby",
    "dart": "Dart",
}
_LANGUAGE_NAME = (
    r"(?P<name>python|javascript|typescript|java|c\+\+|c#|golang|go|rust|kotlin|swift|php|ruby|"
    r"dart)(?:\s*(?P<version>\d+(?:\.\d+)*))?(?![\w+#'’])"
)
# A choice for the project. "Write merge sort in Python" is a one-off request and stores nothing.
_LANGUAGE_CHOICE = re.compile(
    r"\bimplement(?:ation)?\s+(?:the|our|my|everything|it|this|that|all)\b[^.!?]*?\bin\s+"
    rf"{_LANGUAGE_NAME}"
    rf"|\b(?:use|using|choose|chose|picked|pick|go\s+with|"
    rf"going\s+with|switch\s+to|switched\s+to|stick\s+with|stay\s+with)\s+"
    rf"{_LANGUAGE_NAME.replace('name', 'name2').replace('version', 'version2')}"
    r"(?=\s*(?:$|[.,;!]|as\b|instead\b|rather\b|from\s+now\b|for\s+(?:the|this|our|my|all)\s+"
    r"(?:whole\s+|entire\s+)?(?:project|app|application|code|implementation|program|tool)\b))"
    r"|\blanguage\s+(?:is|=|:|will\s+be|to)\s+(?:now\s+)?"
    rf"{_LANGUAGE_NAME.replace('name', 'name3').replace('version', 'version3')}",
    re.IGNORECASE,
)
_NEGATED = re.compile(r"(?:\bnot|n['’]t|\bnever|\bavoid|\bstop|\bno longer)\b[^.!?,;]{0,20}$", re.I)
_STATED_GOAL = re.compile(
    r"\b(?:our|my|the)\s+(?:(?:current|main|next|project)\s+)?goal\s+(?:now\s+)?is\s+(?:now\s+)?"
    r"(?:to\s+)?(?P<goal>[^.!?\n]{4,200})",
    re.IGNORECASE,
)


_PROJECT_KINDS = (
    "calculator", "app", "application", "tool", "library", "script", "program", "api", "service",
    "website", "site", "game", "bot", "simulator", "tracker", "dashboard", "platform", "system",
    "plugin", "extension", "tutor", "planner", "converter", "generator",
)
_TOPIC_PATTERN = re.compile(
    r"\b(?:building|build|implementing|implement|creating|create|developing|develop|writing|"
    r"write|making|make|designing|design)\s+(?:an?|the|my|our)\s+"
    r"(?P<name>[a-z][a-z0-9]*(?:[ -][a-z0-9]+){0,3}?)\s+"
    rf"(?P<kind>{'|'.join(_PROJECT_KINDS)})\b",
    re.IGNORECASE,
)


def infer_project_topic(message: str) -> str | None:
    """Name the project a user says they are building, e.g. "a weather app" -> "Weather App"."""
    match = _TOPIC_PATTERN.search(message)
    if not match:
        return None
    words = re.split(r"[ -]+", f"{match.group('name')} {match.group('kind')}")
    return " ".join(word.capitalize() for word in words if word)


def project_label(topic: str | None) -> str:
    """Goal-sentence wording for a topic: "Projectile Motion Calculator" -> "projectile-motion
    calculator"; an unknown topic falls back to "current project"."""
    if not topic or not topic.strip():
        return "current project"
    words = topic.lower().split()
    if len(words) > 1 and words[-1] in _PROJECT_KINDS:
        return f"{'-'.join(words[:-1])} {words[-1]}"
    return f"{'-'.join(words)} project"


def extract_durable_memory(
    message: str,
    *,
    current_topic: str | None = None,
    known_topics: Sequence[str] = (),
) -> MemoryUpdate:
    """Extract only high-confidence, user-stated project state.

    The Router remains the primary extractor. This narrow fallback keeps durable
    state usable when the required small Router returns a valid but empty JSON
    object. It intentionally ignores generic coding/conversation requests. Domain-specific
    rules live in optional packs (``domain_rules``) that only run for a matching topic.
    """

    stated = user_statements(message)
    lowered = stated.lower()
    changes: list[MemoryChange] = []
    current_goal: str | None = None

    changes.extend(_project_state_changes(stated))

    introduced_topic = infer_project_topic(message)
    topic = introduced_topic or current_topic
    if introduced_topic:
        changes.append(MemoryChange(category="topics", text=introduced_topic, action="add"))

    pack_active = projectile_pack_active(message.lower(), topic, known_topics)
    if pack_active:
        if not introduced_topic and not (topic and "projectile" in topic.lower()):
            changes.append(
                MemoryChange(category="topics", text=PROJECTILE_TOPIC, action="add")
            )
        changes.extend(projectile_changes(lowered, gravity=_gravity_value(lowered), topic=topic))

    language = _implementation_language(stated)
    if language:
        changes.append(
            MemoryChange(
                category="decisions",
                id="implementation-language",
                key="project.language",
                text=f"Use {language} as the implementation language.",
                topic=topic,
            )
        )
    if re.search(r"(?<!not )(?<!n't )\b(?:use|using|with|into)\s+functions\b", lowered) and (
        "implement" in lowered or "organi" in lowered or topic
    ):
        changes.append(
            MemoryChange(
                category="decisions",
                id="implementation-functions",
                key="project.implementation_functions",
                text="Use functions to organize the implementation.",
                topic=topic,
            )
        )

    if re.search(
        r"\b(?:all|every|results?|outputs?|answers?|values?|always)\b[^.!?]*"
        r"\b(?:two|2)\s+decimal(?:\s+places?|s)\b",
        lowered,
    ):
        changes.append(
            MemoryChange(
                category="constraints",
                id="two-decimals",
                key="formatting.decimal_places",
                text="Format results to two decimal places.",
                topic=topic,
            )
        )
    if re.search(
        r"\b(?:must|should|has to|have to|needs? to|will)\b[^.!?]*\boffline\b"
        r"|\b(?:fully|completely|100%)\s+offline\b|\boffline[- ](?:only|first)\b",
        lowered,
    ):
        changes.append(
            MemoryChange(
                category="constraints",
                id="offline",
                key="project.offline",
                text="The application must work fully offline.",
                topic=topic,
            )
        )
    if re.search(
        r"\b(?:no|without|avoid|not\s+use|don't\s+use|never\s+use)\s+(?:using\s+)?(?:any\s+)?"
        r"(?:external|third-party|online|cloud|remote)\s+apis?\b(?!\s+key)"
        r"|\b(?:must|do|should)\s+not\s+use\s+(?:any\s+)?apis?\b(?!\s+key)",
        lowered,
    ):
        changes.append(
            MemoryChange(
                category="constraints",
                id="no-external-apis",
                key="project.external_apis",
                text="Do not use external APIs.",
                topic=topic,
            )
        )
    if (
        "no third-party math librar" in lowered
        or "must not use third-party math librar" in lowered
        or "without third-party math librar" in lowered
        or (
            "third-party math librar" in lowered
            and any(marker in lowered for marker in ("not use", "do not use", "without"))
        )
    ):
        changes.append(
            MemoryChange(
                category="constraints",
                id="no-third-party-math",
                key="project.third_party_math",
                text="Do not use third-party math libraries.",
                topic=topic,
            )
        )
    if re.search(
        r"\b(?:readable|understandable|simple|easy|clear|beginner)\b[^.!?]*"
        r"\bfirst-year\s+(?:engineering|programming)\s+students?\b",
        lowered,
    ):
        changes.append(
            MemoryChange(
                category="constraints",
                id="first-year-readable",
                key="project.readability",
                text="Keep the final code understandable to a first-year engineering student.",
                topic=topic,
            )
        )

    # Goal sentences name the *project*, so prefer the stable name (announced in this message, or
    # the first remembered project topic) over the router's per-turn topic, which wobbles
    # ("unit tests for projectile motion", "language and gravity changes").
    # A plain subject such as "Python linked list" is not a project and never names a goal.
    named = topic if topic and topic.lower().split()[-1] in _PROJECT_KINDS else None
    project_topic = introduced_topic or (known_topics[0] if known_topics else None) or named
    label = project_label(project_topic)
    if pack_active:
        label = PROJECTILE_LABEL  # the domain pack knows what its project is called
    goal_explicit = True
    stated_goal = _STATED_GOAL.search(stated)
    if "unit test" in lowered and (stated_goal or "current goal" in lowered):
        current_goal = f"Add unit tests for the {label}."
    elif stated_goal:
        goal = stated_goal.group("goal").strip(" ,;:")
        current_goal = f"{goal[:1].upper()}{goal[1:]}."
    elif (project_topic or pack_active) and re.search(r"\b(?:need|add unit) tests\b", lowered):
        current_goal = f"Add unit tests for the {label}."
        goal_explicit = False
    elif re.search(
        r"\bimplement\s+(?:the|our|my|everything|it|this|that|all)\b", lowered
    ) and (project_topic or pack_active or "everything we discussed" in lowered):
        # A bare request to implement something is only a weak goal signal: it may seed a goal
        # but must never replace an explicitly stated one (see apply_memory_update).
        current_goal = f"Implement the {label}."
        goal_explicit = "everything we discussed" in lowered

    return MemoryUpdate(
        changes=changes,
        current_goal=current_goal,
        goal_explicit=goal_explicit,
        memory_worthy=bool(changes or current_goal),
    )


def historical_project_changes(messages: Iterable[str]) -> list[str]:
    """Return compact change history derived from user-visible project messages."""

    message_list = list(messages)
    languages: list[str] = []
    gravities: list[str] = []
    for message in message_list:
        stated = user_statements(message)
        language = _implementation_language(stated)
        if language and (not languages or languages[-1] != language):
            languages.append(language)
        gravity = _gravity_value(stated.lower())
        if gravity and (not gravities or gravities[-1] != gravity):
            gravities.append(gravity)

    changes: list[str] = []
    if len(languages) > 1:
        changes.append(f"Language history: {' -> '.join(languages)}.")
    if len(gravities) > 1:
        changes.append(f"Gravity history: {' -> '.join(gravities)} m/s².")
    values_by_key: dict[str, list[str]] = {}
    for message in message_list:
        for change in extract_durable_memory(message).changes:
            if not change.key or change.key in {"project.language", "physics.gravity"}:
                continue
            value = change.text.rstrip(".")
            values = values_by_key.setdefault(change.key, [])
            if not values or values[-1] != value:
                values.append(value)
    for key, values in values_by_key.items():
        if len(values) > 1:
            changes.append(f"{key} history: {' -> '.join(values)}.")
    return changes


def _project_state_changes(message: str) -> list[MemoryChange]:
    """Extract explicit, high-confidence project state without guessing prose."""

    changes: list[MemoryChange] = []
    codename = _CODENAME.search(message)
    if codename:
        value = codename.group("value").strip(" .,!?")
        changes.append(
            MemoryChange(
                category="facts",
                key="project.codename",
                id="project-codename",
                text=f"Project codename = {value}.",
            )
        )

    budget = _BUDGET.search(message)
    if budget:
        value = re.sub(r"(?<=\D)\s+(?=\d)", "", budget.group("value")).strip(".,")
        changes.append(
            MemoryChange(
                category="facts",
                key="project.total_budget",
                id="project-total-budget",
                text=f"{'Project budget' if budget.group('project') else 'Budget'} = {value}.",
            )
        )

    database = _DATABASE.search(message)
    if database:
        changes.append(
            MemoryChange(
                category="decisions",
                key="project.database",
                id="project-database",
                text=f"Database = {database.group('value')}.",
            )
        )
    replacement = _DATABASE_REPLACEMENT.search(message)
    if replacement:
        changes.append(
            MemoryChange(
                category="decisions",
                key="project.database",
                id="project-database",
                action="update",
                text=f"Database = {replacement.group('new')}.",
            )
        )

    deadline = _DEADLINE.search(message) or _LAUNCH.search(message)
    if deadline:
        changes.append(
            MemoryChange(
                category="facts",
                key="project.deadline",
                id="project-deadline",
                text=f"Project deadline = {deadline.group('value').strip()}.",
            )
        )

    concurrency = _CONCURRENCY.search(message) or _CONCURRENT_USERS_BEFORE_LABEL.search(
        message
    )
    if concurrency:
        value = concurrency.group("value").replace(",", "")
        changes.append(
            MemoryChange(
                category="facts",
                key="project.concurrent_users",
                id="project-concurrent-users",
                text=f"Concurrent users = {value}.",
            )
        )

    platforms = _PLATFORMS.search(message)
    if platforms:
        changes.append(
            MemoryChange(
                category="facts",
                key="project.platforms",
                id="project-platforms",
                text=f"Platforms = {platforms.group('value').strip()}.",
            )
        )
    elif re.search(r"\bandroid\s+only\b", message, re.IGNORECASE):
        changes.append(
            MemoryChange(
                category="facts",
                key="project.platforms",
                id="project-platforms",
                text="Platforms = Android only.",
            )
        )
    return changes


def _gravity_value(message: str) -> str | None:
    match = _GRAVITY_BEFORE_VALUE.search(message) or _GRAVITY_AFTER_VALUE.search(message)
    return match.group("value") if match else None


def _implementation_language(message: str) -> str | None:
    """The language the user chose for the project; the last choice in the message wins."""
    choice: str | None = None
    for match in _LANGUAGE_CHOICE.finditer(message):
        if _NEGATED.search(message[: match.start()]):
            continue
        groups = match.groupdict()
        name = groups["name"] or groups["name2"] or groups["name3"]
        version = groups["version"] or groups["version2"] or groups["version3"]
        choice = _LANGUAGES[name.lower()] + (f" {version}" if version else "")
    return choice
