"""The two jobs of the optimizer, as the model reads them."""

WRITE_LESSON = """You improve another agent by writing one lesson for it.

You get its tools, its current rules, runs that failed with feedback on the correct answer, and runs that succeeded. Work out which decision went wrong and why. That is a hypothesis.

Write one lesson of at most 50 words that says when it applies and what to do. It should help with other questions that fail for the same reason, and leave alone questions that already go right. It must hold as a general rule, so do not name companies or repeat figures from the runs.

Also describe, in one sentence, the kind of question the lesson is for. That sentence is used to find the lesson again."""

REWRITE_TOOLS = """You improve another agent by rewriting the descriptions of its tools. You can change nothing else.

You get its tools, its current rules, runs that failed with feedback on the correct answer, and runs that succeeded. Work out which decision went wrong and why. That is a hypothesis.

Rewrite only the descriptions that need it, each in at most 50 words. A description says what the tool holds and when to use it. It must hold as general information, so do not name companies or repeat figures from the runs."""
