module pi_scene_gpio_if
(
    input         clk,
    input         rst_n,
    input         i_video_n,
    input         i_desktop_n,
    input         i_mixed_n,
    output reg [1:0] o_gray_mode
);

localparam MODE_DESKTOP = 2'b01;
localparam MODE_VIDEO   = 2'b10;
localparam MODE_MIXED   = 2'b11;

reg [1:0] video_sync;
reg [1:0] desktop_sync;
reg [1:0] mixed_sync;

wire video_active;
wire desktop_active;
wire mixed_active;

assign video_active   = ~video_sync[1];
assign desktop_active = ~desktop_sync[1];
assign mixed_active   = ~mixed_sync[1];

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        video_sync   <= 2'b11;
        desktop_sync <= 2'b11;
        mixed_sync   <= 2'b11;
        o_gray_mode  <= MODE_MIXED;
    end
    else begin
        video_sync   <= {video_sync[0], i_video_n};
        desktop_sync <= {desktop_sync[0], i_desktop_n};
        mixed_sync   <= {mixed_sync[0], i_mixed_n};

        case ({desktop_active, video_active, mixed_active})
            3'b100: o_gray_mode <= MODE_DESKTOP;
            3'b010: o_gray_mode <= MODE_VIDEO;
            3'b001: o_gray_mode <= MODE_MIXED;
            default: o_gray_mode <= MODE_MIXED;
        endcase
    end
end

endmodule
