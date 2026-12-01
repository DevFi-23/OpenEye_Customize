# Vivado place and route of the default build (PE.v) at 6e61211: 2026-12-01, xczu7ev-ffvc1156-2-e, clock 4 ns

Same flow as `2026-11-22_route4ns_fix51_zu7ev` (`tools/export_vivado.py --clock-ns 4 --name s26_pe_default`, 17 min),
run right after `2026-12-01_route4ns_peb_zu7ev` as its reference. Since fix51 the default build gained the step S1
parameters (IACT_SPARSITY_EN / WGHT_SPARSITY_EN, equal to SPARSITY_EN) and the unused pe_* files (step S2).

Every number is identical to fix51 (`doc/experiments/2026-12-01_s2_6_vivado/compare.md`): 0 ERROR / 0 CRITICAL,
310 warnings, WNS +0.210 / +0.114 ns, LUT 61,956 / 59,933, FF 39,527 / 39,568, BRAM 188 / URAM 12 / DSP 4, the same
worst path (psum_pipeline psum buffer address -> psum BRAM). So step S1 and the new files change nothing in the
default netlist; fix51 stays the hardware baseline of the PE.v build.
