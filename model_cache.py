"""Bound peak memory for PaddleX 3.7's CPU loader by copying one parameter at a time."""

from pathlib import Path
from unittest.mock import patch


def source_keys(name):
    if "up_gate_proj" in name:
        return [name.replace("up_gate_proj", p) for p in ("gate_proj", "up_proj")]
    if "qkv_proj" in name:
        return [name.replace("qkv_proj", p) for p in ("q_proj", "k_proj", "v_proj")]
    return [name]


def load_cpu(cls, directory, *, dtype, convert_from_hf):
    import paddle
    from safetensors import safe_open
    from paddlex.inference.models.common.transformers.generation import GenerationConfig

    if dtype != "float32" or not convert_from_hf:
        raise ValueError("This loader requires the PaddleOCR-VL CPU checkpoint")
    config = cls.config_class.from_pretrained(str(directory))
    config.dtype = dtype
    model = cls(config)
    targets = model.state_dict()
    transpose = set(model.get_transpose_weight_keys())
    with (
        paddle.no_grad(),
        safe_open(
            str(Path(directory) / "model.safetensors"), framework="paddle"
        ) as weights,
    ):
        remaining = set(weights.keys())

        def read(key):
            remaining.remove(key)
            value = weights.get_slice(key)[:]
            if key in transpose:
                value = value.transpose([1, 0])
            return value.astype(dtype)

        for name, target in targets.items():
            # The vision head stores Q/K/V together. The language layers use
            # the opposite layout and fuse Q/K/V and gate/up in Paddle.
            if "head.attention." in name and "out_proj" not in name:
                prefix, part, suffix = name.rsplit(".", 2)
                key = f"{prefix}.in_proj_{suffix}"
                if part == "q_proj":
                    values = paddle.split(read(key), 3, axis=-1)
                    for proj, value in zip(("q_proj", "k_proj", "v_proj"), values):
                        targets[f"{prefix}.{proj}.{suffix}"].set_value(value)
                continue
            keys = source_keys(name)
            value = (
                read(keys[0])
                if len(keys) == 1
                else paddle.concat([read(k) for k in keys], axis=-1)
            )
            target.set_value(value)
            del value
        if remaining:
            raise ValueError(f"Unmapped checkpoint tensors: {sorted(remaining)[:3]}")
    model.generation_config = GenerationConfig.from_pretrained(str(directory))
    return model


def streaming_loader():
    from paddlex.inference.models.doc_vlm.modeling import (
        PaddleOCRVLForConditionalGeneration,
    )

    # Only override construction while the single worker initializes. Keep
    # PaddleX preprocessing, inference, decoding and layout handling unchanged.
    return patch.object(
        PaddleOCRVLForConditionalGeneration, "from_pretrained", classmethod(load_cpu)
    )
