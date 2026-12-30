#!/usr/bin/env python3
"""Train the two small networks behind the melody on the home page.

Both are closed-loop, two-layer ReLU NARX networks on the copying problem: seven
notes, a silence, a cue, then the notes again. They have the same size and the
same start, the identity on the last feedback tap. One always sees the same wait
in training, the other a new wait for every sequence.

This needs PyTorch and a CUDA GPU and is not part of `make build`; the result is
committed as assets/data/tune.json. A new run gives different weights that
behave the same way, and `make test` checks that they do.

    python scripts/train_melody.py fixed fixed.pt     # about ten seconds
    python scripts/train_melody.py many many.pt       # about half an hour
    python scripts/train_melody.py export fixed.pt 1 many.pt 0

The numbers after the files pick one network from the printed list. The two on
the page were picked by hand because they show the effect most clearly: one
repeats the tune cleanly during the silence, and the other loses it gradually,
not at once, at waits longer than those in training. The last round below trains
that second network alone; in a new run another number may be the one to keep.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import torch

NOTES, BLANK, CUE, SYMBOLS = 8, 8, 9, 10
LENGTH = 7  # notes in a tune
NEURONS = 30
TAPS = 13
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "data" / "tune.json"

# Waits seen in training, then rounds of (networks, sequences per update, stages
# of Adam as (step size, updates)). A number keeps that many of the best so far; a
# list names the networks to keep.
SETTINGS = {
    "fixed": {"waits": (19, 19), "rounds": [(24, 128, [(3e-3, 500)])]},
    "many": {
        "waits": (8, 24),
        "rounds": [
            (40, 160, [(3e-3, 24000), (3e-4, 4000)]),
            (10, 256, [(1e-3, 14000), (3e-4, 12000), (1e-4, 3000)]),
            ([3], 512, [(1e-4, 6000), (3e-5, 3000)]),
        ],
    },
}


def sequences(count: int, low: int, high: int, device: str):
    """Inputs, targets, and a mask that ends each sequence with its recall."""

    wait = torch.randint(low, high + 1, (count,), device=device)
    steps = high + 2 * LENGTH
    tune = torch.randint(NOTES, (count, LENGTH), device=device)
    rows = torch.arange(count, device=device)
    inputs = torch.full((count, steps), BLANK, device=device)
    targets = inputs.clone()
    inputs[:, :LENGTH] = tune
    inputs[rows, wait + LENGTH - 1] = CUE
    recall = wait[:, None] + LENGTH + torch.arange(LENGTH, device=device)
    targets.scatter_(1, recall, tune)
    mask = torch.arange(steps, device=device)[None] < (wait + 2 * LENGTH)[:, None]
    return inputs, targets, mask, recall, tune


def initial_weights(networks: int, device: str) -> list[torch.Tensor]:
    """The untrained network repeats its own output after TAPS steps."""

    drive = torch.randn(networks, NEURONS, SYMBOLS, device=device)
    feedback = torch.zeros(networks, NEURONS, SYMBOLS * TAPS, device=device)
    output = torch.zeros(networks, SYMBOLS, NEURONS, device=device)
    for k in range(SYMBOLS):
        feedback[:, k, SYMBOLS * (TAPS - 1) + k] = 1.0
        output[:, k, k] = 1.0
    hidden_bias = torch.zeros(networks, NEURONS, 1, device=device)
    output_bias = torch.zeros(networks, SYMBOLS, 1, device=device)
    weights = [drive, feedback, output, hidden_bias, output_bias]
    return [weight.requires_grad_() for weight in weights]


def run(weights: list[torch.Tensor], inputs: torch.Tensor) -> torch.Tensor:
    """Scores (network, symbol, sequence, step), feeding back past outputs."""

    drive, feedback, output, hidden_bias, output_bias = weights
    networks = drive.shape[0]
    count, steps = inputs.shape
    silence = torch.zeros(networks, SYMBOLS, count, device=inputs.device)
    silence[:, BLANK] = 1.0
    past = [silence] * TAPS
    driven = drive[:, :, inputs.reshape(-1)].reshape(networks, NEURONS, count, steps)
    scores = []
    for now in driven.unbind(3):
        net = torch.baddbmm(now + hidden_bias, feedback, torch.cat(past, 1))
        scores.append(torch.baddbmm(output_bias, output, torch.relu(net)))
        past = [scores[-1], *past[:-1]]
    return torch.stack(scores, 3)


@torch.no_grad()
def worst_accuracy(weights: list[torch.Tensor], low: int, high: int) -> torch.Tensor:
    """For each network, the share of notes right at its worst trained wait."""

    results = []
    for wait in range(low, high + 1):
        inputs, _, _, recall, tune = sequences(1000, wait, wait, weights[0].device)
        said = run(weights, inputs).argmax(1)
        answer = said.gather(2, recall[None].expand(said.shape[0], -1, -1))
        results.append((answer == tune).float().mean((1, 2)))
    return torch.stack(results).amin(0)


def train(kind: str, path: str) -> None:
    device = "cuda"
    low, high = SETTINGS[kind]["waits"]
    torch.manual_seed(1)
    weights = initial_weights(SETTINGS[kind]["rounds"][0][0], device)
    worst = torch.zeros(weights[0].shape[0], device=device)
    began = time.time()
    done = 0
    for networks, batch, stages in SETTINGS[kind]["rounds"]:
        if isinstance(networks, list):
            kept = torch.tensor(networks, device=device)
        else:
            kept = worst.argsort(descending=True, stable=True)[:networks]
        weights = [weight.detach()[kept].requires_grad_() for weight in weights]
        adam = torch.optim.Adam(weights)
        for step_size, updates in stages:
            adam.param_groups[0]["lr"] = step_size
            for _ in range(updates):
                update(weights, adam, sequences(batch, low, high, device))
                done += 1
                if done % 2000 == 0:
                    best = worst_accuracy(weights, low, high).max().item()
                    print(f"{done} updates, {time.time() - began:.0f} s, best {best:.3f}")
        worst = worst_accuracy(weights, low, high)
    for number, share in enumerate(worst.tolist()):
        print(f"network {number}: {share:.3f} of the notes right at its worst trained wait")
    torch.save(
        {"waits": [low, high], "weights": [weight.detach().cpu() for weight in weights]},
        path,
    )


def update(weights: list[torch.Tensor], adam: torch.optim.Optimizer, batch: tuple) -> None:
    """One step of Adam on the cross-entropy over all steps of each sequence."""

    inputs, targets, mask, _, _ = batch
    networks = weights[0].shape[0]
    chances = torch.log_softmax(run(weights, inputs), 1)
    wanted = targets[None, None].expand(networks, 1, -1, -1)
    loss = -(chances.gather(1, wanted)[:, 0] * mask).sum((1, 2)) / mask.sum()
    adam.zero_grad(set_to_none=True)
    loss.sum().backward()
    with torch.no_grad():  # clip each network's gradient to norm one
        square = sum((weight.grad.reshape(networks, -1) ** 2).sum(1) for weight in weights)
        scale = (1 / square.sqrt().clamp(min=1)).nan_to_num(0)
        for weight in weights:
            weight.grad.mul_(scale[:, None, None])
    adam.step()


def export(fixed_path: str, fixed: str, many_path: str, many: str) -> None:
    """Write one network of each kind, in the order tune.js reads them."""

    data: dict[str, object] = {}
    for kind, path, number in (("fixed", fixed_path, fixed), ("many", many_path, many)):
        saved = torch.load(path)
        flat = torch.cat([weight[int(number)].reshape(-1) for weight in saved["weights"]])
        data[kind] = {
            "neurons": NEURONS,
            "taps": TAPS,
            "waits": saved["waits"],
            "weights": [float(f"{value:.4g}") for value in flat.tolist()],
        }
    OUTPUT.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    command, *paths = sys.argv[1:] or ["help"]
    if command in SETTINGS and len(paths) == 1:
        train(command, *paths)
    elif command == "export" and len(paths) == 4:
        export(*paths)
    else:
        sys.exit(__doc__)
