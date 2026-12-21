"""G0 review 2026-12-21 (plan.md, section 5, "Kết quả P0 và G0"; also P0.7): per-image chip (eval_int8.Hardware, exact
psums) and float predictions of one checkpoint on the 10,000 CIFAR-10 test images, saved as <out>.npz (not in git).
Re-measures the accuracy of eval_int8.py and feeds paired.py (paired / McNemar comparisons).
From the repository root, one checkpoint per process (about 12 minutes with 3 threads; 4 at a time on 12 threads):
  OMP_NUM_THREADS=3 venv/bin/python doc/experiments/2026-12-17_nm0_proposal/g0_review_2026-12-21/preds.py \
      doc/demo_notebooks/vgg16_narrow_nm0/nm25_sr.pth <dir>/nm25_sr
Absolute checkpoint path or a path from the repository root (eval_int8.build resolves it from its own directory)."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
ck, out = os.path.abspath(sys.argv[1]), sys.argv[2]
sys.argv = ["x"]
sys.path.insert(0, os.path.join(REPO, "doc", "experiments", "2026-12-08_vgg16_narrow"))
import numpy as np, torch
import eval_int8 as E
from open_eye import data_create, onnx2model as o2m
images, labels = data_create.dataset_images("cifar10", "test", range(10000))
net, ckpt, ds, model, lps, params, graph = E.build(ck)
dram, _ = E.flow.reference(model, lps, params, images[0])
hw = E.Hardware(model, lps, dram)
p, f = [], []
for b in range(0, 10000, 250):
    x = images[b:b + 250]
    o, _ = hw.run(o2m.quantize_input(model, x))
    p.append(o.argmax(1))
    with torch.no_grad():
        f.append(net(torch.from_numpy(x)).numpy().argmax(1))
p, f = np.concatenate(p), np.concatenate(f)
np.savez(out, chip=p, float=f, labels=labels)
print(os.path.basename(ck), "chip", (p == labels).mean() * 100, "float", (f == labels).mean() * 100, flush=True)
