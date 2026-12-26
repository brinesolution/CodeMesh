"""The words of a request may support the router, but must not overrule a correct answer."""

import json

import pytest

from app.config import Settings
from app.models.gateway import GenerationResult, RuntimeHealth
from app.models.registry import build_model_registry
from app.routing.prompt import ROUTE_SCHEMA, ROUTER_SYSTEM_PROMPT
from app.routing.rules import rule_route, strong_evidence
from app.routing.schema import ExpertRoute
from app.routing.service import RouterService

# Everyday requests on purpose full of words that also belong to another specialist.
PROMPTS = {
    "conversation": [
        "What is the dress code for a wedding?",
        "How do I solve a conflict with my roommate?",
        "Recommend a light novel to read",
        "What is the best energy drink for studying?",
        "Give me speed dating tips",
        "Tell me about Java island in Indonesia",
        "How can I deal with peer pressure?",
        "Write a poem about gravity and love",
        "What does the building code say about stairs?",
        "Explain the legal concept of force majeure",
        "Suggest a name for my python (the pet)",
        "How do I calm down my baby?",
        "What is the plot of Hamlet?",
        "Give tips for public speaking",
        "What are the roots of the civil rights movement?",
        "Why are gas prices rising?",
        "Is mass held on Sundays at this church?",
        "Create a class schedule for my week",
        "Write a test invitation email for my party",
        "Who won the 2011 cricket world cup?",
        "Suggest a movie for tonight",
        "What should I use as a target audience for my blog?",
        "Write a script for a school play about honesty",
        "How do I react when someone criticises me?",
        "Which platform is better for selling handmade jewellery?",
        "Write a two-minute speech for my best friend's farewell",
        "What was the reaction of the public to the new tax?",
        "Help me write a class reunion invitation",
        "Hi there!",
        "Thanks, that helped a lot",
        "How do I go to class on time?",
        "I need to know how to react to criticism",
        "Show me how to react when a friend cries",
        "Help me select a gift from a shop where they wrap it",
        "What is the best area to stay in Rome for 3 days?",
        "What is the average price of a 2 bedroom flat in Pune?",
        "Find a hotel in the area for 2 people",
        "Which foods are rich in vitamin C?",
        "Estimate the budget for 20 wedding guests",
        "Help me solve 3 problems in my marriage",
        "Give me a code of conduct for a book club",
        "Write a program for the school annual day",
        "Create a test for my English class",
        "Is there a fix for a broken heart?",
        "Write a letter to my class teacher",
        "What is the old city of Delhi famous for?",
        "Write a swift reply declining the invitation",
        "I want to build better habits in 30 days",
        "Design a library card",
        "We are open 24/7, make this sound friendlier",
        "Give me a method to fall asleep in 10 minutes",
        "Add a joke about bugs in my garden",
    ],
    "stem": [
        "Why is the sky blue?",
        "How do vaccines create immunity?",
        "What is 15% of 240?",
        "Why do stars twinkle?",
        "How does DNA replicate?",
        "Find x if 3x + 5 = 20",
        "Differentiate cos(x) * x",
        "What is the class of enzymes that breaks down protein? Describe their function",
        "How long does light take to reach us from the Sun?",
        "A shirt costs 800 rupees after a 20% discount. What was the original price?",
        "What is the pH of lemon juice?",
        "How do I find the area of a triangle with sides 5, 6 and 7?",
        "Why do we feel weightless in orbit?",
        "What is the function of the liver?",
        "Convert 5 miles to kilometres",
        "Let x = 5. What is x^2 + 3?",
        "The current is 2 A and the resistance is 5 ohms. Find the voltage.",
        "What is the current value through a 5 ohm resistor with 10 V?",
        "The system must be in equilibrium. Calculate the force for 5 kg.",
        "What is the previous value in the Fibonacci sequence before 34?",
        "What is 12 * 14?",
        "Calculate 45 + 67",
        "How fast does sound travel in water?",
        "Explain the old quantum theory",
        "A => B and B => C. Is A => C valid logic?",
    ],
    "coding": [
        "How do I center text inside a button in CSS?",
        "Fix this: IndexError list index out of range",
        "What does git rebase do?",
        "Write a regex to match emails",
        "Reverse a linked list in Rust",
        "How do I calculate the mass of a list in pandas?",
        "Explain async await",
        "Convert this for loop to a map",
        "What is a primary key?",
        "How do I install a package with pip?",
        "def add(a, b): return a - b   why is the answer wrong",
        "What is the difference between TCP and UDP?",
        "Write a SQL query to calculate average pressure per sensor",
        "Why is my React component rendering twice?",
        "How do I exit vim?",
        "My app is crashing when I click the button",
        "My project is failing to build",
        "Use sqlite to build a todo app",
        "The app must use React. Create the login page.",
        "Replace MongoDB with PostgreSQL in this docker compose file",
        "What is the current version of Python?",
        "The system should cache users. Implement it in Java.",
        "let total = 0; total += 1; why is it undefined",
        "Why does select * from users where id = 1 return nothing",
        "TypeError: x is not a function",
        "How do I sort a list in Go?",
        "Show me a C program that prints hello",
        "Convert this to TypeScript",
    ],
}
CASES = [(prompt, expert) for expert, prompts in PROMPTS.items() for prompt in prompts]


class ScriptedRouter:
    def __init__(self, expert: str, confidence: float) -> None:
        self.reply = json.dumps({"expert": expert, "confidence": confidence, "reason": "r"})
        self.structured: object = None

    async def generate(self, *, model, messages, structured=False):
        self.structured = structured
        return GenerationResult(self.reply, model)

    async def health(self):
        return RuntimeHealth(True)


def service(expert: str, confidence: float) -> RouterService:
    settings = Settings(_env_file=None)
    return RouterService(
        ScriptedRouter(expert, confidence), build_model_registry(settings)["router"], settings
    )


@pytest.mark.parametrize(("prompt", "expert"), CASES)
async def test_a_correct_confident_router_is_never_overruled(prompt: str, expert: str) -> None:
    result = await service(expert, 0.95).route(prompt)

    assert result.expert.value == expert
    assert result.routing_fallback is False


@pytest.mark.parametrize(
    ("prompt", "expert"),
    [
        ("def add(a, b): return a - b   why is the answer wrong", "coding"),
        ("TypeError: x is not a function", "coding"),
        ("Write a Java method to reverse a string", "coding"),
        ("How do I sort a list in Go?", "coding"),
        ("Solve 4x - 9 = 11", "stem"),
        ("What is 12 * 14?", "stem"),
        ("The current is 2 A and the resistance is 5 ohms. Find the voltage.", "stem"),
        ("The project budget is 84,000", "conversation"),
        ("Replace MongoDB with PostgreSQL.", "conversation"),
    ],
)
async def test_clear_evidence_still_corrects_a_wrong_router(prompt: str, expert: str) -> None:
    wrong = "coding" if expert != "coding" else "conversation"

    result = await service(wrong, 0.95).route(prompt)

    assert result.expert.value == expert
    assert result.routing_fallback is True


@pytest.mark.parametrize(
    "word",
    ["code", "class", "function", "pressure", "energy", "light", "java", "python", "roots", "test"],
)
def test_one_ambiguous_word_is_never_strong_evidence(word: str) -> None:
    assert strong_evidence(f"Tell me about the {word} please") is None


async def test_an_unsure_router_is_settled_by_the_subject_words() -> None:
    result = await service("conversation", 0.2).route("How does photosynthesis work?")

    assert result.expert is ExpertRoute.STEM
    assert rule_route("Tell me a story") == (ExpertRoute.CONVERSATION, "default")


async def test_the_router_reply_is_limited_to_the_three_specialists() -> None:
    router = service("stem", 0.9)
    await router.route("What is gravity?")

    assert router.gateway.structured is ROUTE_SCHEMA


def test_router_examples_do_not_leak_evaluation_prompts() -> None:
    from pathlib import Path

    folder = Path(__file__).resolve().parents[3] / "evaluation"
    for name in ("routing_cases.json", "routing_heldout_cases.json"):
        for case in json.loads((folder / name).read_text(encoding="utf-8")):
            assert case["prompt"].lower() not in ROUTER_SYSTEM_PROMPT.lower()
