"""Write a ReLU NARX network for the tune on the home page, without training.

Claude, an AI model, worked out every weight below from the task alone: hear
seven notes, wait any number of steps, and repeat the notes after the cue. The
network keeps the tune as one number. Notes are the digits 1 to 8, so

    C C G G A A G   is kept as   1155665

While notes arrive the number is multiplied by ten and the new digit is added.
While the network waits, the number is passed on unchanged. After the cue the
first digit is read, subtracted, and the rest moves up one place.

    python scripts/write_melody.py          checks every tune, updates tune.json

The network has the same form as the trained ones (scripts/train_melody.py):

    a1(t) = ReLU(IW p(t) + LW12 a2(t - 1) + b1)
    a2(t) = LW21 a1(t) + b2

It is separate from the networks in the paper.
"""

import itertools
import json
from pathlib import Path

import numpy as np

NOTES, BLANK, CUE, SYMBOLS = 8, 8, 9, 10
LENGTH = 7
TOP = 10 ** (LENGTH - 1)  # the place value of the first digit
SHUT = 1e8  # larger than any number held, so it can switch a neuron off

# The output has ten scores. The blank's score also says whether the cue has
# come (0 before, -1 after), and the cue's score holds minus the number.
FLAG, HELD = BLANK, CUE


def weights():
    names = ["write", "hold", "shift", "recall"]
    names += [f"{kind}{digit}" for digit in range(1, 9) for kind in ("reach", "pass")]
    row = {name: i for i, name in enumerate(names)}
    neurons = len(names)
    iw = np.zeros((neurons, SYMBOLS))
    lw12 = np.zeros((neurons, SYMBOLS))
    b1 = np.zeros(neurons)
    lw21 = np.zeros((SYMBOLS, neurons))
    b2 = np.zeros(SYMBOLS)

    # A note arrives: ten times the number, plus the new digit.
    n = row["write"]
    lw12[n, HELD] = -10
    iw[n, :NOTES] = np.arange(1, 9)
    iw[n, [BLANK, CUE]] = -SHUT
    # Silence before the cue: the number as it is.
    n = row["hold"]
    lw12[n, HELD] = -1
    lw12[n, FLAG] = SHUT
    iw[n, :NOTES] = -2 * SHUT
    # The cue has come, now or earlier.
    n = row["recall"]
    iw[n, CUE] = 1
    lw12[n, FLAG] = -1
    # After the cue: the number again, and whether it reaches each first digit.
    n = row["shift"]
    lw12[n, HELD] = -1
    lw12[n, FLAG] = -SHUT
    b1[n] = -SHUT
    for digit in range(1, 9):
        for name, extra in ((f"reach{digit}", 1), (f"pass{digit}", 0)):
            n = row[name]
            lw12[n, HELD] = -1
            lw12[n, FLAG] = -SHUT
            b1[n] = -SHUT - digit * TOP + extra

    # The number for the next step, with the first digit taken off.
    lw21[HELD, row["write"]] = -1
    lw21[HELD, row["hold"]] = -1
    lw21[HELD, row["shift"]] = -10
    lw21[FLAG, row["recall"]] = -1
    for digit in range(1, 9):
        lw21[HELD, row[f"reach{digit}"]] = 10 * TOP
        lw21[HELD, row[f"pass{digit}"]] = -10 * TOP
        # reach - pass is 1 for every digit up to the first one, d. The score
        # of note k is 2kd - k * k - 1, which is largest at k = d.
        for k in range(1, 9):
            lw21[k - 1, row[f"reach{digit}"]] = 2 * k
            lw21[k - 1, row[f"pass{digit}"]] = -2 * k
    # One less, so that silence still wins at the cue itself.
    b2[:NOTES] = -np.arange(1, 9) ** 2 - 1
    return iw, lw12, b1, lw21, b2


def answers(tunes, wait, network):
    """Run many tunes at once in closed loop and return what is said."""
    iw, lw12, b1, lw21, b2 = network
    past = np.zeros((len(tunes), SYMBOLS))
    past[:, BLANK] = 1  # the delay line starts with silence
    said = []
    for t in range(LENGTH + wait + LENGTH):
        if t < LENGTH:
            drive = iw[:, tunes[:, t]].T
        else:
            drive = iw[:, CUE if t == LENGTH + wait - 1 else BLANK][None]
        hidden = np.maximum(0, drive + past @ lw12.T + b1)
        past = hidden @ lw21.T + b2
        said.append(past.argmax(1).astype(np.int8))
    return np.stack(said, 1)


def check(network):
    every = np.array(list(itertools.product(range(NOTES), repeat=LENGTH)), dtype=np.int8)
    wrong = 0
    for part in np.array_split(every, 16):
        said = answers(part, 5, network)
        wrong += int((said[:, : LENGTH + 5] != BLANK).any(1).sum())
        wrong += int((said[:, LENGTH + 5 :] != part).any(1).sum())
    print(f"every tune, wait 5: {wrong} wrong of {len(every)}")
    some = np.random.default_rng(0).choice(every, 200, replace=False)
    for wait in [*range(1, 200), 1000, 10000]:
        said = answers(some, wait, network)
        wrong += int((said[:, LENGTH + wait :] != some).any(1).sum())
        wrong += int((said[:, : LENGTH + wait] != BLANK).any(1).sum())
    print(f"200 tunes at waits 1 to 199, 1000 and 10000: {wrong} wrong in total")
    return wrong


if __name__ == "__main__":
    network = weights()
    if check(network):
        raise SystemExit("The network makes mistakes")
    path = Path(__file__).resolve().parents[1] / "assets/data/tune.json"
    data = json.loads(path.read_text())
    iw, lw12, b1, lw21, b2 = network
    # The order in which assets/js/narx.js reads them.
    flat = np.concatenate([part.ravel() for part in (iw, lw12, lw21, b1, b2)])
    data["written"] = {"neurons": len(b1), "taps": 1, "weights": [int(w) for w in flat]}
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(f"{len(flat)} weights, {int((flat != 0).sum())} of them not zero")
