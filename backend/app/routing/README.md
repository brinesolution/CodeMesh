# routing

Purpose: decide which specialist answers a request.

- `prompt.py`: the router's instructions, examples and reply schema.
- `rules.py`: evidence in the request itself. Strong evidence (needs context) may overrule the
  router; weak evidence (single words) only settles an unsure router.
- `schema.py`: route types and reply parsing.
- `service.py`: entry point. Confidence is the probability the model gave its own pick, not the
  number it writes down, which is close to random for small models.

Tests: `../../tests/unit/test_routing.py`, `../../tests/unit/test_routing_rules.py`.
Live accuracy: `../../../evaluation/README.md`.
