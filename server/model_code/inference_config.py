"""Inference decoding defaults — paper "Inference Parameter" table. These are
NOT training parameters; they're the project defaults for generating a
candidate response from the final fine-tuned model, used by the (later)
validation/API phase. Defined here so the values live next to the model code.

Paper table:
  temperature 0.6 | top_p 0.9 | top_k None (unrestricted) |
  max_new_tokens 256 (JSON progression tasks) / 512 (longer theory explanations) |
  frequency_penalty 0.0 | presence_penalty 0.0 |
  do_sample True (interactive) / False or fixed seed (deterministic evaluation) |
  seed 42 during evaluation
"""

TEMPERATURE = 0.6
TOP_P = 0.9
TOP_K = None                     # unrestricted; HF spells "no top-k" as top_k=0
MAX_NEW_TOKENS_JSON = 256
MAX_NEW_TOKENS_EXPLANATION = 512
FREQUENCY_PENALTY = 0.0          # OpenAI-style params: not used by HF generate(); kept for the API layer
PRESENCE_PENALTY = 0.0
EVAL_SEED = 42


def generation_kwargs(kind="json", interactive=True):
    """kwargs for model.generate(). kind: "json" (progression tasks) or
    "explanation" (theory explanations). interactive=False = deterministic
    evaluation mode (greedy; also call transformers.set_seed(EVAL_SEED))."""
    if kind not in ("json", "explanation"):
        raise ValueError("kind must be 'json' or 'explanation'")
    kw = {"max_new_tokens": MAX_NEW_TOKENS_JSON if kind == "json" else MAX_NEW_TOKENS_EXPLANATION}
    if interactive:
        kw.update(do_sample=True, temperature=TEMPERATURE, top_p=TOP_P, top_k=0 if TOP_K is None else TOP_K)
    else:
        kw.update(do_sample=False)
    return kw


if __name__ == "__main__":
    for kind in ("json", "explanation"):
        for interactive in (True, False):
            print(kind, "interactive" if interactive else "evaluation", generation_kwargs(kind, interactive))
