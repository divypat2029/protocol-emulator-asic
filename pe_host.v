// Host interface: SPI mode-0 slave (sck/mosi/cs_n are synchronised into the core clock domain).
// Host SPI clock must be below clk/4.
//
// Transaction = CS low, command byte, payload bytes, CS high.
//   0x01 PROG    payload: 64 bytes = 32 words, high byte first, starting at word 0
//   0x02 CFG     payload: out_base, out_count, set_base, set_count, in_base, jmp_pin, od_mask
//   0x03 CTRL    payload: bit0 = run, bit1 = clear core + FIFOs (pulse)
//   0x04 TXPUSH  payload: bytes pushed to the TX FIFO (host -> chip)
//   0x05 RXPOP   one payload byte; the chip answers with the RX FIFO head and pops it
//   0x06 STATUS  every payload byte is answered with {5'b0, halted, rx_empty, tx_full}
`default_nettype none
module pe_host (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        sck,
    input  wire        mosi,
    input  wire        cs_n,
    output wire        miso,
    // to core
    output reg         prog_we,
    output reg  [4:0]  prog_addr,
    output reg  [15:0] prog_data,
    output reg  [7:0]  cfg_out_base,
    output reg  [7:0]  cfg_out_count,
    output reg  [7:0]  cfg_set_base,
    output reg  [7:0]  cfg_set_count,
    output reg  [7:0]  cfg_in_base,
    output reg  [7:0]  cfg_jmp_pin,
    output reg  [7:0]  cfg_od_mask,
    output reg         run,
    output reg         core_clr,
    // FIFOs
    output reg         tx_push,
    output reg  [7:0]  tx_din,
    output reg         rx_pop,
    input  wire [7:0]  rx_head,
    input  wire        tx_full,
    input  wire        rx_empty,
    input  wire        halted
);
    // ---- input synchronisers ----
    reg [2:0] sck_q, cs_q;
    reg [1:0] mosi_q;
    always @(posedge clk) begin
        sck_q  <= {sck_q[1:0], sck};
        cs_q   <= {cs_q[1:0], cs_n};
        mosi_q <= {mosi_q[0], mosi};
    end
    wire sck_rise  =  sck_q[1] & ~sck_q[2];
    wire sck_fall  = ~sck_q[1] &  sck_q[2];
    wire cs_active = ~cs_q[1];
    wire cs_fall   = ~cs_q[1] &  cs_q[2];

    // ---- shift registers ----
    reg [7:0] rx_shift, tx_shift;
    reg [2:0] bitcnt;
    reg       ld;              // load `resp` into the shift register at the next falling edge
    reg [7:0] resp;
    reg       first;           // next completed byte is the command byte
    reg [7:0] cmd;
    reg       rd_pend;
    reg       ph;              // PROG: 0 = expect high byte
    reg [7:0] hi;
    reg [4:0] wp;
    reg [2:0] cidx;

    wire [7:0] byte_in = {rx_shift[6:0], mosi_q[1]};
    wire [7:0] status  = {5'd0, halted, rx_empty, tx_full};

    assign miso = cs_active ? tx_shift[7] : 1'b0;

    always @(posedge clk) begin
        prog_we  <= 1'b0;
        tx_push  <= 1'b0;
        rx_pop   <= 1'b0;
        core_clr <= 1'b0;
        if (!rst_n) begin
            run <= 1'b0;
            cfg_out_base <= 8'd0; cfg_out_count <= 8'd1;
            cfg_set_base <= 8'd0; cfg_set_count <= 8'd1;
            cfg_in_base  <= 8'd0; cfg_jmp_pin   <= 8'd0; cfg_od_mask <= 8'd0;
            rx_shift <= 8'd0; tx_shift <= 8'd0; bitcnt <= 3'd0;
            ld <= 1'b0; resp <= 8'd0; first <= 1'b1; cmd <= 8'd0; rd_pend <= 1'b0;
            ph <= 1'b0; hi <= 8'd0; wp <= 5'd0; cidx <= 3'd0;
            prog_addr <= 5'd0; prog_data <= 16'd0; tx_din <= 8'd0;
        end else if (cs_fall) begin
            bitcnt <= 3'd0; tx_shift <= 8'd0; ld <= 1'b0; first <= 1'b1;
            cmd <= 8'd0; rd_pend <= 1'b0; ph <= 1'b0; cidx <= 3'd0;
        end else if (cs_active) begin
            if (sck_fall) begin
                if (ld) begin
                    tx_shift <= resp;
                    ld       <= 1'b0;
                end else begin
                    tx_shift <= {tx_shift[6:0], 1'b0};
                end
            end
            if (sck_rise) begin
                rx_shift <= byte_in;
                bitcnt   <= bitcnt + 3'd1;
                if (bitcnt == 3'd7) begin
                    ld       <= 1'b1;
                    resp     <= 8'd0;
                    if (first) begin
                        first <= 1'b0;
                        cmd   <= byte_in;
                        ph    <= 1'b0;
                        cidx  <= 3'd0;
                        wp    <= 5'd0;
                        rd_pend <= (byte_in == 8'h05);
                        if (byte_in == 8'h05 && !rx_empty) resp <= rx_head;   // empty FIFO reads as 0
                        if (byte_in == 8'h06) resp <= status;
                    end else begin
                        case (cmd)
                            8'h01: begin
                                if (!ph) begin
                                    hi <= byte_in; ph <= 1'b1;
                                end else begin
                                    prog_we   <= 1'b1;
                                    prog_addr <= wp;
                                    prog_data <= {hi, byte_in};
                                    wp        <= wp + 5'd1;
                                    ph        <= 1'b0;
                                end
                            end
                            8'h02: begin
                                case (cidx)
                                    3'd0: cfg_out_base  <= byte_in;
                                    3'd1: cfg_out_count <= byte_in;
                                    3'd2: cfg_set_base  <= byte_in;
                                    3'd3: cfg_set_count <= byte_in;
                                    3'd4: cfg_in_base   <= byte_in;
                                    3'd5: cfg_jmp_pin   <= byte_in;
                                    3'd6: cfg_od_mask   <= byte_in;
                                    default: ;
                                endcase
                                if (cidx != 3'd7) cidx <= cidx + 3'd1;
                            end
                            8'h03: begin
                                run      <= byte_in[0];
                                core_clr <= byte_in[1];
                            end
                            8'h04: begin
                                tx_push <= 1'b1;
                                tx_din  <= byte_in;
                            end
                            8'h05: begin
                                if (rd_pend && !rx_empty) rx_pop <= 1'b1;
                                rd_pend <= 1'b0;
                            end
                            8'h06: resp <= status;
                            default: ;
                        endcase
                    end
                end
            end
        end
    end
endmodule
