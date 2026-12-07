"""Test A: Moshi q8-mlx sustained step-time on Apple Silicon M4.

Mirrors moshi_mlx/local.py's server loop but with zeroed audio input and
per-step timing. Frame = 1/12.5 s of audio (80 ms hop), model codebook 8.
Verdict threshold: sustained step time <= 80 ms/frame.

Usage: .venv/bin/python moshi_bench.py --weights moshi-q8/model.q8.safetensors \
          --tokenizer moshi-q8/tokenizer_spm_32k_3.model --steps 2000
"""
import argparse
import json
import statistics
import time

import mlx.core as mx
import mlx.nn as nn

from moshi_mlx import models, utils

p = argparse.ArgumentParser()
p.add_argument("--weights", required=True)
p.add_argument("--tokenizer", required=True)
p.add_argument("--steps", type=int, default=2000)
p.add_argument("--warmup", type=int, default=200)
p.add_argument("--report", default="moshi_bench.json")
a = p.parse_args()

mx.random.seed(299792458)

t0 = time.time()
lm_config = models.config_v0_1()
model = models.Lm(lm_config)
model.set_dtype(mx.bfloat16)
nn.quantize(model, bits=8, group_size=64)
model.load_weights(a.weights, strict=True)
print(f"load {time.time()-t0:.1f}s")

t0 = time.time()
model.warmup()
print(f"warmup {time.time()-t0:.1f}s")

gen = models.LmGen(
    model=model,
    max_steps=a.steps + 5,
    text_sampler=utils.Sampler(),
    audio_sampler=utils.Sampler(),
    check=False,
)

other_audio_tokens = mx.zeros((8,))  # [codebook=8] zeroed frame
times = []
for i in range(a.steps):
    t = time.perf_counter()
    gen.step(other_audio_tokens)
    mx.eval(gen.last_audio_tokens()) if gen.last_audio_tokens() is not None else None
    times.append((time.perf_counter() - t) * 1000)
    if i == a.warmup:
        pass  # stats taken over full run; warmup slice excluded in report

# stats after warmup slice
tw = times[a.warmup:]
mean = statistics.mean(tw)
med = statistics.median(tw)
p95 = statistics.quantiles(tw, n=100)[94]
worst = max(tw)
print(f"sustained mean {mean:.1f} ms/frame, median {med:.1f}, p95 {p95:.1f}, max {worst:.1f} over {len(tw)} frames")
print(f"verdict <=80ms/frame: {'PASS' if mean <= 80 else 'FAIL'} (realtime factor {mean/80:.2f})")
with open(a.report, "w") as f:
    json.dump({
        "model": a.weights, "steps": len(tw),
        "mean_ms": mean, "median_ms": med, "p95_ms": p95, "max_ms": worst,
        "verdict_pass": mean <= 80,
    }, f, indent=2)
