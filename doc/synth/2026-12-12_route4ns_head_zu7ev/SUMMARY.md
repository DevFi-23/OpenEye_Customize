# Vivado place and route of the default build at dev HEAD: 2026-12-12, xczu7ev-ffvc1156-2-e, 4 ns

Run with Vivado 2024.2 (win64): `synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl`, batch mode from WSL, on its own
(23 min synthesis + place and route, then `s26_detail.tcl` for the PE breakdown and worst PE paths). Exported with
`tools/export_vivado.py --clock-ns 4 --name head_2026-12-12` from `dev` at `dfb3e3c` (RTL last changed in `71e44a5`,
no `hdl/*.v` change in the working tree): baseline configuration, (IACT_SPARSITY_EN, WGHT_SPARSITY_EN) = (1, 1).
Script: `vivado_run.sh` (same flow as `doc/experiments/2026-12-07_bug27/vivado27.sh`). Made for `hdl/README.md`.

Result: identical, number for number, to `2026-12-07_route4ns_bug27_zu7ev` (same RTL), so the flow is reproducible.

| | 2026-12-07 bug27 | **this run** |
|---|---:|---:|
| WNS post-synthesis / post-route (ns, 4 ns clock) | 0.172 / 0.152 | **0.172 / 0.152** (fmax ~259.9 MHz) |
| WHS post-route (ns) | | **0.009** (0 failing of 140,874 endpoints) |
| CLB LUT post-synthesis / post-route | 60,859 / 59,217 | **60,859 / 59,217** (25.7 % of ZU7EV) |
| of which LUT as memory (post-route) | 2,572 | 2,572 |
| FF post-synthesis / post-route | 41,555 / 41,594 | **41,555 / 41,594** (9.0 %) |
| CARRY8 (post-route) | 3,007 | 3,007 |
| Block RAM tile / URAM / DSP (post-route) | 188 / 12 / 4 | **188 / 12 / 4** (60.3 % / 12.5 % / 0.2 %) |
| 48 PEs post-synthesis: LUT sum (per PE mean, min-max) | 47,842 (997, 958-2273) | 47,842 (997, 958-2273) |
| 48 PEs post-synthesis: FF sum (per PE mean, min-max) | 33,708 (702, 701-749) | 33,708 (702, 701-749) |
| rest of the design post-synthesis: LUT / FF | 13,017 / 7,847 | 13,017 / 7,847 |
| ERROR / CRITICAL WARNING / WARNING | 0 / 1* / 308 | 0 / 1* / 308 |

\* [Vivado 12-4439] from the read-only `report_timing -through` of `s26_detail.tcl`, not from the design.

Where the resources are (post-synthesis hierarchy, `utilization_hier.txt`):

- BRAM: 8 psum buffers x 18 BRAM36 = 144, 4 iact_stream_constructor RAMs x 5 = 20, 48 PE psum SPads x 1 BRAM18 = 24
  BRAM36 equivalent; total 188.
- URAM: `wght_buffer` 8, `BUFFER_A` (iact layer buffer, 4 cells) 4.
- DSP: the 4 used `quantization_unit` lanes (WRITEBACK_WORDS = 4); PE multipliers are LUTs (USE_DSP = 0).
- LUT: OpenEye_Parallel 48,488 (the 48 PEs ~80 % of the design), psum_pipeline 4,050, router_configurator 2,261,
  dma_storage 2,168, each iact_stream_constructor ~600.

Worst path post-route (slack +0.152 ns, 2 logic levels LUT4 + LUT6, 91.5 % route): from
`gen_x[1].gen_y[1]...gen_X[3].gen_Y[1].pe/ctrl/stream_data_reg[20]` to
`gen_x[0].gen_y[0]...gen_X[0].gen_Y[0].pe/iact_unit/n_q_reg[2]`. Every PE gets the same three configuration words,
so Vivado merges the 48 `stream_data` copies; one LUT4 (fan-out 48) computes the shared part of `n_q` (iact token
count) and drives all 48 PEs across the die (2.646 ns of wire). The same sharing is why one PE shows 2,273 LUT.
First place to look for a higher clock: register the decoded configuration per cluster / keep the duplicated
registers (no change made).
