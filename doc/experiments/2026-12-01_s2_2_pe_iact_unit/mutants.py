"""mutants.py: is test/cocotb_pe_b/pe_iact_unit_tb.py strong enough? Each mutant is hdl/pe_iact_unit.v with one
deliberate fault (text replacement, written to test/.temp/pe_iact_mutants/<name>/); the testbench must fail on every
one. Sparse (TRANS_BITWIDTH_IACT 24) and dense (16), seeds 1 and 2, 60 passes each; a mutant of one mode only is run
in that mode. Prints one line per mutant.
From the repository root: venv/bin/python doc/experiments/2026-12-01_s2_2_pe_iact_unit/mutants.py"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
HDL = os.path.join(REPO, "hdl")
TB_DIR = os.path.join(REPO, "test", "cocotb_pe_b")
WORK = os.path.join(REPO, "test", ".temp", "pe_iact_mutants")
BOTH, SPARSE, DENSE = ((1, 24), (0, 16)), ((1, 24),), ((0, 16),)

MUTANTS = {
    # name: (original text, replacement, modes, what it breaks)
    # Two protections against a stale N (the pass_start cycle masks n_known, and n_known is cleared at the end of a
    # pass); removing one alone changes nothing, so this mutant removes both (the fault first found in the test).
    "stale_n": ([("wire          known   = n_known & ~pass_start_i;", "wire          known   = n_known;"),
                 ("          active  <= 1'b0;\n          n_known <= 1'b0;\n", "          active  <= 1'b0;\n")], None,
                BOTH, "the pass_start cycle uses the previous pass's N"),
    "no_bypass": ("assign tok_valid_o = (occ != 2'd0) | inflight;", "assign tok_valid_o = (occ != 2'd0);", BOTH,
                  "a token waits one cycle in the FIFO (first token late, gaps)"),
    "credit_3": ("({1'b0, occ} + {2'b0, inflight} < 3'd2)", "({1'b0, occ} + {2'b0, inflight} < 3'd3)", BOTH,
                 "reads issued without room: the FIFO overflows under backpressure"),
    "last_off_by_one": ("(inflight_idx == n_q - 1'b1)", "(inflight_idx == n_q - 2'd2)", BOTH,
                        "tok_last one token early"),
    "dense_col_zero": ("assign arriving_col = inflight_idx[DATA_IACT_OVERHEAD-1:0];",
                       "assign arriving_col = {DATA_IACT_OVERHEAD{1'b0}};", DENSE, "dense column index lost"),
    "sparse_n_dense": ("(SPARSE ? {{(NW-ADDR_DATA){1'b0}}, addr_spad_q} : dense_n)", "dense_n", SPARSE,
                       "sparse N = C0 x addr max (zeros counted)"),
    "rd_ptr_no_reset": ("wire [NW-1:0] rd_now  = pass_start_i ? {NW{1'b0}} : rd_ptr;",
                        "wire [NW-1:0] rd_now  = rd_ptr;", BOTH, "the next pass starts reading where the last ended"),
    "fifo_keep_head": ("{1'b1, 1'b1, 2'd1}: begin fifo_0 <= arriving;", "{1'b1, 1'b1, 2'd1}: begin fifo_0 <= fifo_0;",
                       BOTH, "push and pop with one entry stored keeps the old head (token repeated / lost)"),
    "never_idle": ("          active  <= 1'b0;\n          n_known", "          active  <= 1'b1;\n          n_known", BOTH,
                   "busy_o never falls (the next pass_start is refused)"),
}

RUNNER = r'''
import os, sys
import cocotb_test.simulator
src, work, tb, seed, sparse, trans = sys.argv[1:7]
hdl = os.environ["HDL"]
sources = [src] + [os.path.join(hdl, f) for f in ("data_pipeline_iact.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v")]
cocotb_test.simulator.run(python_search=[tb], verilog_sources=sources, toplevel="pe_iact_unit", module="pe_iact_unit_tb",
                          sim_build=os.path.join(work, f"s{sparse}_seed{seed}"), testcase="test_random",
                          parameters={"IACT_SPARSITY_EN": int(sparse), "TRANS_BITWIDTH_IACT": int(trans)},
                          force_compile=True, simulator="icarus", extra_env={"SEED": seed, "PASSES": "60"})
'''


def run(src, work, seed, sparse, trans):
    os.makedirs(work, exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", RUNNER, src, work, TB_DIR, seed, str(sparse), str(trans)], cwd=REPO,
                          env=dict(os.environ, HDL=HDL, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                          capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    failed = proc.returncode != 0 or "FAIL=0" not in out
    reason = ""
    for line in out.splitlines():
        if ("pass " in line and ("expected" in line or "busy_o" in line)) or "fatal" in line.lower():
            reason = line.split("WARNING")[-1].split("(simulator")[0].strip().replace(REPO + "/", "./")[:120]
            break
    return failed, reason


def main():
    original = open(os.path.join(HDL, "pe_iact_unit.v")).read()
    for sparse, trans in BOTH:
        bad, _ = run(os.path.join(HDL, "pe_iact_unit.v"), os.path.join(WORK, "original"), "1", sparse, trans)
        print(f"original (sparse {sparse}): {'FAILS (unexpected)' if bad else 'passes'}")
    killed = 0
    for name, (old, new, modes, what) in MUTANTS.items():
        edits = old if new is None else [(old, new)]
        text = original
        for o, n in edits:
            assert text.count(o) == 1, name
            text = text.replace(o, n)
        work = os.path.join(WORK, name)
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, "pe_iact_unit.v")
        with open(src, "w") as f:
            f.write(text)
        results = [run(src, work, seed, sparse, trans) for sparse, trans in modes for seed in ("1", "2")]
        caught = any(r[0] for r in results)
        killed += caught
        reason = next((r[1] for r in results if r[1]), "")
        print(f"{name}: {'caught' if caught else 'NOT CAUGHT'} ({what}) {reason}")
    print(f"{killed} / {len(MUTANTS)} mutants caught")


if __name__ == "__main__":
    main()
