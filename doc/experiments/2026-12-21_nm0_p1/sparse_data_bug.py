"""Pre-existing bug found in P1.1 (doc/experiments/2026-12-21_nm0_p1.md, section 3): the weight mappers' sparse_data = 1
path (WghtStreamMapper.set_sparse_stream) on today's toolchain. VGG16-narrow nm25_sr checkpoint, platform of the model runs:
conv 1, conv 8 and the Dense layer, sparse_data 0 (the path every run uses) and 1. Also: what set_sparse_stream would
make of a conv PE block if it were handed the [addr, data] pair it expects (the address SPad rebuilt with the dead
write_wght_addr_storage), checked against the rules of conv_wght_encoding (bug #22); the activation side of the same
flag (conv 0); the signatures the parallel-port testbench still calls. sparse_data_bug.txt is the output before
guard A (set_sparse_stream refuses since 2026-12-21, section 4.8); guard_sparse_data_after.txt the output after.
From the repository root: venv/bin/python doc/experiments/2026-12-21_nm0_p1/sparse_data_bug.py"""
import os, sys, traceback
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
import nm0_geometry as geo  # noqa: E402

CKPT = os.path.join(REPO, "doc", "demo_notebooks", "vgg16_narrow_nm0", "nm25_sr.pth")
_net, _ckpt, model, lps, params = geo.build_checkpoint(CKPT)
from open_eye import DRAM, conv_wght_encoding as cwe, wght_stream_mapper as wsm  # noqa: E402
dram = DRAM.DRAMContents(model, lps)
dram.write_initial_data_to_dram(model, lps, 0, 0)
convs = [g["layer"] for g in geo.conv_geometry(model, lps, params)]
dense = [i for i, lp in enumerate(lps) if "Dense" in str(lp.layer_name)][0]

for name, layer, cls in (("conv 1", convs[1], wsm.ConvWghtStreamMapper), ("conv 8", convs[8], wsm.ConvWghtStreamMapper),
                         ("Dense", dense, wsm.DenseWghtStreamMapper)):
    for sparse in (0, 1):
        try:
            n = len(cls(params, lps[layer], 0, dram.weights[layer], sparse).get_wght_stream())
            print(f"{name}, sparse_data {sparse}: {n} words")
        except Exception as e:
            frame = traceback.extract_tb(e.__traceback__)[-1]
            print(f"{name}, sparse_data {sparse}: {type(e).__name__}: {e} "
                  f"({os.path.basename(frame.filename)} line {frame.lineno}: {frame.line})")

# What the old re-encoding would produce, given the pair it expects (conv 1, PE (0, 0, 0), pass 0)
lp = lps[convs[1]]
m = wsm.ConvWghtStreamMapper(params, lp, 0, dram.weights[convs[1]], 1)
data = m.write_dense_wght_data_storage(0, 0, 0)                 # every weight in its slot (what it used to receive)
addr = wsm.WghtStreamMapper.write_wght_addr_storage(m, 0, 0, 0, data)
try:
    addr_spad, words = m.set_sparse_stream([addr, data])
    entries = [e for w in words for e in w]
    print(f"old re-encoding of conv 1, PE (0, 0, 0): address SPad {addr}, {len(words)} words; "
          f"largest overhead {max(e[1] for e in entries)} (field holds 0 ... {cwe.OVERHEAD_MAX}); "
          f"all-zero words {sum(1 for w in words if all(v == 0 and o == 0 for v, o in w))}")
except ValueError:
    # guard A (2026-12-21) refuses set_sparse_stream; the numbers from before it are in sparse_data_bug.txt
    print("old re-encoding of conv 1, PE (0, 0, 0): refused by the guard (set_sparse_stream raises ValueError); "
          "before the guard: 23 words, sparse_data_bug.txt")
columns = m.pe_columns(0, 0, 0)
print(f"bug #22 encoding of the same PE: {cwe.encoded_words(columns, 2)} words, "
      f"{len(columns)} columns of {len(columns[0])}; block {m.pe_words()} words")
nnz = [sum(1 for v in c if v != 0) for c in columns]
print(f"columns of that PE: non-zeros {nnz}; odd counts {sum(n % 2 for n in nnz)} (old encoding: a word then "
      f"straddles two columns, no padding slot), last position 0 in {sum(1 for c in columns if c[-1] == 0)} "
      f"(old encoding: the trailing zeros get no entry, the column never reaches its M0 positions)")

# The same flag on the activation side, and the parallel-port testbench that still forwards it
from open_eye import iact_stream_mapper as ism  # noqa: E402
lp0 = lps[convs[0]]                 # conv 0: the only conv whose activations come from DRAM (later ones stay on chip)
for sparse in (0, 1):
    try:
        s = ism.ConvIactStreamMapper(params, lp0, 0, dram.fmap[convs[0]], sparse).get_iact_stream()
        iact_streams = locals().get("iact_streams", []) + [s]
        print(f"iact conv 0, sparse_data {sparse}: {len(s)} words"
              + (f", same words as sparse_data 0: {s == iact_streams[0]}" if sparse else ""))
    except Exception as e:
        frame = traceback.extract_tb(e.__traceback__)[-1]
        print(f"iact conv 0, sparse_data {sparse}: {type(e).__name__}: {e} ({os.path.basename(frame.filename)} line "
              f"{frame.lineno})")
import inspect  # noqa: E402
print("parallel testbench (test/cocotb_parallel/OpenEye_Parallel_tb.py) calls DRAMContents(model), "
      f"write_initial_data_to_dram(model, sparse_iacts, sparse_wghts), write_stream with 6 arguments; today: "
      f"DRAMContents{inspect.signature(DRAM.DRAMContents.__init__)}, write_initial_data_to_dram"
      f"{inspect.signature(DRAM.DRAMContents.write_initial_data_to_dram)}")
