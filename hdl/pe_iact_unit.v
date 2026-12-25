// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1
// For more details, see the LICENSE file in the root directory of this project.

`timescale 1ns / 1ps

/// Module: pe_iact_unit
///
/// Activation block of the block-structured PE pe_b (step S2.2 of the sparsity split,
/// doc/experiments/2026-11-30_pe_b_interface.md section 4, doc/experiments/2026-12-01_s2_2_pe_iact_unit.md).
/// It replaces the activation part of PE.v: data_pipeline_iact, the iact address and data SPads, and the walk
/// over the activations of a pass that the two FSMs of PE.v do (LOADING_1-2, next_iact / iact_addr_count of the
/// sparse FSM, iact_channel of the dense FSM).
///
/// Write side (unchanged): data_pipeline_iact stores the activations of the next pass, as in PE.v. With
/// IACT_SPARSITY_EN = 1 it skips zeros and tags each stored activation with its position in the pass (4 bits),
/// and the address SPad holds the running count of stored activations per group of C0 positions; with 0 it stores
/// every activation and there is no address SPad. load_clear_i is PE.v's compute_pe | enable_stream_i.
///
/// Read side: a token stream (valid / ready) of the activations of one pass, in SPad order.
///   tok_value_o  the activation,
///   tok_col_o    its weight column: the stored tag (sparse) or the entry index (dense); both equal the position,
///   tok_last_o   the last token of the pass.
/// pass_start_i is high in the first cycle of a pass (PE.v: the cycle in LOADING_1). The pass holds N tokens:
///   sparse: N = address SPad[cfg_iact_addr_max_i - 1] (read in the pass_start cycle, known one cycle later),
///   dense:  N = cfg_c0_i * cfg_iact_addr_max_i,
/// as the two FSMs of PE.v. The data SPad is read one entry per cycle at most, into a 2-entry FIFO; a read is
/// issued only when it will find room (entries in the FIFO + read in flight < 2, counted before this cycle's pop),
/// so no combinational path runs from tok_ready_i back to the SPad address. An entry can leave in the cycle it
/// arrives from the SPad (head = the arriving entry when the FIFO holds none). With the consumer taking a token in
/// every cycle this delivers one token per cycle (doc/experiments/2026-11-30_pe_b_checks/fifo_model.py).
/// First token: in the cycle pass_start + 2 (sparse: address SPad, then data SPad), pass_start + 1 (dense).
/// The data of a pass must stay in the SPad until it is read (the PE control keeps iact_ready low until then).
/// sparse_i (pe_ctrl iact_sparse_o): the layer's format on hardware built with IACT_SPARSITY_EN = 1 and runtime
/// formats (doc/experiments/2026-12-05_runtime_sparsity.md); 0 makes the block behave as the IACT_SPARSITY_EN = 0
/// build (every activation stored, N = C0 * addr max, first token at pass_start + 1). Ignored when
/// IACT_SPARSITY_EN = 0.
/// PASS_OVERLAP != 0 (stage PA1 of P2, doc/experiments/2026-12-23_p2_design.md section 4.1): the data SPad has two banks,
/// so the activations of pass k+1 can be written while pass k is read. load_clear_i (the start of a pass) swaps them:
/// the bank just written becomes the bank to read (always the other one than the writer's), and the writer's count of
/// stored activations is latched as N of the pass (sparse). The address SPad, whose only use is N, is not built. The
/// token timing is that of PASS_OVERLAP = 0.
module pe_iact_unit #(
    parameter integer TRANS_BITWIDTH_IACT = 24,
    parameter integer IACT_SPARSITY_EN    = 1,
    parameter integer DATA_IACT_BITWIDTH  = 8,
    parameter integer DATA_IACT_OVERHEAD  = 4,
    parameter integer IACT_DATA_ADDR      = 16,   // data SPad entries
    parameter integer IACT_ADDR_ADDR      = 9,    // address SPad entries (sparse)
    parameter integer PASS_OVERLAP        = 0     // != 0: two banks, a pass is loaded while the previous one is read
) (
    input                                         clk_i,
    input                                         rst_ni,
    // write side
    input      [         TRANS_BITWIDTH_IACT-1:0] load_data_i,
    input                                         load_enable_i,
    input                                         load_clear_i,
    input      [                             3:0] cfg_c0_i,
    input      [       $clog2(IACT_DATA_ADDR)-1:0] cfg_iact_addr_max_i,
    input      [                             3:0] cfg_x_line_rep_i,
    input                                         sparse_i,         // this layer's activations are sparse
    output     [   $clog2(IACT_ADDR_ADDR+1)-1:0] addr_words_o,      // PE.v first_spad_words_iact_S
    output     [   $clog2(IACT_DATA_ADDR+1)-1:0] data_words_o,      // PE.v second_spad_words_iact
    // read side
    input                                         pass_start_i,
    output                                        busy_o,           // a pass is being read
    output                                        tok_valid_o,
    input                                         tok_ready_i,
    output     [          DATA_IACT_BITWIDTH-1:0] tok_value_o,
    output     [          DATA_IACT_OVERHEAD-1:0] tok_col_o,
    output                                        tok_last_o
);

  localparam integer ADDR_DATA  = $clog2(IACT_DATA_ADDR);                 // PE.v IACT_ADDR_DATA
  localparam integer ADDR_BITS  = $clog2(IACT_ADDR_ADDR);
  localparam integer DATA_BITS  = $clog2(IACT_DATA_ADDR);
  localparam integer DATA_WORD  = (IACT_SPARSITY_EN != 0) ? (DATA_IACT_BITWIDTH + DATA_IACT_OVERHEAD)
                                                          : DATA_IACT_BITWIDTH;
  localparam integer NW         = 8;                                       // pass length (dense C0 * addr max)
  localparam integer TOK_W      = DATA_IACT_BITWIDTH + DATA_IACT_OVERHEAD + 1;
  localparam [0:0]   SPARSE     = (IACT_SPARSITY_EN != 0);
  wire               sparse     = SPARSE & sparse_i;                     // format of this layer
  localparam [0:0]   TWO_BANKS  = (PASS_OVERLAP != 0);

  // --------------------------------------------------------------------------------------------------------
  // Write side: data_pipeline_iact and the SPads, as in PE.v
  // --------------------------------------------------------------------------------------------------------
  wire [ ADDR_BITS-1:0] addr_spad_waddr;
  wire [ ADDR_DATA-1:0] addr_spad_wdata;
  wire                  addr_spad_we;
  wire [ DATA_BITS-1:0] data_spad_waddr;
  wire [ DATA_WORD-1:0] data_spad_wdata;
  wire                  data_spad_we;

  data_pipeline_iact #(
      .DATA_WIDTH      (TRANS_BITWIDTH_IACT),
      .SPARSITY_EN     (IACT_SPARSITY_EN),
      .FIRST_SPAD_ADDR (IACT_ADDR_ADDR),
      .FIRST_SPAD_DATA (ADDR_DATA),
      .SECOND_SPAD_ADDR(IACT_DATA_ADDR),
      .SECOND_SPAD_DATA(DATA_WORD)
  ) writer (
      .clk_i                    (clk_i),
      .rst_ni                   (rst_ni),
      .compute_i                (load_clear_i),
      .data_i                   (load_data_i),
      .enable_i                 (load_enable_i),
      .keep_zeros_i             (~sparse),
      .iact_x_line_repetitions_i(cfg_x_line_rep_i),
      .first_spad_words_o       (addr_words_o),
      .first_spad_max_i         (cfg_c0_i),
      .second_spad_words_o      (data_words_o),
      .first_spad_addr_o        (addr_spad_waddr),
      .first_spad_data_o        (addr_spad_wdata),
      .first_spad_en_o          (addr_spad_we),
      .second_spad_addr_o       (data_spad_waddr),
      .second_spad_data_o       (data_spad_wdata),
      .second_spad_en_o         (data_spad_we)
  );

  // --------------------------------------------------------------------------------------------------------
  // Read side
  // --------------------------------------------------------------------------------------------------------
  reg                  active;        // between pass_start and the last token leaving the FIFO
  reg                  n_known;
  reg  [       NW-1:0] n_q;
  reg  [       NW-1:0] rd_ptr;        // next entry to read
  reg                  inflight;      // a data SPad read was issued last cycle
  reg  [       NW-1:0] inflight_idx;
  reg                  addr_rd_1;     // the address SPad was read last cycle (sparse: N is at its output)
  reg  [        1:0]   occ;           // FIFO entries
  reg  [  TOK_W-1:0]   fifo_0, fifo_1;

  wire [       NW-1:0] sparse_n;      // N of a sparse pass, valid from the cycle after pass_start
  wire [ DATA_WORD-1:0] data_spad_q;

  wire [NW-1:0] dense_n = cfg_c0_i * cfg_iact_addr_max_i;
  wire          known   = n_known & ~pass_start_i;          // N of this pass is latched (not the previous pass's)
  wire [NW-1:0] n_now   = known ? n_q : (sparse ? sparse_n : dense_n);
  wire          n_valid = known | (sparse ? addr_rd_1 : pass_start_i);
  wire [NW-1:0] rd_now  = pass_start_i ? {NW{1'b0}} : rd_ptr;
  wire          pop     = ((occ != 2'd0) | inflight) & tok_ready_i;
  // A read is issued only if its entry will find room (stored entries + the read in flight < 2, counted before this
  // cycle's pop) and the writer is not using the SPad port (one bank: one port).
  wire          issue   = (active | pass_start_i) & n_valid & (rd_now < n_now) &
                          ({1'b0, occ} + {2'b0, inflight} < 3'd2) & (TWO_BANKS | ~data_spad_we);
  wire          addr_rd = sparse & pass_start_i;

  // Weight column of the entry read last cycle: its tag (sparse) or its index (dense)
  wire [DATA_IACT_OVERHEAD-1:0] arriving_col;
  wire [TOK_W-1:0] arriving = {(inflight_idx == n_q - 1'b1), arriving_col, data_spad_q[DATA_IACT_BITWIDTH-1:0]};

  generate
    if (SPARSE) begin : gen_tag_col
      assign arriving_col = sparse ? data_spad_q[DATA_IACT_BITWIDTH +: DATA_IACT_OVERHEAD]
                                   : inflight_idx[DATA_IACT_OVERHEAD-1:0];
    end else begin : gen_index_col
      assign arriving_col = inflight_idx[DATA_IACT_OVERHEAD-1:0];
    end
  endgenerate

  generate
    if (SPARSE && !TWO_BANKS) begin : gen_addr_spad
      wire [ADDR_DATA-1:0] addr_spad_q;
      assign sparse_n = {{(NW-ADDR_DATA){1'b0}}, addr_spad_q};
      SPad_SP #(
          .DATA_WIDTH(ADDR_DATA),
          .ADDR_WIDTH(ADDR_BITS)
      ) iact_addr_spad (
          .clk_i (clk_i),
          .re_i  (addr_rd & ~addr_spad_we),
          .we_i  (addr_spad_we),
          .addr_i(addr_spad_we ? addr_spad_waddr : ADDR_BITS'(cfg_iact_addr_max_i - 1'b1)),
          .data_i(addr_spad_wdata),
          .data_o(addr_spad_q)
      );
    end else begin : gen_no_addr_spad
      if (SPARSE) begin : gen_count_n
        // two banks: the writer already counts the next pass while this one is read, so its count is kept here
        reg [$clog2(IACT_DATA_ADDR+1)-1:0] words_q;
        always @(posedge clk_i or negedge rst_ni) begin
          if (!rst_ni)           words_q <= '0;
          else if (load_clear_i) words_q <= data_words_o;
        end
        assign sparse_n = {{(NW-$clog2(IACT_DATA_ADDR+1)){1'b0}}, words_q};
      end else begin : gen_no_count_n
        assign sparse_n = {NW{1'b0}};
      end
      /* verilator lint_off UNUSEDSIGNAL */
      wire unused_addr_write = addr_spad_we | (|addr_spad_waddr) | (|addr_spad_wdata);
      /* verilator lint_on UNUSEDSIGNAL */
    end
  endgenerate

  generate
    if (TWO_BANKS) begin : gen_two_banks
      // bank the writer fills; the pass being read is in the other one
      reg wr_bank;
      always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni)           wr_bank <= 1'b0;
        else if (load_clear_i) wr_bank <= ~wr_bank;
      end
      SPad_DP #(
          .DATA_WIDTH(DATA_WORD),
          .ADDR_WIDTH(DATA_BITS + 1)
      ) iact_data_spad (
          .clk_i   (clk_i),
          .re_i    (issue),
          .we_i    (data_spad_we),
          .addr_r_i({~wr_bank, rd_now[DATA_BITS-1:0]}),
          .addr_w_i({wr_bank, data_spad_waddr}),
          .data_i  (data_spad_wdata),
          .data_o  (data_spad_q)
      );
    end else begin : gen_one_bank
      SPad_SP #(
          .DATA_WIDTH(DATA_WORD),
          .ADDR_WIDTH(DATA_BITS)
      ) iact_data_spad (
          .clk_i (clk_i),
          .re_i  (issue),
          .we_i  (data_spad_we),
          .addr_i(data_spad_we ? data_spad_waddr : rd_now[DATA_BITS-1:0]),
          .data_i(data_spad_wdata),
          .data_o(data_spad_q)
      );
    end
  endgenerate

  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      active       <= 1'b0;
      n_known      <= 1'b0;
      n_q          <= {NW{1'b0}};
      rd_ptr       <= {NW{1'b0}};
      inflight     <= 1'b0;
      inflight_idx <= {NW{1'b0}};
      addr_rd_1    <= 1'b0;
      occ          <= 2'd0;
      fifo_0       <= {TOK_W{1'b0}};
      fifo_1       <= {TOK_W{1'b0}};
    end else begin
      addr_rd_1    <= addr_rd;
      inflight     <= issue;
      inflight_idx <= rd_now;
      if (pass_start_i) begin
        active  <= 1'b1;
        n_known <= ~sparse;
        n_q     <= dense_n;
        rd_ptr  <= issue ? {{(NW-1){1'b0}}, 1'b1} : {NW{1'b0}};
      end else begin
        if (addr_rd_1 && !known) begin
          n_known <= 1'b1;
          n_q     <= n_now;
        end
        if (issue) begin
          rd_ptr <= rd_ptr + 1'b1;
        end
        if (active && n_valid && (rd_ptr >= n_now) && !inflight && !issue && (occ == 2'd0)) begin
          active  <= 1'b0;
          n_known <= 1'b0;
        end
      end
      // FIFO: the entry read last cycle arrives; the head is the oldest stored entry, or the arriving one when none
      // is stored (it can leave in its arrival cycle)
      case ({inflight, pop, occ})
        {1'b1, 1'b0, 2'd0}: begin fifo_0 <= arriving;                    occ <= 2'd1; end
        {1'b1, 1'b0, 2'd1}: begin fifo_1 <= arriving;                    occ <= 2'd2; end
        {1'b1, 1'b1, 2'd1}: begin fifo_0 <= arriving;                                 end
        {1'b0, 1'b1, 2'd1}: begin                                        occ <= 2'd0; end
        {1'b0, 1'b1, 2'd2}: begin fifo_0 <= fifo_1;                      occ <= 2'd1; end
        default: ;   // nothing arrives and nothing leaves, or the arriving entry leaves at once (occ 0)
      endcase
    end
  end

  wire [TOK_W-1:0] head = (occ != 2'd0) ? fifo_0 : arriving;
  assign busy_o      = active;
  assign tok_valid_o = (occ != 2'd0) | inflight;
  assign tok_value_o = head[DATA_IACT_BITWIDTH-1:0];
  assign tok_col_o   = head[DATA_IACT_BITWIDTH +: DATA_IACT_OVERHEAD];
  assign tok_last_o  = head[TOK_W-1];

`ifndef SYNTHESIS
  // The data of the pass must not be overwritten while it is read, and a pass starts only after the previous one
  // has been read completely. Sparse: N from the address SPad should be the number of stored activations (the
  // writer's count in the cycle before pass_start, before load_clear resets it); it is not when that count reaches
  // 16 (the address SPad is 4 bits wide), a limit of the format that PE.v shares.
  reg [$clog2(IACT_DATA_ADDR+1)-1:0] words_1, words_2;
  always @(posedge clk_i) begin
    words_1 <= data_words_o;
    words_2 <= words_1;
    if (sparse && addr_rd_1 && ({{(NW-$clog2(IACT_DATA_ADDR+1)){1'b0}}, words_2} != n_now)) begin
      $error("pe_iact_unit: N = %0d from the address SPad, %0d activations stored", n_now, words_2);
    end
    if (!TWO_BANKS && data_spad_we && active && n_valid && ({{(NW-DATA_BITS){1'b0}}, data_spad_waddr} >= rd_ptr) &&
        ({{(NW-DATA_BITS){1'b0}}, data_spad_waddr} < n_now)) begin
      $error("pe_iact_unit: entry %0d written before it was read", data_spad_waddr);
    end
    if (pass_start_i && (active || inflight || occ != 2'd0)) begin
      $fatal(1, "pe_iact_unit: pass_start while the previous pass is still being read");
    end
    if (!TWO_BANKS && addr_rd && addr_spad_we) begin
      $fatal(1, "pe_iact_unit: pass_start while the address SPad is written");
    end
    // two banks: a swap may only happen once the pass being read is finished, and the writer never stores more
    // activations than the pass has positions
    if (TWO_BANKS && load_clear_i && (active || inflight || occ != 2'd0)) begin
      $error("pe_iact_unit: bank swap while the previous pass is still being read");
    end
    if (TWO_BANKS && sparse && addr_rd_1 && (n_now > dense_n)) begin
      $error("pe_iact_unit: %0d activations stored, the pass has %0d positions", n_now, dense_n);
    end
  end
`endif

endmodule
