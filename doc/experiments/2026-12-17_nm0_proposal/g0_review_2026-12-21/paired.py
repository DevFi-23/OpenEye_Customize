"""G0 review 2026-12-21: paired comparison of chip predictions (preds.py outputs) on the same 10,000 test images.
For each pair a - b: accuracy difference, images only one of them gets right, 95 % confidence interval of the difference
(paired, normal approximation) and McNemar's z. |z| < 2 (interval containing 0): the two cannot be told apart.
  venv/bin/python doc/experiments/2026-12-17_nm0_proposal/g0_review_2026-12-21/paired.py <dir of .npz> [a:b ...]
      [--out FILE]
Without pairs: the G0 set, written to paired.json next to this script. With pairs: printed, and written to FILE if
--out is given (P0.7: doc/experiments/2026-12-19_nm0_p0/p07/paired.json)."""
import json, math, os, sys
import numpy as np

G0_PAIRS = ["nm50_ft:base", "nm50_ft:w50_ft", "nm25_sr:base", "nm25_sr:nm25_ft", "nm25_sr:nm25_g", "nm25_g:nm25_ft",
            "nm25_sr:w70_ft"]
args = sys.argv[1:]
out = None
if "--out" in args:
    i = args.index("--out")
    out, args = args[i + 1], args[:i] + args[i + 2:]
d, pairs = args[0], args[1:] or G0_PAIRS
if not args[1:]:
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paired.json")
names = sorted({n for p in pairs for n in p.split(":")})
P = {n: np.load(os.path.join(d, n + ".npz")) for n in names}
y = P[names[0]]["labels"]
assert all((P[n]["labels"] == y).all() for n in names)
ok = {n: P[n]["chip"] == y for n in names}
n_img = len(y)
res = {"accuracy_chip": {n: round(float(ok[n].mean() * 100), 2) for n in names}, "pairs": {}}
for p in pairs:
    a, b = p.split(":")
    only_a, only_b = int((ok[a] & ~ok[b]).sum()), int((~ok[a] & ok[b]).sum())
    diff = (only_a - only_b) / n_img * 100
    se = math.sqrt(((only_a + only_b) - (only_a - only_b) ** 2 / n_img) / n_img ** 2) * 100
    z = (only_a - only_b) / math.sqrt(only_a + only_b) if only_a + only_b else 0.0
    res["pairs"][f"{a} - {b}"] = {"difference_pt": round(diff, 2), "only_a_right": only_a, "only_b_right": only_b,
                                  "different_prediction": int((P[a]["chip"] != P[b]["chip"]).sum()),
                                  "ci95_pt": [round(diff - 1.96 * se, 2), round(diff + 1.96 * se, 2)],
                                  "mcnemar_z": round(z, 2)}
    print(f"{a:10s} - {b:10s}: {diff:+.2f} pt, 95 % CI [{diff - 1.96 * se:+.2f}, {diff + 1.96 * se:+.2f}], "
          f"z {z:+.2f} (only {a} right {only_a}, only {b} right {only_b})")
if out:
    with open(out, "w") as f:
        json.dump(res, f, indent=1)
