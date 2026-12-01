"""mutants.py: is the side-by-side test (test/cocotb_pe_b/pe_equiv_tb.py) strong enough for pe_ctrl? Each mutant is
hdl/pe_ctrl.v with one deliberate fault (text replacement, written to test/.temp/pe_ctrl_mutants/<name>/, compiled
with the other pe_b files and PE.v); the test must fail on every one. Sparse seeds 1 and 2, dense seeds 4 and 5 (no
PE.v defect in these), 12 layers each; a mutant of one mode only is run in that mode. Prints one line per mutant.
From the repository root: venv/bin/python doc/experiments/2026-12-01_s2_4_pe_b/mutants.py"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
HDL = os.path.join(REPO, "hdl")
TB_DIR = os.path.join(REPO, "test", "cocotb_pe_b")
WORK = os.path.join(REPO, "test", ".temp", "pe_ctrl_mutants")
SPARSE, DENSE = ((1, ("1", "2")),), ((0, ("4", "5")),)
BOTH = SPARSE + DENSE

MUTANTS = {
    "csc_start_early": ("(CSC ? (cnt < CW'(4)) : (cnt < CW'(1)))", "(CSC ? (cnt < CW'(3)) : (cnt < CW'(1)))", SPARSE,
                        "CSC first beat one cycle early"),
    "dense_start_late": ("(CSC ? (cnt < CW'(4)) : (cnt < CW'(1)))", "(CSC ? (cnt < CW'(4)) : (cnt < CW'(2)))", DENSE,
                         "dense first beat one cycle late"),
    "dense_wait_early": (": ((cnt == dense_beats - 1'b1)", ": ((cnt == dense_beats - 2'd2)", DENSE,
                         "dense WAIT (ready) one cycle early"),
    "dense_select_early": ("sel_wait     <= CSC ? 2'd0 : 2'd2;", "sel_wait     <= CSC ? 2'd0 : 2'd1;", DENSE,
                           "dense psum_select one cycle early"),
    "no_early_iact_ready": ("if (CSC && read_last_word_i) iact_ready_o <= 1'b1;", "", SPARSE,
                            "PE.v's early iact ready (last stored weight word) not repeated"),
    "empty_hold_15": ("localparam [4:0] EMPTY_PASS_HOLD = 5'd16;", "localparam [4:0] EMPTY_PASS_HOLD = 5'd15;", SPARSE,
                      "an empty pass raises its ready signals a cycle early"),
    "no_compute_pending": ("else if (compute_i) compute_pending <= 1'b1;", "else if (compute_i) compute_pending <= 1'b0;",
                           BOTH, "a compute_i during the read-out is lost"),
    "no_clear": ("assign clear_used_o = idle;", "assign clear_used_o = 1'b0;", BOTH,
                 "psums of a pass add to the previous pass's"),
    "select_high_in_run": ("            psum_select_o <= 1'b0;", "            psum_select_o <= 1'b1;", BOTH,
                           "psum_ready stays high while computing"),
}

RUNNER = r'''
import os, sys
import cocotb_test.simulator
src, work, tb, seed, sparse = sys.argv[1:6]
hdl = os.environ["HDL"]
sys.path.insert(0, tb)
import test_pe_equiv as t
sources = [os.path.join(tb, "tb_pe_equiv.v"), src] + [os.path.join(hdl, f) for f in t.PE_SOURCES if f != "pe_ctrl.v"]
cocotb_test.simulator.run(python_search=[tb], verilog_sources=sources, toplevel="tb_pe_equiv", module="pe_equiv_tb",
                          sim_build=os.path.join(work, f"s{sparse}_seed{seed}"), testcase="test_equiv",
                          parameters={"SPARSITY_EN": int(sparse), "TRANS_BITWIDTH_IACT": 24 if sparse == "1" else 16},
                          defines={"NO_TRACE": "TRUE", "USE_INTERNAL_PARAMS_PE": "TRUE"},
                          force_compile=True, simulator="icarus", extra_env={"SEED": seed, "LAYERS": "12"})
'''


def run(src, work, seed, sparse):
    os.makedirs(work, exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", RUNNER, src, work, TB_DIR, seed, str(sparse)], cwd=REPO,
                          env=dict(os.environ, HDL=HDL, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                          capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    failed = proc.returncode != 0 or "FAIL=0" not in out
    reason = ""
    for line in out.splitlines():
        if "test_equiv.test_equiv" in line and "WARNING" in line:
            reason = line.split("test_equiv.test_equiv")[-1].split("(simulator")[0].strip().replace(REPO + "/", "./")[:120]
            break
    return failed, reason


def main():
    original = open(os.path.join(HDL, "pe_ctrl.v")).read()
    for sparse, seeds in BOTH:
        bad, _ = run(os.path.join(HDL, "pe_ctrl.v"), os.path.join(WORK, "original"), seeds[0], sparse)
        print(f"original (sparse {sparse}): {'FAILS (unexpected)' if bad else 'passes'}")
    killed = 0
    for name, (old, new, modes, what) in MUTANTS.items():
        assert original.count(old) >= 1, name
        work = os.path.join(WORK, name)
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, "pe_ctrl.v")
        with open(src, "w") as f:
            f.write(original.replace(old, new, 1))
        results = [run(src, work, seed, sparse) for sparse, seeds in modes for seed in seeds]
        caught = any(r[0] for r in results)
        killed += caught
        reason = next((r[1] for r in results if r[1]), "")
        print(f"{name}: {'caught' if caught else 'NOT CAUGHT'} ({what}) {reason}")
    print(f"{killed} / {len(MUTANTS)} mutants caught")


if __name__ == "__main__":
    main()
