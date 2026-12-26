from app.context.schemas import SessionContextState

TOPIC_SYSTEM_PROMPT = """Name the subject of the user's message in two to four words, \
like a folder label.

Examples:
How do I ask my boss for a day off? -> Asking for leave
Why does my for loop never end in Python? -> Python infinite loop
What is 12% of 350? -> Percentages
Plan a birthday party for ten kids -> Birthday party planning

Reply with JSON only: {"topic":"..."}"""

TOPIC_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"topic": {"type": "string", "maxLength": 60}},
    "required": ["topic"],
}

# One sentence per call. Measured with qwen3:0.6b on 15 sentences worth remembering: sorting single
# sentences kept all 15, while asking for a list of notes from the whole message kept 6.
MEMORY_KIND_SYSTEM_PROMPT = """Sort one sentence that a user wrote to an assistant. \
Is it worth remembering in later chats?

fact: something about the user, their family, work, or project
decision: a choice they made
rule: something the result must or must not do
preference: how they like things
task: something they still have to do
none: small talk, feedback, a passing problem, a maths exercise, or anything only useful right now

Examples:
I'm a nurse and I work night shifts. -> fact
thanks, that helped -> none
We picked Vue for the website. -> decision
My printer is not working. -> none
The page must load in one second. -> rule
A train travels 80 km in 2 hours. -> none
I like short answers. -> preference
I still have to finish chapter 3. -> task
It shows an error on line 9. -> none
Our shop has two employees. -> fact
My daughter is 9. -> fact
Keep every answer under 100 words. -> preference
My flight is on 3 June. -> fact
The code still does not run. -> none

Reply with JSON only: {"kind":"fact|decision|rule|preference|task|none"}"""

MEMORY_KIND_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "kind": {
            "type": "string",
            "enum": ["fact", "decision", "rule", "preference", "task", "none"],
        }
    },
    "required": ["kind"],
}

SUMMARY_UPDATE_SYSTEM_PROMPT = """You are the CodeMesh session summarizer.
Return JSON only with a compact summary. Preserve important goals, decisions, constraints,
technology choices, topic progression, and outcomes. Do not write a transcript or hidden reasoning.
The supplied messages are only the newly unsummarized range; extend the existing summary
incrementally.
"""


def summary_update_prompt(
    state: SessionContextState, messages: list[str], through_message_id: int
) -> str:
    joined = "\n".join(messages)
    return (
        f"SUMMARY THROUGH MESSAGE ID: {state.summary_through_message_id or 'none'}\n"
        f"EXISTING SUMMARY:\n{state.summary or '(none)'}\n\n"
        f"NEW UNSUMMARIZED RANGE THROUGH ID {through_message_id}:\n{joined}\n\n"
        "Write one summary that keeps every fact, number, name and decision from the existing "
        "summary and adds the new range, in fewer than 350 words. "
        "Return {\"summary\":\"<the full updated summary>\"}."
    )
