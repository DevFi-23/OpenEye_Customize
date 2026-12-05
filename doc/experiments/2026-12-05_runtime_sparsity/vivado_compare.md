| | peb11 | mixed10 | dense00 | fixed01 | runtime |
|---|---:|---:|---:|---:|---:|
| WNS post-synthesis / post-route (ns, 4 ns clock) | 0.21 / 0.046 | 0.207 / 0.086 | 0.209 / 0.126 | 0.208 / 0.029 | 0.172 / 0.004 |
| CLB LUT post-synthesis / post-route | 61,255 / 59,698 | 47,971 / 46,636 | 45,154 / 43,944 | 58,978 / 57,539 | 68,046 / 66,208 |
| of which LUT as memory (post-route) | 2,562 | 2,177 | 1,985 | 2,370 | 2,562 |
| FF post-synthesis / post-route | 41,546 / 41,547 | 32,372 / 32,481 | 30,627 / 30,743 | 39,690 / 39,727 | 43,027 / 43,130 |
| CARRY8 (post-route) | 3,008 | 1,948 | 2,091 | 3,008 | 3,343 |
| Block RAM tile / URAM / DSP (post-route) | 188 / 12 / 4 | 188 / 10 / 4 | 184 / 10 / 4 | 184 / 12 / 4 | 188 / 12 / 4 |
| WARNING / CRITICAL WARNING | 306 / 0 | 307 / 0 | 299 / 0 | 299 / 0 | 308 / 1 |
| 48 PEs post-synthesis: LUT sum (per PE mean, min-max) | 48,035 (1001, 976-1604) | 35,055 (730, 680-1633) | 33,033 (688, 627-2795) | 46,606 (971, 935-1964) | 55,360 (1153, 1063-4067) |
| 48 PEs post-synthesis: LUTRAM sum (per PE mean, min-max) | 2,304 (48, 48-48) | 1,920 (40, 40-40) | 1,536 (32, 32-32) | 1,920 (40, 40-40) | 2,304 (48, 48-48) |
| 48 PEs post-synthesis: FF sum (per PE mean, min-max) | 33,711 (702, 701-752) | 24,729 (515, 513-543) | 23,002 (479, 478-508) | 31,877 (664, 663-704) | 35,198 (733, 731-803) |
| 48 PEs post-synthesis: RAMB18 sum (per PE mean, min-max) | 48 (1, 1-1) | 48 (1, 1-1) | 48 (1, 1-1) | 48 (1, 1-1) | 48 (1, 1-1) |
| 48 PEs post-synthesis: RAMB36 sum (per PE mean, min-max) | 0 (0, 0-0) | 0 (0, 0-0) | 0 (0, 0-0) | 0 (0, 0-0) | 0 (0, 0-0) |
| rest of the design post-synthesis: LUT / FF | 13,220 / 7,835 | 12,916 / 7,643 | 12,121 / 7,625 | 12,372 / 7,813 | 12,686 / 7,829 |
| PE instances found | 48 | 48 | 48 | 48 | 48 |
