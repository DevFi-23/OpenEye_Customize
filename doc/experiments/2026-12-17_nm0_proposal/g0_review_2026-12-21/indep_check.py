"""G0 review 2026-12-21 (plan.md, section 5, "Kết quả P0 và G0"): independent check of the nm* checkpoints of P0.4.
K / M0 from the proposal's analysis.json (not P0.1's geometry_base.json), column grouping and cost written here, CSC
word count by the repository encoder on an int8 approximation (per-tensor symmetric round(w / (max|w| / 127))).
From the repository root: venv/bin/python doc/experiments/2026-12-17_nm0_proposal/g0_review_2026-12-21/indep_check.py nm50_ft nm25_sr ..."""
import json, math, sys
import numpy as np, torch
sys.path.insert(0, "src")
from open_eye.conv_wght_encoding import column_entries

geo = json.load(open("doc/experiments/2026-12-17_nm0_proposal/analysis.json"))["geometry"]["CR2 CC2 X4 Y3 (gốc)"]
def cols(w, K, M0):                      # filter f = p*M0*K + j*K + o -> [group, C, kh, kw, j]
    P = w.shape[0] // (M0 * K)
    return np.moveaxis(w.reshape(P, M0, K, *w.shape[1:]), 1, -1).reshape(-1, *w.shape[1:], M0)
for name in sys.argv[1:]:
    sd = torch.load(f"doc/demo_notebooks/vgg16_narrow_nm0/{name}.pth", map_location="cpu", weights_only=False)
    W = [v.numpy() for k, v in sd["model_state_dict"].items() if v.dim() == 4]
    dense = sd["model_state_dict"]["classifier.weight"].numpy()
    budget = int(round(sd["nm0"]["density"] * 16))
    worst_cost, worst_words, zeros, viol = 0, 0, [], 0
    for i in range(1, 13):
        g = geo[i]; w = W[i]
        c = cols(w, g["K"], g["M0"]).reshape(-1, g["M0"])
        cost = (c != 0).sum(1) + (c[:, -1] == 0)
        viol += int((cost > budget).sum()); worst_cost = max(worst_cost, int(cost.max()))
        q = np.round(w / (np.abs(w).max() / 127)).astype(int)
        cq = cols(q, g["K"], g["M0"]).reshape(-1, g["M0"])
        words = max(math.ceil(len(column_entries([int(v) for v in col])) / 2) for col in cq)
        worst_words = max(worst_words, words)
        zeros.append((w == 0).mean())
    print(f"{name}: budget {budget}, columns over budget {viol}, worst cost {worst_cost}, worst int8 words "
          f"{worst_words} (W {budget // 2}), zeros conv1-12 {100 * np.mean(zeros):.2f} %, conv0 zeros "
          f"{100 * (W[0] == 0).mean():.2f} %, Dense zeros {100 * (dense == 0).mean():.2f} %, epochs {sd.get('epoch')}, "
          f"method {sd['nm0']['method']}, float acc in ckpt {sd.get('test_accuracy'):.2f}")
