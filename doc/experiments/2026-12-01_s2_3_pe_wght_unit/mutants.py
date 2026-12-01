"""mutants.py: is test/cocotb_pe_b/pe_wght_unit_tb.py strong enough? Each mutant is hdl/pe_wght_unit.v with one
deliberate fault (text replacement, written to test/.temp/pe_wght_mutants/<name>/); the testbench must fail on every
one. CSC (WGHT_SPARSITY_EN 1, with raw passes) and dense (0), seeds 1 and 2, 50 passes each; a mutant of one mode only
is run in that mode. Prints one line per mutant.
From the repository root: venv/bin/python doc/experiments/2026-12-01_s2_3_pe_wght_unit/mutants.py"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
HDL = os.path.join(REPO, "hdl")
TB_DIR = os.path.join(REPO, "test", "cocotb_pe_b")
WORK = os.path.join(REPO, "test", ".temp", "pe_wght_mutants")
BOTH, SPARSE, DENSE = ((1,), (0,)), ((1,),), ((0,),)

MUTANTS = {
    # name: (original text, replacement, modes, what it breaks)
    "no_shortcut": ("wire          in_known   = in_col0 | (before_ok & (tok_col_i == before_col + 1'b1));",
                    "wire          in_known   = in_col0;", SPARSE,
                    "every column after the first needs two address reads (idle cycles after 1-word columns)"),
    "start_off_by_one": ("wire [DB-1:0] in_start   = in_col0 ? {DB{1'b0}} : before_end;",
                         "wire [DB-1:0] in_start   = in_col0 ? {DB{1'b0}} : before_end + 1'b1;", SPARSE,
                         "a following column starts one word late"),
    "late_read_result": ("wire          has_end   = f_has_end | rd_end_1;", "wire          has_end   = f_has_end;",
                         SPARSE, "the end pointer is used a cycle after it arrives (idle cycles)"),
    "base_no_reset": ("wire [PB-1:0] base_now = m_first ? {PB{1'b0}} : base;", "wire [PB-1:0] base_now = base;",
                      SPARSE, "the filter position is not reset at a new column"),
    "ignore_overhead": ("assign addr = base_now + oh;", "assign addr = base_now;", SPARSE,
                        "skipped zeros are not counted in lane 0"),
    "dense_no_lane": ("wire [FW-1:0] filter = FW'(m_k) * FW'(PARALLEL_MACS) + FW'(p);",
                      "wire [FW-1:0] filter = FW'(m_k) * FW'(PARALLEL_MACS);", DENSE, "dense lane 1 gets lane 0's filter"),
    "dense_all_lanes": ("assign beat_lane_en_o[p] = (filter < FW'(cfg_m0_i));", "assign beat_lane_en_o[p] = 1'b1;",
                        DENSE, "the padding lane of an odd M0 is enabled"),
    "no_direct": ("wire           direct    = ~e_valid & next_ready & can_read;", "wire           direct    = 1'b0;",
                  BOTH, "a column is read a cycle after it is known (dense first beat +3)"),
    "final_late": ("wire           cur_final = SPARSE ? (cur_ptr + 1'b1 == cur_end) : (cur_k == wpc - 1'b1);",
                   "wire           cur_final = SPARSE ? (cur_ptr + 2'd2 == cur_end) : (cur_k == wpc);", BOTH,
                   "one word too many per column"),
    "last_every_column": ("m_last       <= issue & cur_final & cur_last;", "m_last       <= issue & cur_final;", BOTH,
                          "last_beat_o at the end of every column"),
    "done_early": ("done_o <= pass_active & last_seen & f_empty & ~e_valid & ~issue & ~take;",
                   "done_o <= pass_active & last_seen;", BOTH, "done_o before the last beat"),
}

RUNNER = r'''
import os, sys
import cocotb_test.simulator
src, work, tb, seed, sparse = sys.argv[1:6]
hdl = os.environ["HDL"]
sources = [src] + [os.path.join(hdl, f) for f in ("data_pipeline_wght.v", "SPad_SP.v", "RAM_SP.v", "RAM_SP_generic.v")]
cocotb_test.simulator.run(python_search=[tb], verilog_sources=sources, toplevel="pe_wght_unit", module="pe_wght_unit_tb",
                          sim_build=os.path.join(work, f"s{sparse}_seed{seed}"), testcase="test_random",
                          parameters={"WGHT_SPARSITY_EN": int(sparse), "PARALLEL_MACS": 2, "WGHT_DATA_ADDR": 192,
                                      "WGHT_ADDR_ADDR": 64, "PSUM_ADDR": 32},
                          force_compile=True, simulator="icarus", extra_env={"SEED": seed, "PASSES": "50"})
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
        if "pass " in line and ("expected" in line or "allowed" in line or "never" in line or "last_beat" in line
                                or "done_o" in line):
            reason = line.split("WARNING")[-1].split("(simulator")[0].strip().replace(REPO + "/", "./")[:120]
            break
    return failed, reason


def main():
    original = open(os.path.join(HDL, "pe_wght_unit.v")).read()
    for (sparse,) in BOTH:
        bad, _ = run(os.path.join(HDL, "pe_wght_unit.v"), os.path.join(WORK, "original"), "1", sparse)
        print(f"original (sparse {sparse}): {'FAILS (unexpected)' if bad else 'passes'}")
    killed = 0
    for name, (old, new, modes, what) in MUTANTS.items():
        assert original.count(old) == 1, name
        work = os.path.join(WORK, name)
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, "pe_wght_unit.v")
        with open(src, "w") as f:
            f.write(original.replace(old, new))
        results = [run(src, work, seed, sparse) for (sparse,) in modes for seed in ("1", "2")]
        caught = any(r[0] for r in results)
        killed += caught
        reason = next((r[1] for r in results if r[1]), "")
        print(f"{name}: {'caught' if caught else 'NOT CAUGHT'} ({what}) {reason}")
    print(f"{killed} / {len(MUTANTS)} mutants caught")


if __name__ == "__main__":
    main()
