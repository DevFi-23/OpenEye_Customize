"""stream_dup.py <tag> <width> <channels> <filters> <cluster_rows> <glb_wght Y> <glb_psum X>: generate (ONLY_FILES=1, no RTL
simulation) the DMA stream of one convolution through test_conv_const._run_conv_const at the given platform, then
decode its weight section into buffer rows and lanes (CLUSTERS x NUM_GLB_WGHT lanes of 24 bits, the 5-word groups
reversed as wght_stream_mapper does) and report how many lanes carry distinct data. From the repository root."""
import os, sys, types, math, re, glob
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
os.chdir(os.path.join(REPO, "test", "cocotb_fpga"))
from _pytest.monkeypatch import MonkeyPatch  # noqa: E402
import cocotb_test.simulator
import test_conv_const as conv

tag = sys.argv[1]
width, channels, filters, cr, y, x = (int(v) for v in sys.argv[2:8])
real = cocotb_test.simulator.run


def run(**kw):
    kw["extra_env"] = dict(kw["extra_env"], OPENEYE_SEED="1", SPARSITY_EN="1", ONLY_FILES="1")
    return real(**kw)


cocotb_test.simulator.run = run
mp = MonkeyPatch()
mp.setattr(conv, "NUM_GLB_PSUM", x)
mp.setattr(conv, "NUM_GLB_WGHT", y)
mp.setattr(conv, "INPUT_SIZE_X", width)
mp.setattr(conv, "NUM_FILTERS", filters)
for name in ("OPENEYE_ACTIVATION", "OPENEYE_WGHT_ZERO_FRACTION", "OPENEYE_IACT_ZERO_FRACTION"):
    os.environ.pop(name, None)
os.environ["SPARSITY_EN"] = "1"
nodeid = f"dup_{tag}"
request = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=nodeid))
try:
    conv._run_conv_const("Convolution_Single", 8, cr, num_glb_iact=1, input_channels=channels, request=request,
                         input_height=width, quant_amount=32, dma_bitwidth=64, random_data=True, expect_layers=1)
except BaseException as e:
    pass
finally:
    mp.undo()
d = os.path.join(REPO, "test", ".temp", nodeid)
words = [int(l) for l in open(glob.glob(os.path.join(d, "demo", "layer_0_0", "dma_stream_input.txt"))[0]) if l.strip()]
# Section lengths from the status words, decoded with the layout the generator just wrote for this platform
# (src/open_eye/regmap_pack.py is rewritten by every run; the caller restores it afterwards).
import importlib.util
spec = importlib.util.spec_from_file_location("rp", os.path.join(REPO, "src", "open_eye", "regmap_pack.py"))
rp = importlib.util.module_from_spec(spec); spec.loader.exec_module(rp)
regs = rp.unpack_registers(words[:rp.TRANSMISSIONS])
iact, wght, psum, quant = regs["trans_cycles_iact"], regs["trans_cycles_wght"], regs["trans_cycles_psum"], 20
cfg = len(words) - iact - wght - psum - quant
w = words[cfg + iact: cfg + iact + wght]
lanes = cr * 2 * y
wpr = math.ceil(lanes * 24 / 64)
rows = []
for i in range(0, len(w), wpr):
    v = 0
    for k, word in enumerate(w[i:i + wpr][::-1]):
        v |= word << (64 * k)
    rows.append(tuple((v >> (24 * l)) & 0xFFFFFF for l in range(lanes)))
streams = {}
for l in range(lanes):
    streams.setdefault(tuple(r[l] for r in rows), []).append(l)
unique = len(streams)
weights = 9 * channels * filters
print(f"RESULT {tag}: {width}x{width}x{channels}->{filters} CR{cr} Y{y} X{x}: lanes {lanes}, distinct lane streams {unique}, "
      f"rows {len(rows)}, DMA words {len(w)}, DMA bits / (weights x 12 bit) = {len(w) * 64 / (weights * 12):.2f}, "
      f"lane groups {sorted(streams.values())[:4]}")
