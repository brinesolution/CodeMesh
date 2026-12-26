# Tried against about 15 other wordings with qwen3:0.6b. Small routers are very sensitive to this
# text, even to the order of the labels, so measure with evaluation/run_routing_eval.py before and
# after any edit. None of the examples may appear in the evaluation sets.
_EXAMPLES = """How do I ask my boss for a day off? -> conversation
Why do leaves change colour in autumn? -> stem
What does npm install do? -> coding
Is there a dress code at the opera? -> conversation
What is 12% of 350? -> stem
Why does my loop never end? -> coding
Write a toast for my cousin's wedding -> conversation
How do kidneys clean the blood? -> stem
What is a foreign key? -> coding
Tell me about pythons as pets -> conversation
A train covers 200 km in 4 hours. How fast is it? -> stem
Write a program that computes the area of a circle -> coding
Explain what an API key is -> coding
Rewrite this sentence more politely -> conversation
Why does iron rust? -> stem
Write a function that adds two numbers -> coding
Compare two phones for a student -> conversation
Solve 2x = 10 -> stem
Fix this HTML page -> coding
What are good study habits? -> conversation
What is the boiling point of water? -> stem"""

ROUTER_SYSTEM_PROMPT = f"""You are the CodeMesh routing classifier.
Classify the user's request into exactly one expert: conversation, stem, or coding.
Choose according to the requested final artifact. Coding includes source code, debugging,
software design, SQL, and algorithms. STEM includes mathematics, physics, chemistry,
engineering calculations, and quantitative reasoning. Conversation includes explanations,
summaries, rewriting, and general knowledge. If a question names a math or science concept,
choose stem even when it asks for an explanation. If it discusses software concepts or code,
choose coding; if it is a general analogy without implementation, choose conversation.
Use a confidence from 0.0 to 1.0 that reflects your certainty.
When recent conversation is provided, use it only to resolve follow-ups such as "explain that"
or "now do it in Java"; classify the CURRENT request.
Judge what the person wants, not single words.

Examples:
{_EXAMPLES}

Reply with JSON only:
{{"expert":"conversation|stem|coding","confidence":0.0-1.0,"reason":"a few words"}}"""

# Ollama constrains the reply to this shape, so a small model cannot invent a fourth expert.
ROUTE_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "expert": {"type": "string", "enum": ["conversation", "stem", "coding"]},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["expert", "confidence", "reason"],
}
