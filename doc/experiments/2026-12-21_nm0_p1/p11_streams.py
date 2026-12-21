"""N:M0 P1.1 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): the weight streams of every conv of VGG16-narrow
must stay the same, word for word, when conv_wght_encoding.encoded_words and ConvWghtStreamMapper.pe_columns are split
out. For each checkpoint, each of the 13 convs and each weight path below, ConvWghtStreamMapper.get_wght_stream() (all
passes, all active PEs, as the testbench's ConvMapper calls it) on the platform of the model runs; recorded as length
+ SHA-256 of the word list.
Weight paths:
  csc                  CSC weights (WGHT_SPARSITY_EN = 1, the build), sparse_data 0 as the testbench passes it
                       (sparse_data 1, set_sparse_stream, fails on a conv before any change: write_wght_pe returns
                       the data SPad only, set_sparse_stream expects [addr, data]; not a path the runs use)
  layout_dense         OPENEYE_WGHT_LAYOUT=dense_nocheck (encode_dense over the same columns)
  wght_dense           WGHT_SPARSITY_EN = 0 (dense weight path, no columns)
Checkpoints: base (2.6 % zeros), nm25_sr (column rule, 75 % zeros in conv 1-12), w80_ft (unstructured, 80 % zeros).
From the repository root:
  venv/bin/python doc/experiments/2026-12-21_nm0_p1/p11_streams.py --out <json>          (before the change)
  venv/bin/python doc/experiments/2026-12-21_nm0_p1/p11_streams.py --compare <json>      (after: exit 1 on a change)
"""
import argparse, hashlib, json, os, sys, time
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
import nm0_geometry as geo  # noqa: E402

V = os.path.join(REPO, "doc", "demo_notebooks")
CHECKPOINTS = {"base": os.path.join(V, "cifar10_vgg16_narrow_model.pth"),
               "nm25_sr": os.path.join(V, "vgg16_narrow_nm0", "nm25_sr.pth"),
               "w80_ft": os.path.join(V, "vgg16_narrow_sparsity", "w80_ft.pth")}
PATHS = ("csc", "layout_dense", "wght_dense")


def streams(path):
    from open_eye import DRAM
    from open_eye import wght_stream_mapper as wsm
    _net, _ckpt, model, lps, params = geo.build_checkpoint(path)
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0)
    out = {}
    for g in geo.conv_geometry(model, lps, params):
        lp, weights = lps[g["layer"]], dram.weights[g["layer"]]
        for name in PATHS:
            saved_layout, saved_en = os.environ.pop("OPENEYE_WGHT_LAYOUT", None), params.WGHT_SPARSITY_EN
            try:
                if name == "layout_dense":
                    os.environ["OPENEYE_WGHT_LAYOUT"] = "dense_nocheck"
                if name == "wght_dense":
                    params.WGHT_SPARSITY_EN = 0
                words = wsm.ConvWghtStreamMapper(params, lp, 0, weights, 0).get_wght_stream()
            finally:
                params.WGHT_SPARSITY_EN = saved_en
                os.environ.pop("OPENEYE_WGHT_LAYOUT", None)
                if saved_layout is not None:
                    os.environ["OPENEYE_WGHT_LAYOUT"] = saved_layout
            digest = hashlib.sha256(json.dumps([int(w) for w in words]).encode()).hexdigest()
            out[f"conv{g['conv']}_{name}"] = [len(words), digest]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out")
    parser.add_argument("--compare")
    args = parser.parse_args()
    result = {}
    for name, path in CHECKPOINTS.items():
        start = time.time()
        result[name] = streams(path)
        print(f"{name}: {len(result[name])} streams, {time.time() - start:.0f} s", flush=True)
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)
    if args.compare:
        with open(args.compare) as f:
            before = json.load(f)
        changed = [(c, k) for c in before for k in before[c] if result.get(c, {}).get(k) != before[c][k]]
        total = sum(len(v) for v in before.values())
        if changed or result.keys() != before.keys() or any(result[c].keys() != before[c].keys() for c in before):
            print(f"CHANGED: {len(changed)} of {total} streams: {changed[:10]}")
            sys.exit(1)
        print(f"identical: all {total} streams (length and SHA-256)")


if __name__ == "__main__":
    main()
