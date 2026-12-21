"""N:M0 P1.2 (plan doc/experiments/2026-12-17_nm0_proposal/plan.md): longest_wght_block on every conv of VGG16-narrow,
platform of the model runs, for the checkpoints of P1.5 / P1.6, against the dense block (today's block length) and the
expected W x used_iact_per_PE for the column-rule checkpoints of conv 1-12 (48 words at 50 %, 24 at 25 %).
Also checks the result against an independent count: every PE block of get_wght_stream's own encoding
(encode_columns, captured), length up to its first FILLER word.
From the repository root: venv/bin/python doc/experiments/2026-12-21_nm0_p1/p12_longest.py [--json <file>]"""
import argparse, json, math, os, sys, time
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
import nm0_geometry as geo  # noqa: E402

V = os.path.join(REPO, "doc", "demo_notebooks")
CHECKPOINTS = {"base": os.path.join(V, "cifar10_vgg16_narrow_model.pth"),
               "nm50_os": os.path.join(V, "vgg16_narrow_nm0", "nm50_os.pth"),
               "nm25_os": os.path.join(V, "vgg16_narrow_nm0", "nm25_os.pth"),
               "nm50_ft": os.path.join(V, "vgg16_narrow_nm0", "nm50_ft.pth"),
               "nm25_sr": os.path.join(V, "vgg16_narrow_nm0", "nm25_sr.pth"),
               "w80_ft": os.path.join(V, "vgg16_narrow_sparsity", "w80_ft.pth")}


def run(path):
    from open_eye import DRAM, conv_wght_encoding as cwe, wght_stream_mapper as wsm
    _net, ckpt, model, lps, params = geo.build_checkpoint(path)
    dram = DRAM.DRAMContents(model, lps)
    dram.write_initial_data_to_dram(model, lps, 0, 0)
    density = (ckpt.get("nm0") or {}).get("density")
    rows = []
    for g in geo.conv_geometry(model, lps, params):
        lp, w = lps[g["layer"]], dram.weights[g["layer"]]
        longest = wsm.longest_wght_block(params, lp, w)
        # independent count: the blocks get_wght_stream itself encodes
        blocks, original = [], cwe.encode_columns

        def capture(columns, macs, block_words, spad_words):
            spad = original(columns, macs, block_words, spad_words)
            filler = [list(e) for e in cwe.FILLER]
            blocks.append(next((i for i, word in enumerate(spad[:block_words]) if word == filler), block_words))
            return spad
        cwe.encode_columns = capture
        try:
            wsm.ConvWghtStreamMapper(params, lp, 0, w, 0).get_wght_stream()
        finally:
            cwe.encode_columns = original
        dense = math.ceil(lp.used_wght_per_PE / params.PARALLEL_MACS)
        expected = (density * 16 // 2 * lp.used_iact_per_PE) if density and 1 <= g["conv"] <= 12 else None
        rows.append({"conv": g["conv"], "longest": longest, "independent": max(blocks), "shortest": min(blocks),
                     "dense": dense, "expected_rule": expected, "pe_blocks": len(blocks)})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--json")
    args = parser.parse_args()
    result, bad = {}, []
    for name, path in CHECKPOINTS.items():
        start = time.time()
        rows = result[name] = run(path)
        for r in rows:
            if r["longest"] != r["independent"] or (r["expected_rule"] is not None and r["longest"] != r["expected_rule"]):
                bad.append((name, r))
        total_dense = sum(r["dense"] for r in rows)
        total = sum(r["longest"] for r in rows)
        print(f"{name:8s} longest per conv: {[r['longest'] for r in rows]} (dense {rows[1]['dense']}); "
              f"sum {total} of {total_dense} ({100 * total / total_dense:.1f} %), {time.time() - start:.0f} s", flush=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(result, f, indent=1)
    if bad:
        print("MISMATCH:", bad)
        sys.exit(1)
    print("longest_wght_block = independent count of get_wght_stream's own blocks, and = W x used_iact_per_PE on "
          "conv 1-12 of every column-rule checkpoint")


if __name__ == "__main__":
    main()
