"""D9 (doc/experiments/2026-12-21_nm0_p1.md section 10): host time of test_utils_main.set_wght_block, which the default
OPENEYE_WGHT_BLOCK=longest adds to the stream generation, over the 13 convolutions of VGG16-narrow, against the whole
write_stream with the dense block. From the repository root: venv/bin/python doc/experiments/2026-12-21_nm0_p1/d9_time.py"""
import copy, logging, os, sys, time
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
import nm0_geometry as geo  # noqa: E402
from open_eye import DRAM, test_utils_main as tum  # noqa: E402
logging.disable(logging.CRITICAL)
for name in ("cifar10_vgg16_narrow_model.pth", "vgg16_narrow_nm0/nm25_sr.pth"):
    _n, _c, model, lps, params = geo.build_checkpoint(os.path.join(REPO, "doc", "demo_notebooks", name))
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0, seed=0)
    total = {"block": 0.0, "dense": 0.0, "longest": 0.0}
    with geo.platform_env():
        for n, lp in enumerate(lps):
            os.environ.pop("OPENEYE_WGHT_BLOCK", None)
            t = time.perf_counter(); tum.set_wght_block(params, copy.deepcopy(lp), dram.weights[n]); total["block"] += time.perf_counter() - t
            for mode in ("dense", "longest"):
                os.environ["OPENEYE_WGHT_BLOCK"] = mode
                t = time.perf_counter()
                tum.write_stream(params, copy.deepcopy(lp), [dram.fmap[n], dram.weights[n], dram.bias[n]], 0, 0)
                total[mode] += time.perf_counter() - t
    print("%s: 17 layers, set_wght_block %.2f s; write_stream dense %.2f s, longest %.2f s"
          % (name, total["block"], total["dense"], total["longest"]))
