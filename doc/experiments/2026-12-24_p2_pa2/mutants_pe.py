# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P2.4: mutants of the PE with PASS_OVERLAP = 2, each in its own copy of hdl/, src/ and the bench (the repository is
not touched); runs test_two_banks of pe_wght_unit and test_pe_b_overlap[2-...] on every copy. "none" must pass, every other must fail.
  venv/bin/python doc/experiments/2026-12-24_p2_pa2/mutants_pe.py <work directory> [names]"""
import os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
M = os.path.abspath(sys.argv[1])
I, C, B = "hdl/pe_wght_unit.v", "hdl/pe_ctrl.v", "hdl/pe_b.v"
MUT = {
 "none": [],
 "data_same_bank": [(I, "{~wr_bank, cur_ptr}", "{wr_bank, cur_ptr}")],
 "addr_same_bank": [(I, "{~wr_bank, a_addr}", "{wr_bank, a_addr}")],
 "no_swap": [(I, "bank_q <= bank_q ^ fresh;", "bank_q <= bank_q;")],
 "always_swap": [(I, "bank_q <= bank_q ^ fresh;", "bank_q <= ~bank_q;")],
 "fresh_kept": [(I, "bank_q <= bank_q ^ fresh;\n          fresh  <= 1'b0;", "bank_q <= bank_q ^ fresh;")],
 "data_read_waits_for_write": [(I, "run_i & (TWO_BANKS | ~data_spad_we)", "run_i & ~data_spad_we")],
 "addr_read_waits_for_write": [(I, "& (TWO_BANKS | ~addr_spad_we)", "& ~addr_spad_we")],
 "wght_ready_falls": [(C, "wght_ready_o  <= overlap_wght;", "wght_ready_o  <= 1'b0;")],
 "wght_overlap_all_layers": [(C, "(PASS_OVERLAP >= 2) & stream_data[7]", "(PASS_OVERLAP >= 2)")],
 "free_in_wait": [(C, "(state == S_IDLE) | (state == S_SEND));", "(state == S_IDLE) | (state == S_SEND) | (state == S_WAIT));")],
 "free_ignores_readout": [(C, "~psum_enable_i & ((state == S_IDLE)", "((state == S_IDLE)")],
 "free_one_cycle_late": [(C, "((state == S_IDLE) | (state == S_SEND));", "(state == S_IDLE);")],
 "param_not_passed": [(B, ".PSUM_ADDR             (PSUM_ADDR),\n      .PASS_OVERLAP          (PASS_OVERLAP)", ".PSUM_ADDR             (PSUM_ADDR)")],
}
def run(name):
    d = os.path.join(M, name); shutil.rmtree(d, ignore_errors=True); os.makedirs(d + "/test")
    for sub in ("hdl", "src/open_eye", "test/cocotb_pe_b"):
        shutil.copytree(os.path.join(R, sub), os.path.join(d, sub), ignore=shutil.ignore_patterns("__pycache__", "sim_build"))
    for f in ("pyproject.toml", "test/rtl_messages.py"):
        shutil.copy(os.path.join(R, f), os.path.join(d, f))
    for path, a, b in MUT[name]:
        s = open(os.path.join(d, path)).read(); assert s.count(a) == 1, (name, s.count(a)); open(os.path.join(d, path), "w").write(s.replace(a, b))
    env = dict(os.environ, PYTHONPATH=d + "/src"); out = {}
    for t, k in (("test_pe_wght_unit.py", "two_banks"), ("test_pe_b.py", "overlap and 2-i")):
        r = subprocess.run([R + "/venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", k, "test/cocotb_pe_b/" + t],
                           cwd=d, env=env, capture_output=True, text=True)
        open(d + "/" + t + ".log", "w").write(r.stdout + r.stderr)
        out[t] = r.stdout.strip().split("\n")[-1]
    return name, out
names = sys.argv[2:] or list(MUT)
with ThreadPoolExecutor(6) as ex:
    for name, out in ex.map(run, names):
        print(f"{name:26s} wght_unit: {out['test_pe_wght_unit.py']:42s} pe_b: {out['test_pe_b.py']}", flush=True)
