"""mutants.py: is test/cocotb_pe_b/pe_mac_unit_tb.py strong enough? Each mutant is hdl/pe_mac_unit.v with one
deliberate fault (text replacement, written to test/.temp/pe_mac_mutants/<name>/); the testbench must fail on every
one. PARALLEL_MACS 2, PSUM_ADDR 8, seeds 1 and 2, all address patterns. Prints one line per mutant.
From the repository root: venv/bin/python doc/experiments/2026-12-01_s2_1_pe_mac_unit/mutants.py"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
HDL = os.path.join(REPO, "hdl")
TB_DIR = os.path.join(REPO, "test", "cocotb_pe_b")
WORK = os.path.join(REPO, "test", ".temp", "pe_mac_mutants")

MUTANTS = {
    # name: (original text, replacement, what it breaks)
    "no_forward_d1": ("wire d1       = v_2 & (a_2 == a_1);", "wire d1       = 1'b0;",
                      "distance 1 (bug #46 case) reads the stale SPad value"),
    "no_forward_d2": ("fwd2_1    <= v_0 & collide;", "fwd2_1    <= 1'b0;",
                      "distance 2 reads nothing (read skipped) instead of the forwarded sum"),
    "d2_before_d1": ("d1 ? sum : (fwd2_1 ? fwd2_data : spad_q)", "fwd2_1 ? fwd2_data : (d1 ? sum : spad_q)",
                     "older value wins when distances 1 and 2 both match"),
    "read_on_collision": ("wire rd_mac   = v_0 & used[a_0] & ~collide;", "wire rd_mac   = v_0 & used[a_0];",
                          "read and write of one address in one cycle (RAM_DP_generic: X)"),
    "no_clear": ("if (clear_i) begin\n            used <= {PSUM_ADDR{1'b0}};",
                 "if (1'b0) begin\n            used <= {PSUM_ADDR{1'b0}};",
                 "the next pass accumulates onto the previous one"),
    "psum_in_all_lanes": ("((p == 0) ? psum_in_q : {DP{1'b0}})", "psum_in_q",
                          "the incoming psum is added once per lane"),
    "ignore_lane_en": ("wire          v_0 = beat_valid_i & beat_lane_en_i[p];", "wire          v_0 = beat_valid_i;",
                       "products of disabled lanes are added"),
    "enable_one_early": ("psum_enable_o <= psum_en_q[EN_DELAY-2];", "psum_enable_o <= psum_en_q[EN_DELAY-3];",
                         "psum_enable_o one cycle before the data"),
    "rd_addr_no_restart": ("rd_addr       <= rd_en_i ? rd_addr + 1'b1 : {AB{1'b0}};",
                           "rd_addr       <= rd_en_i ? rd_addr + 1'b1 : rd_addr;",
                           "a read-out does not start at address 0"),
}

RUNNER = r'''
import os, sys
import cocotb_test.simulator
src, work, tb, seed = sys.argv[1:5]
hdl = os.environ["HDL"]
sources = [src] + [os.path.join(hdl, f) for f in ("SPad_DP.v", "RAM_DP.v", "RAM_DP_generic.v", "multiplier.v",
                                                  "adder.v", "adder_tree.v")]
cocotb_test.simulator.run(python_search=[tb], verilog_sources=sources, toplevel="pe_mac_unit", module="pe_mac_unit_tb",
                          sim_build=os.path.join(work, "seed" + seed), testcase="test_random",
                          parameters={"PARALLEL_MACS": 2, "PSUM_ADDR": 8}, force_compile=True, simulator="icarus",
                          extra_env={"SEED": seed, "PASSES": "40"})
'''


def run(src, work, seed):
    os.makedirs(work, exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", RUNNER, src, work, TB_DIR, seed], cwd=REPO,
                          env=dict(os.environ, HDL=HDL, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                          capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    failed = proc.returncode != 0 or "FAIL=0" not in out
    reason = ""
    for line in out.splitlines():
        if "cycle " in line and ("expected" in line or "resolvable" in line):
            reason = line.split("WARNING")[-1].strip()[:110]
            break
        if "R/W collision" in line and not reason:
            reason = "RAM_DP_generic: R/W collision"
    return failed, reason


def main():
    original = open(os.path.join(HDL, "pe_mac_unit.v")).read()
    ok, _ = run(os.path.join(HDL, "pe_mac_unit.v"), os.path.join(WORK, "original"), "1")
    print(f"original: {'FAILS (unexpected)' if ok else 'passes'}")
    killed = 0
    for name, (old, new, what) in MUTANTS.items():
        assert original.count(old) == 1, name
        work = os.path.join(WORK, name)
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, "pe_mac_unit.v")
        with open(src, "w") as f:
            f.write(original.replace(old, new))
        results = [run(src, work, seed) for seed in ("1", "2")]
        caught = any(r[0] for r in results)
        killed += caught
        reason = next((r[1] for r in results if r[1]), "")
        print(f"{name}: {'caught' if caught else 'NOT CAUGHT'} ({what}) {reason}")
    print(f"{killed} / {len(MUTANTS)} mutants caught")


if __name__ == "__main__":
    main()
