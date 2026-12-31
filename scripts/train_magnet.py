"""Train the small ReLU NARX network that follows the floating magnet.

The magnet floats above a coil. Its height y obeys

    y'' = -9.8 + 5 i^2 / y - 1.4 y'

where i is the current. The network sees the current and its own last three
answers, every 0.1 s, and never the true height after the first three steps. It
is trained in closed loop, so its mistakes feed back to it as they will in use.

    python scripts/train_magnet.py          needs PyTorch, about two minutes on a GPU
"""

import json
from pathlib import Path

import torch

NEURONS, TAPS, INPUTS = 12, 3, 2
STEP, FINE = 0.1, 10
LOW, HIGH = 1.2, 2.6  # current
MID, SPAN = 1.9, 0.7
CENTER, SCALE = 1.8, 1.0  # height
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


def simulate(current, load=1.0):
    """Heights at every step, for currents of shape (runs, steps)."""
    y = 5 * current[:, 0] ** 2 / 9.8
    v = torch.zeros_like(y)
    h = STEP / FINE
    heights = [y]
    for t in range(current.shape[1]):
        i = current[:, t]
        for _ in range(FINE):
            pull = lambda y, v: -9.8 + 5 * i**2 / (load * y) - 1.4 * v
            y2, v2 = y + h / 2 * v, v + h / 2 * pull(y, v)
            y, v = y + h * v2, v + h * pull(y2, v2)
        heights.append(y)
    return torch.stack(heights, 1)  # steps + 1


def drive(runs, steps, rng):
    """Currents that jump, hold and glide, as a visitor would move them."""
    current = torch.empty(runs, steps, device=DEVICE, dtype=torch.float64)
    level = torch.rand(runs, device=DEVICE, dtype=torch.float64, generator=rng)
    aim = level.clone()
    pace = torch.ones_like(level)
    for t in range(steps):
        draw = torch.rand(3, runs, device=DEVICE, dtype=torch.float64, generator=rng)
        change = draw[0] < 0.07
        aim = torch.where(change, draw[1], aim)
        pace = torch.where(change, 0.08 + 0.92 * draw[2] ** 2, pace)
        level = level + pace * (aim - level)
        current[:, t] = LOW + (HIGH - LOW) * level
    return current


def closed_loop(net, current, heights, start, steps):
    """Run every network of a batch on its own answers after `TAPS` true ones."""
    iw, lw, b1, out, b2 = net
    i = (current - MID) / SPAN
    past = [(heights[:, start - d] - CENTER) / SCALE for d in range(TAPS)]
    past = [p.expand(iw.shape[0], -1) for p in past]
    said = []
    for t in range(start, start + steps):
        now = torch.stack([i[:, t], i[:, t - 1]], 0).expand(iw.shape[0], -1, -1)
        inside = torch.relu(iw @ now + lw @ torch.stack(past, 1) + b1)
        y = (out @ inside + b2).squeeze(1)
        said.append(y)
        past = [y, *past[:-1]]
    return torch.stack(said, 2)  # networks, runs, steps


def main():
    rng = torch.Generator(DEVICE).manual_seed(4)
    options = {"device": DEVICE, "dtype": torch.float64, "generator": rng}
    nets = 48
    net = [
        torch.randn(nets, NEURONS, INPUTS, **options) * 0.5,
        torch.randn(nets, NEURONS, TAPS, **options) * 0.5,
        torch.randn(nets, NEURONS, 1, **options) * 0.7,
        torch.randn(nets, 1, NEURONS, **options) * 0.3,
        torch.zeros(nets, 1, 1, device=DEVICE, dtype=torch.float64),
    ]
    for part in net:
        part.requires_grad_()
    train_i = drive(6000, 200, rng)
    train_y = simulate(train_i)
    test_i = drive(500, 400, rng)
    test_y = simulate(test_i)
    plan = [(3, 1500, 1e-2), (12, 1500, 5e-3), (40, 1800, 2e-3), (80, 900, 5e-4)]
    for steps, updates, rate in plan:
        adam = torch.optim.Adam(net, lr=rate)
        fade = torch.optim.lr_scheduler.CosineAnnealingLR(adam, updates, rate / 20)
        for _ in range(updates):
            pick = torch.randint(0, 6000, (128,), device=DEVICE, generator=rng)
            at = int(torch.randint(TAPS, 200 - steps, (1,), device=DEVICE, generator=rng))
            said = closed_loop(net, train_i[pick], train_y[pick], at, steps)
            want = (train_y[pick, at + 1 : at + 1 + steps] - CENTER) / SCALE
            loss = ((said - want) ** 2).mean((1, 2))
            adam.zero_grad()
            loss.sum().backward()
            for part in net:  # each network is clipped by itself
                norm = part.grad.flatten(1).norm(dim=1).clamp(min=1)
                part.grad /= norm.view(-1, 1, 1)
            adam.step()
            fade.step()
        with torch.no_grad():
            said = closed_loop(net, test_i, test_y, TAPS, 390)
            error = (said * SCALE + CENTER - test_y[:, TAPS + 1 : TAPS + 391]).abs()
            typical = error.mean((1, 2))
            typical = torch.where(typical.isfinite(), typical, torch.inf)
            best = int(typical.argmin())
        print(steps, "steps:", round(float(typical[best]), 4), "worst",
              round(float(error[best].max()), 3), flush=True)

    flat = torch.cat([part[best].flatten() for part in net]).tolist()
    data = {
        "neurons": NEURONS, "taps": TAPS, "inputs": INPUTS,
        "current": [MID, SPAN], "height": [CENTER, SCALE],
        "error": round(float(typical[best]), 4),
        "weights": [round(w, 5) for w in flat],
    }
    path = Path(__file__).resolve().parents[1] / "assets/data/magnet.json"
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(len(flat), "weights")


if __name__ == "__main__":
    main()
