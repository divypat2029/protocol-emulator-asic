// Tiny Tapeout top level: programmable protocol emulator.
//   ui[0] HSCK, ui[1] HMOSI, ui[2] HCS_N      host SPI slave (host loads program and exchanges bytes)
//   uo[0] HMISO, uo[1] HALTED, uo[2] RX_VALID, uo[3] TX_READY
//   uio[7:0] PIN0..PIN7                       protocol pins driven by the running program
`default_nettype none
module tt_um_example (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    // synchronise protocol inputs (2 flip-flops)
    reg [7:0] ext_q0, ext_q1;
    always @(posedge clk) begin
        ext_q0 <= uio_in;
        ext_q1 <= ext_q0;
    end

    wire        prog_we, run, core_clr, tx_push, rx_pop, miso;
    wire [4:0]  prog_addr;
    wire [15:0] prog_data;
    wire [7:0]  cfg_out_base, cfg_out_count, cfg_set_base, cfg_set_count;
    wire [7:0]  cfg_in_base, cfg_jmp_pin, cfg_od_mask, tx_din;
    wire        halted;

    wire [7:0] tx_data, rx_data, rx_din;
    wire       tx_empty, tx_full, rx_empty, rx_full, core_tx_pop, core_rx_push;

    pe_host u_host (
        .clk(clk), .rst_n(rst_n),
        .sck(ui_in[0]), .mosi(ui_in[1]), .cs_n(ui_in[2]), .miso(miso),
        .prog_we(prog_we), .prog_addr(prog_addr), .prog_data(prog_data),
        .cfg_out_base(cfg_out_base), .cfg_out_count(cfg_out_count),
        .cfg_set_base(cfg_set_base), .cfg_set_count(cfg_set_count),
        .cfg_in_base(cfg_in_base), .cfg_jmp_pin(cfg_jmp_pin), .cfg_od_mask(cfg_od_mask),
        .run(run), .core_clr(core_clr),
        .tx_push(tx_push), .tx_din(tx_din), .rx_pop(rx_pop),
        .rx_head(rx_data), .tx_full(tx_full), .rx_empty(rx_empty), .halted(halted)
    );

    pe_fifo u_txfifo (.clk(clk), .rst_n(rst_n), .clr(core_clr),
                      .push(tx_push), .din(tx_din), .pop(core_tx_pop),
                      .dout(tx_data), .empty(tx_empty), .full(tx_full));
    pe_fifo u_rxfifo (.clk(clk), .rst_n(rst_n), .clr(core_clr),
                      .push(core_rx_push), .din(rx_din), .pop(rx_pop),
                      .dout(rx_data), .empty(rx_empty), .full(rx_full));

    pe_core u_core (
        .clk(clk), .rst_n(rst_n), .run(run), .clr(core_clr),
        .prog_we(prog_we), .prog_addr(prog_addr), .prog_data(prog_data),
        .cfg_out_base(cfg_out_base[2:0]), .cfg_out_count(cfg_out_count[3:0]),
        .cfg_set_base(cfg_set_base[2:0]), .cfg_set_count(cfg_set_count[3:0]),
        .cfg_in_base(cfg_in_base[2:0]), .cfg_jmp_pin(cfg_jmp_pin[2:0]),
        .cfg_od_mask(cfg_od_mask),
        .ext(ext_q1),
        .tx_empty(tx_empty), .tx_data(tx_data), .tx_pop(core_tx_pop),
        .rx_full(rx_full), .rx_push(core_rx_push), .rx_din(rx_din),
        .pin_out(uio_out), .pin_oe(uio_oe), .halted(halted)
    );

    assign uo_out = {4'b0000, ~tx_full, ~rx_empty, halted, miso};

    wire _unused = &{ena, ui_in[7:3], 1'b0};
endmodule
