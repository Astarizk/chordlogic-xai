"""LoRA adapter configuration (paper: "LoRA freezes pretrained model weights
and injects trainable low-rank matrices"). Building the config and applying
it to a model are separated so the config can be inspected/tested without
ever loading the 3B-parameter model.
"""

# PLAIN-ENGLISH GUIDE: LoRA ("low-rank adaptation") keeps the original model frozen and adds small trainable
# add-ons to its 7 kinds of layers (q/k/v/o = the attention parts, gate/up/down = the feed-forward parts).
# r=16 is the add-ons' size, alpha=32 how strongly they count, dropout=0.05 a little randomness against
# memorising. Only the add-ons are trained and saved (the "adapter", ~95 MB instead of ~6 GB for the model).

from peft import LoraConfig, get_peft_model

import config


def build_lora_config():
    return LoraConfig(
        r=config.LORA_R,
        lora_alpha=config.LORA_ALPHA,
        lora_dropout=config.LORA_DROPOUT,
        target_modules=config.LORA_TARGET_MODULES,
        bias="none",
        task_type="CAUSAL_LM",
    )


def apply_lora(model):
    lora_config = build_lora_config()
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()
    return model


if __name__ == "__main__":
    lc = build_lora_config()
    print("LoRA config (no model loaded):")
    print(f"  r={lc.r}, alpha={lc.lora_alpha}, dropout={lc.lora_dropout}")
    print(f"  target_modules={lc.target_modules}")
    print(f"  task_type={lc.task_type}")
