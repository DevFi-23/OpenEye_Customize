| | bug27 | pa1 | pa2 |
|---|---:|---:|---:|
| WNS post-synthesis / post-route (ns, 4 ns clock) | 0.172 / 0.152 | 0.209 / 0.086 | 0.209 / 0.107 |
| CLB LUT post-synthesis / post-route | 60,859 / 59,217 | 59,824 / 58,576 | 60,135 / 58,940 |
| of which LUT as memory (post-route) | 2,572 | 2,572 | 3,148 |
| FF post-synthesis / post-route | 41,555 / 41,594 | 41,005 / 41,043 | 41,106 / 41,151 |
| CARRY8 (post-route) | 3,007 | 3,004 | 3,004 |
| Block RAM tile / URAM / DSP (post-route) | 188 / 12 / 4 | 188 / 12 / 4 | 188 / 12 / 4 |
| WARNING / CRITICAL WARNING | 308 / 1 | 307 / 0 | 307 / 1 |
| 48 PEs post-synthesis: LUT sum (per PE mean, min-max) | 47,842 (997, 958-2273) | 46,559 (970, 951-1331) | 46,865 (976, 957-1338) |
| 48 PEs post-synthesis: LUTRAM sum (per PE mean, min-max) | 2,304 (48, 48-48) | 1,920 (40, 40-40) | 2,496 (52, 52-52) |
| 48 PEs post-synthesis: FF sum (per PE mean, min-max) | 33,708 (702, 701-749) | 33,127 (690, 689-732) | 33,223 (692, 691-734) |
| 48 PEs post-synthesis: RAMB18 sum (per PE mean, min-max) | 48 (1, 1-1) | 48 (1, 1-1) | 48 (1, 1-1) |
| 48 PEs post-synthesis: RAMB36 sum (per PE mean, min-max) | 0 (0, 0-0) | 0 (0, 0-0) | 0 (0, 0-0) |
| rest of the design post-synthesis: LUT / FF | 13,017 / 7,847 | 13,265 / 7,878 | 13,270 / 7,883 |
| PE instances found | 48 | 48 | 48 |
