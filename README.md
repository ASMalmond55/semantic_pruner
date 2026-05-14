# semantic_pruner
A small Python script to reduce the number of tokens used by your prompts/agents/skills.

Requires Python to be installed first.

To run:
 python semantic_pruner.py

Select an option (or both) from the checkboxes, then Load your txt/md file.

It also works if you copy the prompt (ctrl-c) and select Paste & Prune.

The actual number of tokens may be inaccurate as no other external libraries (like tiktoken) was used.

Recommendation: Just check the Phase 3 option. I left in the previous one as it's a progression on how
it was made, also how you can see the difference between the two methods. Checking both is slightly worse
than just selecting Phase 3 by itself.

# prompt_cleaner

To run:
 python prompt_cleaner.py

This script leans out your prompts by removing all vowels and white spaces. Surprisingly, it works, but it requires
context to be supplied to your LLM or it will guess horribly.

Start by writing the words you want to preserve vowels of, then Load in your file.

This is the first version of semantic_pruner. It ended up that the actual number of tokens used is a lot
more than projected because the LLM needs to spend extra resources trying to decipher it. But it still has
token savings compared to the original prompt.