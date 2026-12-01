| | fix51 | default | pe_b |
|---|---:|---:|---:|
| WNS post-synthesis / post-route (ns, 4 ns clock) | 0.21 / 0.114 | 0.21 / 0.114 | 0.21 / 0.046 |
| CLB LUT post-synthesis / post-route | 61,956 / 59,933 | 61,956 / 59,933 | 61,255 / 59,698 |
| of which LUT as memory (post-route) | 2,562 | 2,562 | 2,562 |
| FF post-synthesis / post-route | 39,527 / 39,568 | 39,527 / 39,568 | 41,546 / 41,547 |
| CARRY8 (post-route) | 3,248 | 3,248 | 3,008 |
| Block RAM tile / URAM / DSP (post-route) | 188 / 12 / 4 | 188 / 12 / 4 | 188 / 12 / 4 |
| WARNING / CRITICAL WARNING | 310 / 0 | 310 / 0 | 306 / 0 |
| 48 PEs post-synthesis: LUT sum (per PE mean, min-max) | 48,769 (1016, 993-1427) | 48,769 (1016, 993-1427) | 48,035 (1001, 976-1604) |
| 48 PEs post-synthesis: LUTRAM sum (per PE mean, min-max) | 2,304 (48, 48-48) | 2,304 (48, 48-48) | 2,304 (48, 48-48) |
| 48 PEs post-synthesis: FF sum (per PE mean, min-max) | 31,692 (660, 659-707) | 31,692 (660, 659-707) | 33,711 (702, 701-752) |
| 48 PEs post-synthesis: RAMB18 sum (per PE mean, min-max) | 48 (1, 1-1) | 48 (1, 1-1) | 48 (1, 1-1) |
| 48 PEs post-synthesis: RAMB36 sum (per PE mean, min-max) | 0 (0, 0-0) | 0 (0, 0-0) | 0 (0, 0-0) |
| rest of the design post-synthesis: LUT / FF | 13,187 / 7,835 | 13,187 / 7,835 | 13,220 / 7,835 |
| PE instances found | 48 | 48 | 48 |
