"""D9 (doc/experiments/2026-12-21_nm0_p1.md section 10): the profiles of d9_rtl.sh, flag unset, against the flag-on
profiles of P1.5 (every number of profile.json but its config), and w95_ft default against dense. From the repository
root: python3 doc/experiments/2026-12-21_nm0_p1/d9_compare.py"""
import json
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


def flat(o, path=""):
    if isinstance(o, (dict, list)):
        for k, v in (o.items() if isinstance(o, dict) else enumerate(o)):
            yield from flat(v, "%s/%s" % (path, k))
    else:
        yield path, o


bad = 0
for n in ("base", "nm50_ft", "nm25_sr"):
    a, b = load("d9_rtl/%s_default.json" % n), load("p15_rtl/%s_on_0.json" % n)
    a, b = ({k: v for k, v in flat(p) if not k.startswith("/config")} for p in (a, b))
    diff = [k for k in set(a) | set(b) if a.get(k) != b.get(k)]
    bad += len(diff)
    print("%s: flag unset (2026-12-23) against longest (P1.5): %d values, %d different" % (n, len(a), len(diff)))
for n in ("w95_ft_dense", "w95_ft_default", "w90_ft_default"):
    p = load("d9_rtl/%s.json" % n)
    print("%-15s total %7d  load_wght %6d  compute %6d" % (n, p["total_cycles"], p["phases"]["load_wght"]["cycles"],
                                                          p["phases"]["compute"]["cycles"]))
sys.exit(bool(bad))
