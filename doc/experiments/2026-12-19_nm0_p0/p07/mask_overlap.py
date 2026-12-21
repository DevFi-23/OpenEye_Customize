"""P0.7: how far SR-STE moved the mask. Nonzero positions of conv 1-12 (folded weights) kept by both nm25_ft12 (the
fixed mask = the projection of the base checkpoint, which is also SR-STE's starting mask) and nm25_sr.
From the repository root: venv/bin/python doc/experiments/2026-12-19_nm0_p0/p07/mask_overlap.py"""
import torch

def convs(name):
    sd = torch.load(f"doc/demo_notebooks/vgg16_narrow_nm0/{name}.pth", map_location="cpu", weights_only=False)
    return [v for v in sd["model_state_dict"].values() if v.dim() == 4][1:13]

fixed, srste = convs("nm25_ft12"), convs("nm25_sr")
kept_fixed = sum(int((w != 0).sum()) for w in fixed)
kept_srste = sum(int((w != 0).sum()) for w in srste)
both = sum(int(((a != 0) & (b != 0)).sum()) for a, b in zip(fixed, srste))
print(f"nonzero weights conv 1-12: nm25_ft12 {kept_fixed}, nm25_sr {kept_srste}; kept by both {both} "
      f"({100 * both / kept_fixed:.1f} % of nm25_ft12's), so SR-STE moved {100 * (1 - both / kept_fixed):.1f} %")
