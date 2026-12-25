# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P2.1: mutants of the PE with PASS_OVERLAP = 1, each in its own copy of hdl/, src/ and the bench (the repository is
not touched); runs test_two_banks and test_pe_b_overlap on every copy. "none" must pass, every other must fail.
  venv/bin/python doc/experiments/2026-12-23_p2_pa1/mutants_pe.py <work directory> [names]"""
import os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
M = os.path.abspath(sys.argv[1])
I, C, B = "hdl/pe_iact_unit.v", "hdl/pe_ctrl.v", "hdl/pe_b.v"
MUT = {
 "none": [],
 "read_same_bank": [(I, "{~wr_bank, rd_now", "{wr_bank, rd_now")],
 "no_swap": [(I, "else if (load_clear_i) wr_bank <= ~wr_bank;", "")],
 "swap_at_pass_start": [(I, "else if (load_clear_i) wr_bank <= ~wr_bank;", "else if (pass_start_i) wr_bank <= ~wr_bank;")],
 "count_not_latched": [(I, "else if (load_clear_i) words_q <= data_words_o;", "else words_q <= data_words_o;")],
 "count_4_bits": [(I, "else if (load_clear_i) words_q <= data_words_o;", "else if (load_clear_i) words_q <= data_words_o & 15;")],
 "read_waits_for_write": [(I, "& (TWO_BANKS | ~data_spad_we)", "& ~data_spad_we")],
 "overlap_all_layers": [(C, "(PASS_OVERLAP != 0) & stream_data[7]", "(PASS_OVERLAP != 0)")],
 "iact_ready_falls_run": [(C, "dense_beats   <= n_pass * wpc;\n            iact_ready_o  <= overlap;", "dense_beats   <= n_pass * wpc;\n            iact_ready_o  <= 1'b0;")],
 "iact_ready_falls_empty": [(C, "hold          <= EMPTY_PASS_HOLD;\n            iact_ready_o  <= overlap;", "hold          <= EMPTY_PASS_HOLD;\n            iact_ready_o  <= 1'b0;")],
 "wght_ready_falls_empty": [(C, "wght_ready_o  <= overlap;", "wght_ready_o  <= 1'b0;")],
 "wght_ready_stays_run": [(C, "iact_ready_o  <= overlap;\n            wght_ready_o  <= 1'b0;", "iact_ready_o  <= overlap;\n            wght_ready_o  <= overlap;")],
}
def run(name):
    d = os.path.join(M, name); shutil.rmtree(d, ignore_errors=True); os.makedirs(d + "/test")
    for sub in ("hdl", "src/open_eye", "test/cocotb_pe_b"):
        shutil.copytree(os.path.join(R, sub), os.path.join(d, sub), ignore=shutil.ignore_patterns("__pycache__", "sim_build"))
    for f in ("pyproject.toml",):
        shutil.copy(os.path.join(R, f), d)
    for path, a, b in MUT[name]:
        s = open(os.path.join(d, path)).read(); assert s.count(a) == 1, (name, s.count(a)); open(os.path.join(d, path), "w").write(s.replace(a, b))
    env = dict(os.environ, PYTHONPATH=d + "/src"); out = {}
    for t, k in (("test_pe_iact_unit.py", "two_banks and (1-24 or 0-16)"), ("test_pe_b.py", "overlap and (1] or 2] or 3])")):
        r = subprocess.run([R + "/venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", k if "[" not in k and "]" not in k else "overlap", "test/cocotb_pe_b/" + t],
                           cwd=d, env=env, capture_output=True, text=True)
        open(d + "/" + t + ".log", "w").write(r.stdout + r.stderr)
        out[t] = r.stdout.strip().split("\n")[-1]
    return name, out
names = sys.argv[2:] or list(MUT)
with ThreadPoolExecutor(6) as ex:
    for name, out in ex.map(run, names):
        print(f"{name:26s} iact_unit: {out['test_pe_iact_unit.py']:42s} pe_b: {out['test_pe_b.py']}", flush=True)
