"""4-bit quantization config (paper: "the base model may be loaded in 4-bit
form using BitsAndBytesConfig... described as LoRA-based fine-tuning with
4-bit memory optimization. It should not be presented as full model
retraining."). bitsandbytes' 4-bit kernels require CUDA — this module
detects that and reports whether the config can actually be used on the
current machine, without ever attempting to load model weights.
"""

# PLAIN-ENGLISH GUIDE: builds the "4-bit" setting from the paper's Quantization table. NF4 stores each weight
# in 4 bits, so the 3B model needs about 2 GB of GPU memory instead of about 6.5 GB; "double quant" squeezes
# a little more; float16 is the precision of the actual math. It needs an NVIDIA GPU (CUDA).

import torch
from transformers import BitsAndBytesConfig

import config


def cuda_available():
    return torch.cuda.is_available()


def build_bnb_config():
    return BitsAndBytesConfig(
        load_in_4bit=config.BNB_LOAD_IN_4BIT,
        bnb_4bit_quant_type=config.BNB_4BIT_QUANT_TYPE,
        bnb_4bit_compute_dtype=getattr(torch, config.BNB_4BIT_COMPUTE_DTYPE),
        bnb_4bit_use_double_quant=config.BNB_4BIT_USE_DOUBLE_QUANT,
    )


if __name__ == "__main__":
    print(f"torch version: {torch.__version__}")
    print(f"CUDA available: {cuda_available()}")
    if cuda_available():
        print(f"  device: {torch.cuda.get_device_name(0)}")
        print(f"  VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")
    else:
        print("  No CUDA device — 4-bit loading via bitsandbytes will NOT work on this "
              "machine. load_model.py will detect this and fall back to a CPU-only, "
              "full-precision structural check instead of a true 4-bit load.")

    bnb_config = build_bnb_config()
    print("\nBitsAndBytesConfig (built, not applied to any model):")
    print(f"  load_in_4bit={bnb_config.load_in_4bit}")
    print(f"  quant_type={bnb_config.bnb_4bit_quant_type}")
    print(f"  compute_dtype={bnb_config.bnb_4bit_compute_dtype}")
    print(f"  double_quant={bnb_config.bnb_4bit_use_double_quant}")
