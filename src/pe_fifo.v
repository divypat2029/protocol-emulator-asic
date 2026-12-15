// 4-deep x 8-bit synchronous FIFO, first-word-fall-through read.
`default_nettype none
module pe_fifo (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clr,
    input  wire       push,
    input  wire [7:0] din,
    input  wire       pop,
    output wire [7:0] dout,
    output wire       empty,
    output wire       full
);
    reg [7:0] mem [0:3];
    reg [1:0] wp, rp;
    reg [2:0] cnt;

    assign dout  = mem[rp];
    assign empty = (cnt == 3'd0);
    assign full  = (cnt == 3'd4);

    wire do_push = push && !full;
    wire do_pop  = pop && !empty;

    always @(posedge clk) begin
        if (!rst_n || clr) begin
            wp  <= 2'd0;
            rp  <= 2'd0;
            cnt <= 3'd0;
        end else begin
            if (do_push) begin
                mem[wp] <= din;
                wp      <= wp + 2'd1;
            end
            if (do_pop) rp <= rp + 2'd1;
            cnt <= cnt + {2'b0, do_push} - {2'b0, do_pop};
        end
    end
endmodule
