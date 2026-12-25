// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1
// For more details, see the LICENSE file in the root directory of this project.

`timescale 1ns / 1ps

/// Module: pe_wght_unit
///
/// Weight block of the block-structured PE pe_b (step S2.3 of the sparsity split,
/// doc/experiments/2026-11-30_pe_b_interface.md section 5, doc/experiments/2026-12-01_s2_3_pe_wght_unit.md).
/// It replaces the weight part of PE.v: data_pipeline_wght, the weight address and data SPads, the column search of
/// the sparse FSM (wght_addr_vec, wght_data_start/end(_pre), LOADING_2-5) and wght_filter / wght_data_vec of the
/// dense FSM.
///
/// Write side (unchanged): data_pipeline_wght stores the weights of the next pass, as in PE.v. With
/// WGHT_SPARSITY_EN = 1 (CSC) a data word holds PARALLEL_MACS entries {overhead[3:0] (zeros skipped before the entry),
/// weight[7:0]} and the address SPad holds the END word of every column: column c is [A[c-1], A[c]), column 0 is
/// [0, A[0]) (doc/experiments/2026-11-30_pe_b_interface.md 11.1). With 0 a word holds PARALLEL_MACS weights and every
/// column has cfg_wpc = ceil(M0 / PARALLEL_MACS) words; there is no address SPad.
///
/// Read side: tokens {value, column, last} from pe_iact_unit in, beats out (to pe_mac_unit). A beat in cycle t
/// carries the data SPad word read in t-1 (beat_wght_o is the SPad output), the token's activation, and per lane the
/// psum address and an enable:
///   CSC:   address = running filter position of the column (0 at its first word, + overhead + 1 per entry), as
///          psum_spad_addr_mem + wght_data_spad_oh_acc of PE.v; every lane enabled (a padding entry has weight 0);
///   dense: address = k * PARALLEL_MACS + p for the k-th word of the column, enabled while < M0.
/// CSC: two stages. F takes the next token and fetches its column's start and end from the single-port address
/// SPad (start = the previous column's end when the column follows it, so one read; column 0 starts at 0); E reads
/// the column's words, one per cycle. F works while E emits the column before, so columns follow each other without
/// an idle cycle when F needs no more cycles than E has words (PE.v loses one cycle after every 1-word column,
/// doc/experiments/2026-12-01_s2_0_bubbles.md). An empty column (all weights zero) produces no beat.
/// Dense: no F stage; the word address is a counter over the pass (token i, word k: i * cfg_wpc + k, the tokens
/// being every position in order), so a token is turned into beats the cycle it arrives.
/// Dense weights with sparse activations (IACT_SPARSITY_EN = 1, WGHT_SPARSITY_EN = 0, step S3 of the sparsity split,
/// doc/experiments/2026-12-02_s3_mixed.md): the tokens are the nonzero activations only, so a token's column starts at
/// its position times cfg_wpc. That product is registered into E (e_ptr) and E reads from the register, never in the
/// token's arrival cycle: the multiplier stays off the path to the RAMB18 address. While E emits a column the next
/// token is taken into E in the column's last cycle, so the columns follow each other without an idle cycle; a pass
/// starts one cycle later than with direct reads (first beat s + 4).
/// run_i (from the PE control) gates the data SPad reads: the first beat comes when PE.v's comes (+5 sparse, +2 dense
/// after pass_start). last_beat_o marks the final beat of the pass when E knows it (the last token's last word);
/// done_o is high once the pass has no beat left (also after a trailing empty column). read_last_word_o: the word
/// read in this cycle is the last one stored (for PE.v's early iact ready, see pe_ctrl).
/// Formats per layer (doc/experiments/2026-12-05_runtime_sparsity.md): csc_i / iact_sparse_i come from pe_ctrl. On
/// hardware built with WGHT_SPARSITY_EN = 1, csc_i = 0 runs a layer as the WGHT_SPARSITY_EN = 0 build does: the writer
/// stores every word (its raw mode, same write timing), the F stage stays idle and E reads the dense columns (with
/// JUMP when the layer's activations are sparse); the lanes stay 12 bits wide (the weight value in the low 8, the
/// overhead 0). iact_sparse_i only matters for dense weights (JUMP). With WGHT_SPARSITY_EN = 0, csc_i is ignored.
/// PASS_OVERLAP >= 2 (stage PA2 of P2, doc/experiments/2026-12-23_p2_design.md section 4.1): both SPads have two banks,
/// so the weights of pass k+1 can be written while pass k is read. load_clear_i (the start of a pass) swaps the banks,
/// but only when weights have arrived since the last swap: a layer that sends its weights once keeps reading the bank
/// they are in. The pass being read is always in the bank the writer does not fill. The beat timing is unchanged.
module pe_wght_unit #(
    parameter integer PARALLEL_MACS          = 2,
    parameter integer WGHT_SPARSITY_EN       = 1,
    parameter integer IACT_SPARSITY_EN       = WGHT_SPARSITY_EN,   // tokens of nonzero activations only
    parameter integer DATA_IACT_BITWIDTH     = 8,
    parameter integer DATA_IACT_OVERHEAD     = 4,
    parameter integer DATA_WGHT_BITWIDTH     = 8,
    parameter integer DATA_WGHT_IGNORE_ZEROS = 4,
    parameter integer WGHT_DATA_ADDR         = 96,   // data SPad words
    parameter integer WGHT_ADDR_ADDR         = 64,   // address SPad entries (CSC)
    parameter integer PSUM_ADDR              = 32,
    parameter integer PASS_OVERLAP           = 0,    // >= 2: two banks, a pass is loaded while the previous one is read
    localparam integer FILTERS_M0_BITS       = $clog2(WGHT_ADDR_ADDR + 1) + 1,
    localparam integer WORD_LANE             = DATA_WGHT_BITWIDTH + ((WGHT_SPARSITY_EN != 0) ? DATA_WGHT_IGNORE_ZEROS : 0),
    localparam integer WORD                  = PARALLEL_MACS * WORD_LANE
) (
    input                                                   clk_i,
    input                                                   rst_ni,
    // write side
    input      [                                  WORD-1:0] load_data_i,
    input                                                   load_enable_i,
    input                                                   load_clear_i,
    input      [                       FILTERS_M0_BITS-1:0] cfg_m0_i,
    input                                                   cfg_raw_wght_i,
    input                                                   csc_i,            // this layer's weights are CSC
    input                                                   iact_sparse_i,    // this layer's activations are sparse
    output     [             $clog2(WGHT_ADDR_ADDR+1)-1:0] addr_words_o,      // PE.v first_spad_words_wght
    output     [               $clog2(WGHT_DATA_ADDR)-1:0] data_words_o,      // PE.v second_spad_words_wght
    // pass control
    input                                                   pass_start_i,
    input                                                   run_i,
    output                                                  busy_o,
    output reg                                              done_o,
    // tokens
    input                                                   tok_valid_i,
    output                                                  tok_ready_o,
    input      [                    DATA_IACT_BITWIDTH-1:0] tok_value_i,
    input      [                    DATA_IACT_OVERHEAD-1:0] tok_col_i,
    input                                                   tok_last_i,
    // beats
    output reg                                              beat_valid_o,
    output reg [                    DATA_IACT_BITWIDTH-1:0] beat_iact_o,
    output     [      PARALLEL_MACS*DATA_WGHT_BITWIDTH-1:0] beat_wght_o,
    output     [   PARALLEL_MACS*$clog2(PSUM_ADDR)-1:0]     beat_addr_o,
    output     [                         PARALLEL_MACS-1:0] beat_lane_en_o,
    output                                                  last_beat_o,
    output                                                  read_last_word_o  // reading the SPad's last stored word
);

  localparam [0:0]   SPARSE = (WGHT_SPARSITY_EN != 0);       // the build can read CSC weights
  // format of this layer: CSC weights, and (dense weights, sparse activations) a token's column starts at
  // tok_col * cfg_wpc (step S3)
  wire               csc    = SPARSE & csc_i;
  wire               JUMP   = ~csc & (IACT_SPARSITY_EN != 0) & iact_sparse_i;
  localparam integer DB     = $clog2(WGHT_DATA_ADDR);      // data SPad address bits (PE.v WGHT_ADDR_DATA)
  localparam integer AB     = $clog2(WGHT_ADDR_ADDR);
  localparam integer PB     = $clog2(PSUM_ADDR);
  localparam integer KB     = FILTERS_M0_BITS;             // word index inside a column (dense)
  localparam [0:0]   TWO_BANKS = (PASS_OVERLAP >= 2);

  // --------------------------------------------------------------------------------------------------------
  // Write side: data_pipeline_wght and the SPads, as in PE.v
  // --------------------------------------------------------------------------------------------------------
  wire [AB-1:0]   addr_spad_waddr;
  wire [DB-1:0]   addr_spad_wdata;
  wire            addr_spad_we;
  wire [DB-1:0]   data_spad_waddr;
  wire [WORD-1:0] data_spad_wdata;
  wire            data_spad_we;

  data_pipeline_wght #(
      .PARALLEL_MACS   (PARALLEL_MACS),
      .DATA_WIDTH      (WORD),
      .SPARSITY_EN     (WGHT_SPARSITY_EN),
      .FIRST_SPAD_ADDR (WGHT_ADDR_ADDR),
      .FIRST_SPAD_DATA (DB),
      .SECOND_SPAD_ADDR(WGHT_DATA_ADDR),
      .SECOND_SPAD_DATA(WORD)
  ) writer (
      .clk_i              (clk_i),
      .rst_ni             (rst_ni),
      .compute_i          (load_clear_i),
      .data_i             (load_data_i),
      .enable_i           (load_enable_i),
      .first_spad_words_o (addr_words_o),
      .first_spad_max_i   (cfg_m0_i),
      .second_spad_words_o(data_words_o),
      .first_spad_addr_o  (addr_spad_waddr),
      .first_spad_data_o  (addr_spad_wdata),
      .first_spad_en_o    (addr_spad_we),
      .second_spad_addr_o (data_spad_waddr),
      .second_spad_data_o (data_spad_wdata),
      .second_spad_en_o   (data_spad_we),
      // a layer with dense weights on CSC hardware stores every word, as the raw (FC) mode does
      .raw_mode_i         (cfg_raw_wght_i | (SPARSE & ~csc))
  );

  // Bank the writer fills (two banks only; the pass being read is in the other one)
  wire wr_bank;
  generate
    if (TWO_BANKS) begin : gen_bank
      reg bank_q, fresh;           // fresh: weights arrived since the last swap
      always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
          bank_q <= 1'b0;
          fresh  <= 1'b0;
        end else if (load_clear_i) begin
          bank_q <= bank_q ^ fresh;
          fresh  <= 1'b0;
        end else if (load_enable_i) begin
          fresh  <= 1'b1;
        end
      end
      assign wr_bank = bank_q;
    end else begin : gen_no_bank
      assign wr_bank = 1'b0;
      /* verilator lint_off UNUSEDSIGNAL */
      wire unused_bank = wr_bank;
      /* verilator lint_on UNUSEDSIGNAL */
    end
  endgenerate

  // words per column (dense): ceil(M0 / PARALLEL_MACS), registered (constant within a layer)
  reg  [KB-1:0] wpc;
  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) wpc <= {{(KB-1){1'b0}}, 1'b1};
    else         wpc <= KB'(({1'b0, cfg_m0_i} + (KB+1)'(PARALLEL_MACS - 1)) / (KB+1)'(PARALLEL_MACS));
  end

  // --------------------------------------------------------------------------------------------------------
  // Signals between the column source (F stage / token intake) and E
  // --------------------------------------------------------------------------------------------------------
  reg            pass_active;
  reg            last_seen;      // the pass's last token has been taken
  wire           next_ready;     // a resolved, non-empty column is waiting for E
  wire [DB-1:0]  next_start, next_end;
  wire [DATA_IACT_BITWIDTH-1:0] next_iact;
  wire           next_last;
  wire           f_empty;        // nothing waits in front of E (for done)
  wire [DB-1:0]  addr_spad_q;
  wire [WORD-1:0] data_spad_q;

  // --------------------------------------------------------------------------------------------------------
  // E stage: emits the words of one column, one per cycle. When E is empty, a waiting column is read in the cycle
  // it becomes available ("direct"), so the first beat comes one cycle after its column is known.
  // --------------------------------------------------------------------------------------------------------
  reg            e_valid;
  reg  [DB-1:0]  e_ptr;          // next word to read (dense: counts over the whole pass)
  reg  [DB-1:0]  e_end;          // CSC: end word of the column
  reg  [KB-1:0]  e_k;            // word index in the column
  reg  [DATA_IACT_BITWIDTH-1:0] e_iact;
  reg            e_first;        // the next word read is the first of its column
  reg            e_last_tok;     // the column belongs to the last token of the pass

  wire           can_read  = run_i & (TWO_BANKS | ~data_spad_we);   // one bank: one port
  wire           direct    = ~JUMP & ~e_valid & next_ready & can_read;
  wire           issue     = (e_valid & can_read) | direct;
  wire [DB-1:0]  cur_ptr   = e_valid ? e_ptr : (csc ? next_start : e_ptr);
  wire [DB-1:0]  cur_end   = e_valid ? e_end : next_end;
  wire [KB-1:0]  cur_k     = e_valid ? e_k : {KB{1'b0}};
  wire           cur_first = e_valid ? e_first : 1'b1;
  wire [DATA_IACT_BITWIDTH-1:0] cur_iact = e_valid ? e_iact : next_iact;
  wire           cur_last  = e_valid ? e_last_tok : next_last;
  wire           cur_final = csc ? (cur_ptr + 1'b1 == cur_end) : (cur_k == wpc - 1'b1);
  wire           e_free    = ~e_valid | (can_read & cur_final);   // the column in E ends this cycle (or E is empty)
  wire           take      = next_ready & e_free;                 // the waiting column moves on (to E, or is read now)

  // beat metadata of the word read this cycle (presented with the SPad output next cycle)
  reg            m_first, m_last;
  reg  [KB-1:0]  m_k;

  generate
    if (TWO_BANKS) begin : gen_two_banks
      SPad_DP #(
          .DATA_WIDTH(WORD),
          .ADDR_WIDTH(DB + 1)
      ) wght_data_spad (
          .clk_i   (clk_i),
          .re_i    (issue),
          .we_i    (data_spad_we),
          .addr_r_i({~wr_bank, cur_ptr}),
          .addr_w_i({wr_bank, data_spad_waddr}),
          .data_i  (data_spad_wdata),
          .data_o  (data_spad_q)
      );
    end else begin : gen_one_bank
      SPad_SP #(
          .DATA_WIDTH(WORD),
          .ADDR_WIDTH(DB)
      ) wght_data_spad (
          .clk_i (clk_i),
          .re_i  (issue),
          .we_i  (data_spad_we),
          .addr_i(data_spad_we ? data_spad_waddr : cur_ptr),
          .data_i(data_spad_wdata),
          .data_o(data_spad_q)
      );
    end
  endgenerate

  // --------------------------------------------------------------------------------------------------------
  // Column source: F stage (CSC) or the token itself (dense)
  // --------------------------------------------------------------------------------------------------------
  wire                          csc_tok_ready, csc_next_ready, csc_next_last, csc_f_empty;
  wire [DB-1:0]                 csc_next_start, csc_next_end;
  wire [DATA_IACT_BITWIDTH-1:0] csc_next_iact;

  generate
    if (SPARSE) begin : gen_csc
      reg            f_valid;
      reg  [DATA_IACT_OVERHEAD-1:0] f_col;
      reg  [DATA_IACT_BITWIDTH-1:0] f_iact;
      reg            f_last;
      reg  [DB-1:0]  f_start, f_end;
      reg            f_has_start, f_has_end;     // the pointer is in f_start / f_end
      reg            f_req_end;                  // the end read has been issued
      reg            rd_start_1, rd_end_1;       // the address SPad output is the F column's start / end
      reg            prev_valid;                 // a column was taken earlier in this pass
      reg  [DATA_IACT_OVERHEAD-1:0] prev_col;
      reg  [DB-1:0]  prev_end;

      // pointers known now (a read result is used in the cycle it arrives)
      wire          has_start = f_has_start | rd_start_1;
      wire          has_end   = f_has_end | rd_end_1;
      wire [DB-1:0] start_now = rd_start_1 ? addr_spad_q : f_start;
      wire [DB-1:0] end_now   = rd_end_1 ? addr_spad_q : f_end;
      wire          resolved  = f_valid & has_start & has_end;
      wire          is_empty  = resolved & (start_now == end_now);
      wire          f_leaves  = resolved & (is_empty | e_free);
      // a layer with dense weights leaves F idle (csc = 0)
      wire          f_take    = csc & tok_valid_i & (~f_valid | f_leaves) & pass_active & ~last_seen;

      // the incoming token's start without a read: column 0, or the column after the one before it
      wire [DATA_IACT_OVERHEAD-1:0] before_col = f_leaves ? f_col : prev_col;
      wire [DB-1:0]                 before_end = f_leaves ? end_now : prev_end;
      wire          before_ok  = f_leaves | prev_valid;
      wire          in_col0    = (tok_col_i == {DATA_IACT_OVERHEAD{1'b0}});
      wire          in_known   = in_col0 | (before_ok & (tok_col_i == before_col + 1'b1));
      wire [DB-1:0] in_start   = in_col0 ? {DB{1'b0}} : before_end;

      // one address SPad read per cycle: for a token taken now (its start if unknown, else its end), otherwise the
      // end of the F column once its start read is out
      wire          rd_in      = f_take;
      wire          rd_f_end   = ~f_take & f_valid & ~has_end & ~f_req_end & (f_has_start | rd_start_1);
      wire [AB-1:0] col_in     = AB'(tok_col_i);
      wire [AB-1:0] a_addr     = rd_in ? (in_known ? col_in : col_in - 1'b1) : AB'(f_col);
      wire          a_read     = (rd_in | rd_f_end) & (TWO_BANKS | ~addr_spad_we);

      if (TWO_BANKS) begin : gen_two_banks
        SPad_DP #(
            .DATA_WIDTH(DB),
            .ADDR_WIDTH(AB + 1)
        ) wght_addr_spad (
            .clk_i   (clk_i),
            .re_i    (a_read),
            .we_i    (addr_spad_we),
            .addr_r_i({~wr_bank, a_addr}),
            .addr_w_i({wr_bank, addr_spad_waddr}),
            .data_i  (addr_spad_wdata),
            .data_o  (addr_spad_q)
        );
      end else begin : gen_one_bank
        SPad_SP #(
            .DATA_WIDTH(DB),
            .ADDR_WIDTH(AB)
        ) wght_addr_spad (
            .clk_i (clk_i),
            .re_i  (a_read),
            .we_i  (addr_spad_we),
            .addr_i(addr_spad_we ? addr_spad_waddr : a_addr),
            .data_i(addr_spad_wdata),
            .data_o(addr_spad_q)
        );
      end

      always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
          f_valid <= 1'b0; f_col <= '0; f_iact <= '0; f_last <= 1'b0; f_start <= '0; f_end <= '0;
          f_has_start <= 1'b0; f_has_end <= 1'b0; f_req_end <= 1'b0; rd_start_1 <= 1'b0; rd_end_1 <= 1'b0;
          prev_valid <= 1'b0; prev_col <= '0; prev_end <= '0;
        end else if (pass_start_i) begin
          f_valid <= 1'b0; prev_valid <= 1'b0; rd_start_1 <= 1'b0; rd_end_1 <= 1'b0;
        end else begin
          rd_start_1 <= a_read & rd_in & ~in_known;
          rd_end_1   <= a_read & ((rd_in & in_known) | rd_f_end);
          if (rd_start_1) begin f_start <= addr_spad_q; f_has_start <= 1'b1; end
          if (rd_end_1)   begin f_end   <= addr_spad_q; f_has_end   <= 1'b1; end
          if (rd_f_end & a_read) f_req_end <= 1'b1;
          if (f_leaves) begin
            prev_valid <= 1'b1; prev_col <= f_col; prev_end <= end_now;
            f_valid    <= 1'b0;
          end
          if (f_take) begin
            f_valid     <= 1'b1;
            f_col       <= tok_col_i;
            f_iact      <= tok_value_i;
            f_last      <= tok_last_i;
            f_has_start <= in_known;
            f_start     <= in_start;
            f_has_end   <= 1'b0;
            f_req_end   <= in_known & a_read;       // the end read goes out now
          end
        end
      end

      assign csc_tok_ready  = (~f_valid | f_leaves) & pass_active & ~last_seen;
      assign csc_next_ready = resolved & ~is_empty;
      assign csc_next_start = start_now;
      assign csc_next_end   = end_now;
      assign csc_next_iact  = f_iact;
      assign csc_next_last  = f_last;
      assign csc_f_empty    = ~f_valid;
    end else begin : gen_dense
      assign csc_tok_ready  = 1'b0;
      assign csc_next_ready = 1'b0;
      assign csc_next_start = {DB{1'b0}};
      assign csc_next_end   = {DB{1'b0}};
      assign csc_next_iact  = {DATA_IACT_BITWIDTH{1'b0}};
      assign csc_next_last  = 1'b0;
      assign csc_f_empty    = 1'b1;
      assign addr_spad_q    = {DB{1'b0}};
      /* verilator lint_off UNUSEDSIGNAL */
      wire unused_dense = addr_spad_we | (|addr_spad_waddr) | (|addr_spad_wdata) | (|cur_end) | (|addr_spad_q) |
                          csc_tok_ready | csc_next_ready | csc_next_last | csc_f_empty | (|csc_next_start) |
                          (|csc_next_end) | (|csc_next_iact);
      /* verilator lint_on UNUSEDSIGNAL */
    end
  endgenerate

  // Dense weights: tokens go straight to E; their column is the next cfg_wpc words of the pass (e_ptr counts over the
  // pass), or (JUMP) the cfg_wpc words from tok_col * cfg_wpc, registered into E first
  assign tok_ready_o = csc ? csc_tok_ready  : (e_free & pass_active & ~last_seen);
  assign next_ready  = csc ? csc_next_ready : (tok_valid_i & pass_active & ~last_seen);
  assign next_start  = csc ? csc_next_start : (JUMP ? DB'(DB'(tok_col_i) * DB'(wpc)) : {DB{1'b0}});
  assign next_end    = csc ? csc_next_end   : {DB{1'b0}};
  assign next_iact   = csc ? csc_next_iact  : tok_value_i;
  assign next_last   = csc ? csc_next_last  : tok_last_i;
  assign f_empty     = csc ? csc_f_empty    : 1'b1;

  // --------------------------------------------------------------------------------------------------------
  // E registers, beat metadata, pass state
  // --------------------------------------------------------------------------------------------------------
  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      e_valid <= 1'b0; e_ptr <= '0; e_end <= '0; e_k <= '0; e_iact <= '0; e_first <= 1'b0; e_last_tok <= 1'b0;
      m_first <= 1'b0; m_last <= 1'b0; m_k <= '0; beat_valid_o <= 1'b0; beat_iact_o <= '0;
      pass_active <= 1'b0; last_seen <= 1'b0; done_o <= 1'b0;
    end else begin
      // beat of the word read this cycle
      beat_valid_o <= issue;
      beat_iact_o  <= cur_iact;
      m_first      <= cur_first;
      m_last       <= issue & cur_final & cur_last;
      m_k          <= cur_k;
      if (issue) begin
        // continue the column being read (also a column read directly from the source)
        e_valid    <= ~cur_final;
        e_ptr      <= cur_ptr + 1'b1;
        e_end      <= cur_end;
        e_k        <= cur_k + 1'b1;
        e_first    <= 1'b0;
        e_iact     <= cur_iact;
        e_last_tok <= cur_last;
      end
      if (take && !direct) begin
        // the next column waits in E (E ends its column this cycle, or E is empty but may not read yet)
        e_valid    <= 1'b1;
        e_iact     <= next_iact;
        e_last_tok <= next_last;
        e_first    <= 1'b1;
        e_k        <= {KB{1'b0}};
        if (csc || JUMP) e_ptr <= next_start;
        if (csc)         e_end <= next_end;
      end
      if (tok_valid_i & tok_ready_o & tok_last_i) last_seen <= 1'b1;
      // the pass is done when its last token is taken and nothing is left in the source or in E
      done_o <= pass_active & last_seen & f_empty & ~e_valid & ~issue & ~take;
      if (pass_start_i) begin
        pass_active <= 1'b1;
        last_seen   <= 1'b0;
        done_o      <= 1'b0;
        e_valid     <= 1'b0;
        e_ptr       <= {DB{1'b0}};
      end else if (done_o) begin
        pass_active <= 1'b0;
      end
    end
  end

  // --------------------------------------------------------------------------------------------------------
  // Beat outputs
  // CSC: filter position = PE.v psum_spad_addr_mem + wght_data_spad_oh_acc; 0 at the first word of a column, then
  //      + overhead + 1 per entry. Dense: k * PARALLEL_MACS + p.
  // --------------------------------------------------------------------------------------------------------
  localparam integer FW = KB + 4;
  reg  [PB-1:0] base;            // CSC: filter position after the previous word of the column
  wire [PB-1:0] base_now = m_first ? {PB{1'b0}} : base;

  genvar p;
  generate
    for (p = 0; p < PARALLEL_MACS; p = p + 1) begin : gen_lane
      wire [PB-1:0] addr;
      assign beat_wght_o[p*DATA_WGHT_BITWIDTH +: DATA_WGHT_BITWIDTH] = data_spad_q[p*WORD_LANE +: DATA_WGHT_BITWIDTH];
      assign beat_addr_o[p*PB +: PB] = addr;
      wire [FW-1:0] filter = FW'(m_k) * FW'(PARALLEL_MACS) + FW'(p);   // dense: k * PARALLEL_MACS + p
      if (SPARSE) begin : gen_csc
        wire [PB-1:0] oh = PB'(data_spad_q[p*WORD_LANE + DATA_WGHT_BITWIDTH +: DATA_WGHT_IGNORE_ZEROS]);
        wire [PB-1:0] csc_addr;
        if (p == 0) begin : gen_first
          assign csc_addr = base_now + oh;
        end else begin : gen_next
          assign csc_addr = gen_lane[p-1].addr + oh + 1'b1;
        end
        assign addr              = csc ? csc_addr : PB'(filter);
        // CSC: all lanes, as PE.v (a padding entry has weight 0)
        assign beat_lane_en_o[p] = csc | (filter < FW'(cfg_m0_i));
      end else begin : gen_dense
        assign addr              = PB'(filter);
        assign beat_lane_en_o[p] = (filter < FW'(cfg_m0_i));
      end
    end
  endgenerate

  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni)           base <= {PB{1'b0}};
    else if (beat_valid_o) base <= gen_lane[PARALLEL_MACS-1].addr + 1'b1;
  end

  /* verilator lint_off UNUSEDSIGNAL */
  wire unused_mode = (|m_k) | m_first | (|base_now) | (|tok_col_i);
  /* verilator lint_on UNUSEDSIGNAL */

  assign last_beat_o = beat_valid_o & m_last;
  // PE.v's sparse FSM raises the iact ready one cycle after it reads the last stored weight word (wght_data_vec >=
  // second_spad_words_wght - 1 in CALCULATING); pe_ctrl repeats that from this signal. In a layer with overlapped passes
  // the iact ready is high all the time and data_words_o may already count the next pass: the signal has no effect there
  assign read_last_word_o = issue & ({1'b0, cur_ptr} + 1'b1 >= {1'b0, data_words_o});
  assign busy_o      = pass_active;

`ifndef SYNTHESIS
  reg load_q;                      // a word is in the writer, on its way to the SPads
  always @(posedge clk_i) begin
    load_q <= load_enable_i;
    if (!TWO_BANKS && e_valid && run_i && data_spad_we) begin
      $error("pe_wght_unit: the weight data SPad is written while a column is read");
    end
    // two banks: at a swap the pass being read is finished and the whole next block is in its bank
    if (TWO_BANKS && load_clear_i && (load_enable_i || load_q)) begin
      $error("pe_wght_unit: a weight word arrives while the banks swap");
    end
    if (TWO_BANKS && load_clear_i && pass_active) begin
      $error("pe_wght_unit: bank swap while the previous pass is still being read");
    end
  end
`endif

endmodule
