// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1
// For more details, see the LICENSE file in the root directory of this project.

`timescale 1ns / 1ps

/// Module: pass_sequencer
///
/// Decides when the next pass of a layer with overlapped passes starts (OpenEye_FPGA parameter PASS_OVERLAP, stage P2 of
/// the N:M0 plan, doc/experiments/2026-12-23_p2_design.md section 4.2). It replaces two guesses of the original flow: the start
/// condition of OpenEye_Parallel ("results are back and nothing is being sent") and the detection of a new pass in
/// OpenEye_FPGA ("some PE takes no activations"), which cannot work once activations are sent while the PEs compute.
///
/// A pass needs three things, each kept in its own flag from the previous start on:
///   activations: a burst was sent, and the send lines have been quiet for 2 * needed_y_cls + 1 cycles (the time the
///                last word needs through the routers of a kernel's cluster rows, the formula of the original flow);
///   weights:     the same for the weight lines; a layer that sends its weights once (wght_once_i) needs them for the
///                first pass only;
///   results:     the results of the previous pass are in the psum buffer (first pass: the psum pipeline is waiting):
///                psum_transmitted rises once per pass.
/// The flags are independent because in such a layer the activations of pass k+1 are sent while pass k computes and
/// its results are read.
///
/// Early start (early_i, stage PA2: PASS_OVERLAP >= 2 and one cluster row per kernel): from the second pass of a layer on,
/// the condition "results" is that the PEs have handed their results over, not that these have arrived in the psum
/// buffer (25 cycles later): pes_idle_i, high while every PE is idle, has fallen since the previous start and is high
/// again. psum_pipeline still collects the results of pass k while pass k+1 computes. A kernel over several cluster rows
/// changes the psum routers at the start of a pass and therefore keeps waiting for psum_transmitted. pes_idle_i falls
/// only two cycles after the compute pulse, which is why its fall is waited for.
///
/// Timing: start_o is high in cycle c-1, OpenEye_Parallel registers it into the PEs' compute pulse (cycle c), and
/// pass_start_o tells OpenEye_FPGA and psum_pipeline about the new pass in cycle c+2. In c+2 the PEs have swapped
/// their activation banks and lowered the weight ready (visible at the OpenEye_Parallel port), so whatever the pulse
/// triggers is sent for the next pass. c = (first quiet cycle of the later burst) + 3 with one cluster row per
/// kernel, or (rise of psum_transmitted) + 2, or with an early start (first cycle with all PEs idle) + 1.
module pass_sequencer #(
    parameter integer YCLS_WIDTH = 2     // bits of needed_y_cls_i
) (
    input                   clk_i,
    input                   rst_ni,
    input                   layer_start_i,        // the layer's configuration is loaded: forget everything
    input                   overlap_i,            // the layer's passes overlap; 0: both outputs stay 0
    input                   run_i,                // the calculation runs and has passes left to start
    input                   iact_send_i,          // an activation word is on the way into OpenEye_Parallel
    input                   wght_send_i,          // a weight word is on the way into OpenEye_Parallel
    input                   wght_once_i,          // the layer's weights are sent for the first pass only
    input                   psum_transmitted_i,
    input                   early_i,              // start from pes_idle_i after the layer's first pass
    input                   pes_idle_i,           // every PE is idle (falls two cycles after the compute pulse)
    input  [YCLS_WIDTH-1:0] needed_y_cls_i,       // cluster rows per kernel
    output                  start_o,              // start a pass: compute pulse in the next cycle
    output reg              pass_start_o          // a pass started two cycles ago
);

  localparam integer QW = YCLS_WIDTH + 1;
  wire [QW-1:0] settle = {needed_y_cls_i, 1'b0};  // quiet cycles after the first one

  reg           iact_seen, wght_seen;             // a burst since the last start
  reg  [QW-1:0] iact_quiet, wght_quiet;           // quiet cycles since its last word, up to settle
  reg           psum_ok, psum_transmitted_q;
  reg           pes_worked;                       // some PE was not idle since the last start
  reg           first_pass;
  reg  [   1:0] start_q;

  wire iact_settled = iact_seen & (iact_quiet >= settle);
  wire wght_settled = wght_seen & (wght_quiet >= settle);
  wire iact_ok      = iact_settled & ~iact_send_i;
  wire wght_ok      = (wght_once_i & ~first_pass) | (wght_settled & ~wght_send_i);
  wire results_ok   = (early_i & ~first_pass) ? (pes_worked & pes_idle_i) : psum_ok;

  assign start_o = overlap_i & run_i & iact_ok & wght_ok & results_ok;

  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      iact_seen          <= 1'b0;
      wght_seen          <= 1'b0;
      iact_quiet         <= {QW{1'b0}};
      wght_quiet         <= {QW{1'b0}};
      psum_ok            <= 1'b0;
      psum_transmitted_q <= 1'b0;
      pes_worked         <= 1'b0;
      first_pass         <= 1'b1;
      start_q            <= 2'b00;
      pass_start_o       <= 1'b0;
    end else begin
      if (iact_send_i) begin
        iact_seen  <= 1'b1;
        iact_quiet <= {QW{1'b0}};
      end else if (iact_quiet < settle) begin
        iact_quiet <= iact_quiet + 1'b1;
      end
      if (wght_send_i) begin
        wght_seen  <= 1'b1;
        wght_quiet <= {QW{1'b0}};
      end else if (wght_quiet < settle) begin
        wght_quiet <= wght_quiet + 1'b1;
      end
      psum_transmitted_q <= psum_transmitted_i;
      if (psum_transmitted_i & ~psum_transmitted_q) psum_ok <= 1'b1;
      if (~pes_idle_i) pes_worked <= 1'b1;
      if (start_o) begin
        iact_seen  <= 1'b0;
        wght_seen  <= 1'b0;
        psum_ok    <= 1'b0;
        pes_worked <= 1'b0;
        first_pass <= 1'b0;
      end
      start_q      <= {start_q[0], start_o};
      pass_start_o <= start_q[1];
      if (layer_start_i) begin
        iact_seen    <= 1'b0;
        wght_seen    <= 1'b0;
        psum_ok      <= 1'b0;
        pes_worked   <= 1'b0;
        first_pass   <= 1'b1;
        start_q      <= 2'b00;
        pass_start_o <= 1'b0;
      end
    end
  end

`ifndef SYNTHESIS
  // A burst that goes on after it was taken as finished would be split over two passes.
  reg iact_done, wght_done;        // the burst was taken as finished in an earlier cycle
  always @(posedge clk_i) begin
    iact_done <= rst_ni & ~start_o & ~layer_start_i & (iact_done | iact_ok);
    wght_done <= rst_ni & ~start_o & ~layer_start_i & (wght_done | (wght_settled & ~wght_send_i));
    if (rst_ni && overlap_i) begin
      if (iact_send_i && iact_done) begin
        $error("pass_sequencer: an activation word after the pass's burst was taken as finished");
      end
      if (wght_send_i && wght_done) begin
        $error("pass_sequencer: a weight word after the pass's burst was taken as finished");
      end
      if (wght_send_i && wght_once_i && !first_pass) begin
        $error("pass_sequencer: weights sent again in a layer that sends them once");
      end
      if (start_o && early_i && first_pass && !pes_idle_i) begin
        $error("pass_sequencer: first pass of a layer while a PE is busy");
      end
    end
  end
`endif

endmodule
