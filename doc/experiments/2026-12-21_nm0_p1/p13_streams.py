"""N:M0 P1.3 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): the whole test_utils_main.write_stream output of
every layer of VGG16-narrow (17 layers, every repetition, every section: status registers, iact, wght, psum,
quantize), platform of the model runs, with OPENEYE_WGHT_BLOCK dense, longest or unset. Records per layer the length and
SHA-256 of each section, the block (wght_block_words) and trans_cycles_wght of the parent's layer_params afterwards.

  --flag off|on|default   OPENEYE_WGHT_BLOCK = dense / longest / unset. Since 2026-12-23 unset means longest (doc section
                   10); until then unset was the dense block and "dense" did not exist, so code before that date needs
                   --flag default for the flag-off streams.
  --out FILE       write the JSON
  --compare FILE   exit 1 unless every stream equals FILE's (flag off: before / after the P1.3 change)
  --analyse OFF ON compare a flag-off and a flag-on JSON of the same code (no run)

The code under test is the open_eye on the path: PYTHONPATH=<checkout>/src runs another version (HEAD).
From the repository root: venv/bin/python doc/experiments/2026-12-21_nm0_p1/p13_streams.py --flag off --out f.json"""
import argparse, hashlib, inspect, json, logging, math, os, sys, time
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

V = os.path.join(REPO, "doc", "demo_notebooks")
CHECKPOINTS = {"base": os.path.join(V, "cifar10_vgg16_narrow_model.pth"),
               "nm50_ft": os.path.join(V, "vgg16_narrow_nm0", "nm50_ft.pth"),
               "nm25_sr": os.path.join(V, "vgg16_narrow_nm0", "nm25_sr.pth"),
               "w80_ft": os.path.join(V, "vgg16_narrow_sparsity", "w80_ft.pth")}
SECTIONS = ("status", "iact", "wght", "psum", "quantize")


def digest(section):
    return hashlib.sha256(json.dumps(section, default=int).encode()).hexdigest()


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        message = record.getMessage()
        if "weight block" in message:
            self.lines.append(message)


def run(name, path, flag):
    import nm0_geometry as geo
    from open_eye import DRAM, stream_dicts as strdic, test_utils_main as tum
    _net, _ckpt, model, lps, params = geo.build_checkpoint(path)
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0, seed=0)   # the input image is random: fix it
    os.environ.pop("OPENEYE_WGHT_BLOCK", None)
    if flag != "default":
        os.environ["OPENEYE_WGHT_BLOCK"] = {"on": "longest", "off": "dense"}[flag]
    handler = Lines()
    logging.getLogger("cocotb").addHandler(handler)
    logging.getLogger("cocotb").setLevel(logging.INFO)
    layers = []
    with geo.platform_env():         # status field widths (BUFFER_WIDTH ...) as in the model runs
        for n, lp in enumerate(lps):
            layers.append(one_layer(n, lp, dram, params, strdic, tum))
    logging.getLogger("cocotb").removeHandler(handler)
    os.environ.pop("OPENEYE_WGHT_BLOCK", None)
    return {"layers": layers, "log": handler.lines}


def one_layer(n, lp, dram, params, strdic, tum):
    content = [dram.fmap[n], dram.weights[n], dram.bias[n]]
    # layer_number exists from P1.3 on (the version before it takes five arguments)
    extra = {"layer_number": n} if "layer_number" in inspect.signature(tum.write_stream).parameters else {}
    streams = tum.write_stream(params, lp, content, 0, 0, **extra)
    reps = sorted(k for k in streams.keys() if isinstance(k, int))
    sections = {s: [] for s in SECTIONS}
    for rep in reps:
        for s in SECTIONS:
            section = streams[rep][strdic.stream_parallel_dict[s]]
            sections[s].append([len(section), digest(section)])
    return {"layer": n, "name": str(lp.layer_name), "reps": len(reps), "sections": sections,
            "trans_cycles_wght": lp.trans_cycles_wght,
            "wght_block_words": getattr(lp, "wght_block_words", None),
            "dense_block": math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS),
            "needed_wght_transmissions": lp.needed_wght_transmissions,
            "dma_words_per_pe_word": math.ceil(params.NUM_GLB_WGHT * params.Clusters
                                               * params.WGHT_Trans_Bitwidth / params.DMA_BITWIDTH)}


def analyse(off_file, on_file):
    off, on = json.load(open(off_file)), json.load(open(on_file))
    bad = []
    for name in off:
        print(f"{name}:")
        for a, b in zip(off[name]["layers"], on[name]["layers"]):
            changed = [s for s in SECTIONS if a["sections"][s] != b["sections"][s]]
            wght_len = b["sections"]["wght"][0][0]
            line = (f"  layer {a['layer']:2d} {a['name']:13s} block {b['wght_block_words']} of {a['dense_block']}, "
                    f"wght words {a['sections']['wght'][0][0]} -> {wght_len}, changed: {changed or 'none'}")
            print(line)
            if a["name"] != "Convolution2D" or b["wght_block_words"] == a["dense_block"]:
                if changed:          # nothing may change outside convs, nor where the block stays dense
                    bad.append(line)
                continue
            if b["wght_block_words"] is None or not set(changed) <= {"status", "wght"}:
                bad.append(line)
            # stream length = the recomputed trans_cycles_wght = passes x block x DMA words per PE word
            formula = b["needed_wght_transmissions"] * b["wght_block_words"] * b["dma_words_per_pe_word"]
            if not wght_len == b["trans_cycles_wght"] == formula:
                bad.append(line + f" (trans_cycles_wght {b['trans_cycles_wght']}, formula {formula})")
        print(f"  log lines: {len(on[name]['log'])} with the flag on, {len(off[name]['log'])} off")
    if bad:
        print("UNEXPECTED:\n" + "\n".join(bad))
        sys.exit(1)
    print("flag on: only conv layers whose block is shorter change, only in status and wght; wght words = "
          "trans_cycles_wght = passes x block x DMA words; everything else identical to flag off")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--flag", choices=("off", "on", "default"))
    parser.add_argument("--out")
    parser.add_argument("--compare")
    parser.add_argument("--analyse", nargs=2, metavar=("OFF", "ON"))
    parser.add_argument("--checkpoints", nargs="+", default=list(CHECKPOINTS))
    args = parser.parse_args()
    if args.analyse:
        analyse(*args.analyse)
        return
    import open_eye
    print("open_eye from", os.path.dirname(open_eye.__file__), flush=True)
    result = {}
    for name in args.checkpoints:
        start = time.time()
        result[name] = run(name, CHECKPOINTS[name], args.flag)
        words = sum(l["sections"]["wght"][0][0] for l in result[name]["layers"])
        print(f"{name}: 17 layers, weight words {words}, {time.time() - start:.0f} s", flush=True)
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)
    if args.compare:
        before = json.load(open(args.compare))
        diff = [(n, l["layer"]) for n in result for l, m in zip(result[n]["layers"], before[n]["layers"])
                if l["sections"] != m["sections"] or l["trans_cycles_wght"] != m["trans_cycles_wght"]]
        if diff:
            print("CHANGED:", diff)
            sys.exit(1)
        print(f"identical: every section of every layer ({sum(len(r['layers']) for r in result.values())} layers)")


if __name__ == "__main__":
    main()
