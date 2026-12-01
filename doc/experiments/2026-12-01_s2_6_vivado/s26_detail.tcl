# Step S2.6: block breakdown of the PEs (post-synthesis) and the worst post-route paths through a PE (read only).
set here [file dirname [file normalize [info script]]]
cd $here
open_checkpoint reports/OpenEye_FPGA_synth.dcp
set pe [get_cells {OpenEye_Parallel/gen_x[0].gen_y[0].OpenEye_Cluster/pe_cluster/gen_X[0].gen_Y[0].pe}]
report_utilization -cells $pe -hierarchical -hierarchical_depth 3 -file reports/pe00_hier.txt
close_design
open_checkpoint reports/OpenEye_FPGA_route.dcp
set pecells [get_cells -hierarchical -filter {NAME =~ "*pe_cluster/gen_X*" && IS_PRIMITIVE}]
report_timing -max_paths 10 -nworst 1 -unique_pins -through $pecells -file reports/pe_paths_route.txt
close_design
