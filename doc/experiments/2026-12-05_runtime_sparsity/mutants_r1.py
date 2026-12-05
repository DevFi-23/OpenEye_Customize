"""mutants_r1.py: is the pe_b test (test/cocotb_pe_b/pe_b_tb.py) strong enough for the runtime formats (step R1 of
doc/experiments/2026-12-05_runtime_sparsity.md)? Each mutant is one pe_b file with one deliberate fault (text
replacement, written to test/.temp/r1_mutants/<name>/), compiled with the other pe_b files; the test must fail on every
one. Seeds 1 and 2, 24 layers, on the runtime builds the mutant concerns ((1, 1) and / or (1, 0) with
SPARSITY_RUNTIME_EN = 1). Prints one line per mutant. hdl/ is never modified.
From the repository root: venv/bin/python doc/experiments/2026-12-05_runtime_sparsity/mutants_r1.py"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
HDL = os.path.join(REPO, "hdl")
TB_DIR = os.path.join(REPO, "test", "cocotb_pe_b")
WORK = os.path.join(REPO, "test", ".temp", "r1_mutants")
RT11, RT10 = ((1, 1, 1),), ((1, 0, 1),)

MUTANTS = {
    "csc_ignores_bit": ("pe_ctrl.v", "assign csc                 = (CSC_TIMING != 0) & ~(RUNTIME & stream_data[8]);",
                        "assign csc                 = (CSC_TIMING != 0);", RT11,
                        "the dense-weight bit of the configuration is ignored"),
    "iact_ignores_bit": ("pe_ctrl.v",
                         "assign iact_sparse         = (IACT_SPARSE != 0) & ~(RUNTIME & stream_data[17]);",
                         "assign iact_sparse         = (IACT_SPARSE != 0);", RT11 + RT10,
                         "the dense-activation bit of the configuration is ignored"),
    "run_by_build": ("pe_ctrl.v", "assign run_o        = ~((state == S_RUN) & (csc ?",
                     "assign run_o        = ~((state == S_RUN) & ((CSC_TIMING != 0) ?", RT11,
                     "first-beat hold of the build, not of the layer"),
    "writer_not_raw": ("pe_wght_unit.v", ".raw_mode_i         (cfg_raw_wght_i | (SPARSE & ~csc))",
                       ".raw_mode_i         (cfg_raw_wght_i)", RT11,
                       "dense-weight layer: the writer skips zero words as for CSC"),
    "jump_ignores_iact": ("pe_wght_unit.v", "wire               JUMP   = ~csc & (IACT_SPARSITY_EN != 0) & iact_sparse_i;",
                          "wire               JUMP   = ~csc & (IACT_SPARSITY_EN != 0);", RT11 + RT10,
                          "dense activations and dense weights read with the column jump"),
    "f_take_ungated": ("pe_wght_unit.v", "wire          f_take    = csc & tok_valid_i",
                       "wire          f_take    = tok_valid_i", RT11, "the F stage also takes dense-weight tokens"),
    "keep_zeros_off": ("pe_iact_unit.v", ".keep_zeros_i             (~sparse),", ".keep_zeros_i             (1'b0),",
                       RT11 + RT10, "dense-activation layer: the writer drops zeros"),
    "n_known_build": ("pe_iact_unit.v", "n_known <= ~sparse;", "n_known <= ~SPARSE;", RT11 + RT10,
                      "pass length of a dense-activation layer not latched"),
    "col_tag_only": ("pe_iact_unit.v", "assign arriving_col = sparse ? data_spad_q[DATA_IACT_BITWIDTH +: DATA_IACT_OVERHEAD]",
                     "assign arriving_col = 1'b1 ? data_spad_q[DATA_IACT_BITWIDTH +: DATA_IACT_OVERHEAD]", RT11,
                     "dense activations take the stored tag as column (equal to the index: may survive)"),
}

RUNNER = r'''
import os, sys
import cocotb_test.simulator
src, name, work, tb, seed, isp, wsp, rt = sys.argv[1:9]
hdl = os.environ["HDL"]
sys.path.insert(0, tb)
import test_pe_b as t
sources = [os.path.join(tb, "tb_pe_b.v"), src] + [os.path.join(hdl, f) for f in t.PE_SOURCES if f != name]
cocotb_test.simulator.run(python_search=[tb], verilog_sources=sources, toplevel="tb_pe_b", module="pe_b_tb",
                          sim_build=os.path.join(work, f"i{isp}w{wsp}r{rt}_seed{seed}"), testcase="test_pe_b",
                          parameters={"IACT_SPARSITY_EN": int(isp), "WGHT_SPARSITY_EN": int(wsp),
                                      "TRANS_BITWIDTH_IACT": 24 if isp == "1" else 16, "SPARSITY_RUNTIME_EN": int(rt)},
                          defines={"NO_TRACE": "TRUE", "USE_INTERNAL_PARAMS_PE": "TRUE"},
                          force_compile=True, simulator="icarus", extra_env={"SEED": seed, "LAYERS": "24"})
'''


def run(src, name, work, seed, mode):
    os.makedirs(work, exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", RUNNER, src, name, work, TB_DIR, seed] + [str(m) for m in mode],
                          cwd=REPO, env=dict(os.environ, HDL=HDL, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                          capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    failed = proc.returncode != 0 or "FAIL=0" not in out
    reason = ""
    for line in out.splitlines():
        if "test_pe_b.test_pe_b" in line and "WARNING" in line:
            reason = line.split("test_pe_b.test_pe_b")[-1].split("(simulator")[0].strip().replace(REPO + "/", "./")[:120]
            break
    return failed, reason


def one(name):
    fname, old, new, modes, what = MUTANTS[name]
    text = open(os.path.join(HDL, fname)).read()
    assert text.count(old) == 1, name
    work = os.path.join(WORK, name)
    os.makedirs(work, exist_ok=True)
    src = os.path.join(work, fname)
    open(src, "w").write(text.replace(old, new))
    results = [(mode, seed) + run(src, fname, work, seed, mode) for mode in modes for seed in ("1", "2")]
    caught = [r for r in results if r[2]]
    first = caught[0][3] if caught else ""
    return (f"{name:18s} {'KILLED' if caught else 'SURVIVED'} ({len(caught)}/{len(results)} runs fail) - {what}"
            + (f": {first}" if first else "")), bool(caught)


def main():
    for mode in RT11 + RT10:
        bad, _ = run(os.path.join(HDL, "pe_ctrl.v"), "pe_ctrl.v", os.path.join(WORK, "original"), "1", mode)
        print(f"original {mode}: {'FAILS (unexpected)' if bad else 'passes'}", flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        out = list(pool.map(one, MUTANTS))
    for line, _ in out:
        print(line)
    print(f"{sum(k for _, k in out)}/{len(MUTANTS)} mutants killed")


if __name__ == "__main__":
    main()
