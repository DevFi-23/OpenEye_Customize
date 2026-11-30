# ram_pe.tcl: which memories of one PE map to which primitive, on the routed checkpoint of the hardware baseline
# 2026-11-22 (fix51, xczu7ev, 4 ns). Read-only: opens the checkpoint, reports, exits. Run in batch from the checkpoint
# folder:  vivado.bat -mode batch -nojournal -nolog -source ram_pe.tcl   (writes ram_pe.rpt next to it)
open_checkpoint reports/OpenEye_FPGA_route.dcp
set out [open ram_pe.rpt w]
set pe "OpenEye_Parallel/gen_x[0].gen_y[0].OpenEye_Cluster/pe_cluster/gen_X[1].gen_Y[0].pe"
puts $out "######## block RAM primitives inside $pe"
foreach c [get_cells -hier -quiet -filter "NAME =~ ${pe}/* && PRIMITIVE_GROUP == BLOCKRAM"] {
  puts $out "$c  [get_property REF_NAME $c]  READ_WIDTH_A=[get_property -quiet READ_WIDTH_A $c] WRITE_WIDTH_A=[get_property -quiet WRITE_WIDTH_A $c] READ_WIDTH_B=[get_property -quiet READ_WIDTH_B $c] WRITE_WIDTH_B=[get_property -quiet WRITE_WIDTH_B $c] RAM_MODE=[get_property -quiet RAM_MODE $c]"
}
puts $out "\n######## distributed RAM (LUTRAM) cells inside $pe, grouped by memory"
set groups [dict create]
foreach c [get_cells -hier -quiet -filter "NAME =~ ${pe}/* && PRIMITIVE_GROUP == DISTRAM"] {
  set g [regsub {/[^/]*$} $c ""]
  dict incr groups "$g [get_property REF_NAME $c]"
}
dict for {k v} $groups { puts $out "$k : $v" }
puts $out "\n######## report_ram_utilization (whole design, summary and per memory)"
puts $out [report_ram_utilization -return_string -detail]
close $out
exit
