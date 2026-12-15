// Protocol emulator core: 8-bit pin-processor. Mirrors tools/iss.py cycle for cycle.
`default_nettype none
module pe_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        run,          // core executes while run=1
    input  wire        clr,          // synchronous clear of core state (pulse)
    // program memory write port (host)
    input  wire        prog_we,
    input  wire [4:0]  prog_addr,
    input  wire [15:0] prog_data,
    // configuration (host)
    input  wire [2:0]  cfg_out_base,
    input  wire [3:0]  cfg_out_count,
    input  wire [2:0]  cfg_set_base,
    input  wire [3:0]  cfg_set_count,
    input  wire [2:0]  cfg_in_base,
    input  wire [2:0]  cfg_jmp_pin,
    input  wire [7:0]  cfg_od_mask,
    // external pin levels (already synchronised)
    input  wire [7:0]  ext,
    // FIFO interfaces
    input  wire        tx_empty,
    input  wire [7:0]  tx_data,
    output wire        tx_pop,
    input  wire        rx_full,
    output wire        rx_push,
    output wire [7:0]  rx_din,
    // pin drive outputs
    output wire [7:0]  pin_out,
    output wire [7:0]  pin_oe,
    output reg         halted
);
    // ---------------- state ----------------
    reg [15:0] prog [0:31];
    reg [4:0]  pc;
    reg [7:0]  x, y, isr, osr;
    reg [7:0]  latch, oe;
    reg [2:0]  delay;

    assign rx_din = isr;

    // open-drain handling: latch=0 drives low, latch=1 releases
    assign pin_oe  = oe & ~(cfg_od_mask & latch);
    assign pin_out = latch & ~cfg_od_mask;

    // resolved pin levels as seen by the core
    wire [7:0] drive_hi  = pin_oe & pin_out;
    wire [7:0] drive_lo  = pin_oe & ~pin_out;
    wire [7:0] pins      = (ext | drive_hi) & ~drive_lo;

    // ---------------- decode ----------------
    wire [15:0] instr = prog[pc];
    wire [2:0]  op    = instr[15:13];
    wire [2:0]  dly   = instr[12:10];
    wire [4:0]  a     = instr[9:5];
    wire [4:0]  b     = instr[4:0];

    wire [3:0]  cnt_n = (b[3:0] == 4'd0) ? 4'd8 : b[3:0];
    wire [7:0]  cmask = 8'hFF >> (4'd8 - cnt_n);

    wire [15:0] pins_dbl = {pins, pins};
    wire [15:0] pins_sh  = pins_dbl >> cfg_in_base;           // rotate right by in_base
    wire [7:0]  pins_rot = pins_sh[7:0];

    // write `cnt` bits of `val` into `cur`, starting at pin `base` (wrapping around pin 7)
    function [7:0] wr;
        input [7:0] cur;
        input [7:0] val;
        input [2:0] base;
        input [3:0] cnt;
        reg [7:0]  m;
        reg [15:0] mr16;
        reg [15:0] vr16;
        begin
            m    = (cnt >= 4'd8) ? 8'hFF : ((8'd1 << cnt) - 8'd1);
            mr16 = {m,   m}   >> (4'd8 - {1'b0, base});
            vr16 = {val, val} >> (4'd8 - {1'b0, base});
            wr   = (cur & ~mr16[7:0]) | (vr16[7:0] & mr16[7:0]);
        end
    endfunction

    // ---------------- next-state logic ----------------
    reg [4:0] n_pc;
    reg [7:0] n_x, n_y, n_isr, n_osr, n_latch, n_oe;
    reg       n_halt;
    reg       stall;
    reg [7:0] t;          // scratch
    reg       taken;
    reg       tx_pop_c, rx_push_c;

    always @* begin
        n_pc    = pc + 5'd1;
        n_x     = x;
        n_y     = y;
        n_isr   = isr;
        n_osr   = osr;
        n_latch = latch;
        n_oe    = oe;
        n_halt  = 1'b0;
        stall   = 1'b0;
        tx_pop_c  = 1'b0;
        rx_push_c = 1'b0;
        t       = 8'd0;
        taken   = 1'b0;

        case (op)
            3'd0: begin // JMP
                case (a)
                    5'd0: taken = 1'b1;
                    5'd1: taken = (x == 8'd0);
                    5'd2: begin taken = (x != 8'd0); n_x = x - 8'd1; end
                    5'd3: taken = (y == 8'd0);
                    5'd4: begin taken = (y != 8'd0); n_y = y - 8'd1; end
                    5'd5: taken = pins[cfg_jmp_pin];
                    5'd6: taken = ~pins[cfg_jmp_pin];
                    default: taken = 1'b0;
                endcase
                if (taken) n_pc = b;
            end
            3'd1: begin // WAIT
                stall = (pins[a[2:0]] != a[4]);
            end
            3'd2: begin // IN
                case (a)
                    5'd0: t = pins_rot;
                    5'd1: t = x;
                    5'd2: t = y;
                    default: t = 8'd0;
                endcase
                t = t & cmask;
                n_isr = (isr >> cnt_n) | (t << (4'd8 - cnt_n));
            end
            3'd3: begin // OUT
                t     = osr & cmask;
                n_osr = osr >> cnt_n;
                case (a)
                    5'd0: n_latch = wr(latch, t, cfg_out_base, cfg_out_count);
                    5'd1: n_x = t;
                    5'd2: n_y = t;
                    5'd3: n_oe = wr(oe, t, cfg_out_base, cfg_out_count);
                    default: ;
                endcase
            end
            3'd4: begin // PUSH / PULL
                if (a[0]) begin // PULL
                    if (!tx_empty) begin
                        n_osr  = tx_data;
                        tx_pop_c = 1'b1;
                    end else if (a[1]) begin
                        stall = 1'b1;
                    end else begin
                        n_osr = x;
                    end
                end else begin // PUSH
                    if (!rx_full) begin
                        rx_push_c = 1'b1;
                        n_isr   = 8'd0;
                    end else if (a[1]) begin
                        stall = 1'b1;
                    end else begin
                        n_isr = 8'd0;      // non-blocking push on a full FIFO drops the byte
                    end
                end
            end
            3'd5: begin // MOV
                case (b[2:0])
                    3'd0: t = x;
                    3'd1: t = y;
                    3'd2: t = pins_rot;
                    3'd3: t = 8'd0;
                    3'd4: t = isr;
                    3'd5: t = osr;
                    3'd6: t = {6'd0, rx_full, tx_empty};
                    default: t = 8'd0;
                endcase
                if (b[4:3] == 2'd1)      t = ~t;
                else if (b[4:3] == 2'd2) t = {t[0],t[1],t[2],t[3],t[4],t[5],t[6],t[7]};
                case (a)
                    5'd0: n_x = t;
                    5'd1: n_y = t;
                    5'd2: n_latch = wr(latch, t, cfg_out_base, cfg_out_count);
                    5'd3: n_isr = t;
                    5'd4: n_osr = t;
                    default: ;
                endcase
            end
            3'd6: begin // SET
                t = {3'd0, b};
                case (a)
                    5'd0: n_latch = wr(latch, t, cfg_set_base, cfg_set_count);
                    5'd1: n_x = t;
                    5'd2: n_y = t;
                    5'd3: n_oe = wr(oe, t, cfg_set_base, cfg_set_count);
                    default: ;
                endcase
            end
            default: begin // MISC
                if (a == 5'd1) begin
                    n_halt = 1'b1;
                    n_pc   = pc;
                end
            end
        endcase
    end

    // ---------------- sequential ----------------
    wire exec_now = run && !halted && (delay == 3'd0);
    assign tx_pop  = tx_pop_c  && exec_now;
    assign rx_push = rx_push_c && exec_now;

    always @(posedge clk) begin
        if (prog_we) prog[prog_addr] <= prog_data;
    end


    always @(posedge clk) begin
        if (!rst_n || clr) begin
            pc     <= 5'd0;
            x      <= 8'd0;
            y      <= 8'd0;
            isr    <= 8'd0;
            osr    <= 8'd0;
            latch  <= 8'd0;
            oe     <= 8'd0;
            delay  <= 3'd0;
            halted <= 1'b0;
        end else if (run && !halted) begin
            if (delay != 3'd0) begin
                delay <= delay - 3'd1;
            end else if (!stall) begin
                pc     <= n_pc;
                x      <= n_x;
                y      <= n_y;
                isr    <= n_isr;
                osr    <= n_osr;
                latch  <= n_latch;
                oe     <= n_oe;
                delay  <= dly;
                halted <= n_halt;
            end
        end
    end
endmodule
