"""mutants.py: is the pe_b test (test/cocotb_pe_b/pe_b_tb.py) strong enough for the step-S3 changes? Each mutant is
hdl/pe_wght_unit.v or hdl/pe_ctrl.v with one deliberate fault (text replacement, written to
test/.temp/s3_mutants/<name>/), compiled with the other pe_b files; the test must fail on every one. Seeds 1 and 2,
12 layers, in the modes the mutant concerns. Prints one line per mutant. hdl/ is never modified.
From the repository root: venv/bin/python doc/experiments/2026-12-02_s3_mixed/mutants.py"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
HDL = os.path.join(REPO, "hdl")
TB_DIR = os.path.join(REPO, "test", "cocotb_pe_b")
WORK = os.path.join(REPO, "test", ".temp", "s3_mutants")
MIXED, SPARSE = ((1, 0),), ((1, 1),)

MUTANTS = {
    "jump_off": ("pe_wght_unit.v", "localparam [0:0]   JUMP   = (WGHT_SPARSITY_EN == 0) && (IACT_SPARSITY_EN != 0);",
                 "localparam [0:0]   JUMP   = 1'b0;", MIXED, "dense weights read in sequence (no column jump)"),
    "start_no_mult": ("pe_wght_unit.v", "JUMP ? DB'(DB'(tok_col_i) * DB'(wpc))", "JUMP ? DB'(tok_col_i)", MIXED,
                      "column start = position, not position x words per column"),
    "direct_read": ("pe_wght_unit.v", "wire           direct    = ~JUMP & ~e_valid & next_ready & can_read;",
                    "wire           direct    = ~e_valid & next_ready & can_read;", MIXED,
                    "token read in its arrival cycle from the stale e_ptr"),
    "no_eptr_load": ("pe_wght_unit.v", "if (SPARSE || JUMP) e_ptr <= next_start;", "if (SPARSE) e_ptr <= next_start;",
                     MIXED, "column start not loaded into E"),
    "count_end": ("pe_ctrl.v", "localparam [0:0] COUNT_END = (CSC_TIMING == 0) && (IACT_SPARSE == 0);",
                  "localparam [0:0] COUNT_END = (CSC_TIMING == 0);", MIXED,
                  "pass end by the dense beat count (N x words per column) with sparse activations"),
    "select_late": ("pe_ctrl.v", "sel_wait     <= COUNT_END ? 2'd2 : 2'd0;", "sel_wait     <= COUNT_END ? 2'd2 : 2'd1;",
                    MIXED + SPARSE, "psum_select one cycle late after a data-driven pass end"),
}

RUNNER = r'''
import os, sys
import cocotb_test.simulator
src, name, work, tb, seed, isp, wsp = sys.argv[1:8]
hdl = os.environ["HDL"]
sys.path.insert(0, tb)
import test_pe_b as t
sources = [os.path.join(tb, "tb_pe_b.v"), src] + [os.path.join(hdl, f) for f in t.PE_SOURCES if f != name]
cocotb_test.simulator.run(python_search=[tb], verilog_sources=sources, toplevel="tb_pe_b", module="pe_b_tb",
                          sim_build=os.path.join(work, f"i{isp}w{wsp}_seed{seed}"), testcase="test_pe_b",
                          parameters={"IACT_SPARSITY_EN": int(isp), "WGHT_SPARSITY_EN": int(wsp),
                                      "TRANS_BITWIDTH_IACT": 24 if isp == "1" else 16},
                          defines={"NO_TRACE": "TRUE", "USE_INTERNAL_PARAMS_PE": "TRUE"},
                          force_compile=True, simulator="icarus", extra_env={"SEED": seed, "LAYERS": "12"})
'''


def run(src, name, work, seed, mode):
    os.makedirs(work, exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", RUNNER, src, name, work, TB_DIR, seed, str(mode[0]), str(mode[1])],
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


def main():
    for mode in MIXED + SPARSE + ((0, 0),):
        bad, _ = run(os.path.join(HDL, "pe_wght_unit.v"), "pe_wght_unit.v", os.path.join(WORK, "original"), "1", mode)
        print(f"original {mode}: {'FAILS (unexpected)' if bad else 'passes'}")
    killed = 0
    for name, (fname, old, new, modes, what) in MUTANTS.items():
        text = open(os.path.join(HDL, fname)).read()
        assert text.count(old) == 1, name
        work = os.path.join(WORK, name)
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, fname)
        open(src, "w").write(text.replace(old, new))
        results = [(mode, seed) + run(src, fname, work, seed, mode) for mode in modes for seed in ("1", "2")]
        caught = [r for r in results if r[2]]
        killed += bool(caught)
        first = caught[0][3] if caught else ""
        print(f"{name:14s} {'KILLED' if caught else 'SURVIVED'} ({len(caught)}/{len(results)} runs fail) - {what}"
              + (f": {first}" if first else ""))
    print(f"{killed}/{len(MUTANTS)} mutants killed")


if __name__ == "__main__":
    main()
