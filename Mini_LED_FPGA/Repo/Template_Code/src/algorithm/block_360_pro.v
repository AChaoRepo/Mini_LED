// ====================================================================================
//
//  .oooooo..o                                   o8o
// d8P'    `Y8                                   `"'
// Y88bo.      oooo  oooo  ooo. .oo.   oooo d8b oooo    oooooooo
//  `"Y8888o.  `888  `888  `888P"Y88b  `888""8P `888   d'""7d8P
//      `"Y88b  888   888   888   888   888      888     .d8P'
// oo     .d8P  888   888   888   888   888      888   .d8P'  .P
// 8""88888P'   `V88V"V8P' o888o o888o d888b    o888o d8888888P
//
//  [Code name   ] block_360_pro.v
//  [Description ] 360-zone backlight algorithm
//
// ====================================================================================

module block_360_pro(
    input               i_pix_clk,
    input               rst_n,
    input               data_de,
    input [10:0]        pix_x,
    input [10:0]        pix_y,
    input [7:0]         data_gray,
    input [1:0]         gray_mode,
    input               r_Vsync_0,
    input               r_Hsync_0,
    output reg [8:0]    cnt_360,
    output reg          flag_done,
    output reg [7:0]    buf_360_flatted
);

localparam MODE_DESKTOP = 2'b01;
localparam MODE_VIDEO   = 2'b10;
localparam MODE_MIXED   = 2'b11;

localparam H_TOTAL = 11'd1280;
localparam V_TOTAL = 11'd800;

reg                 flag;
reg [7:0]           max_gray;
reg [13:0]          ave_sum_h;
reg [24*14-1:0]     ave_sum_v;
reg [5:0]           cnt_h53;
reg [4:0]           cnt_h24;
reg [5:0]           cnt_v53;
reg [24*8-1:0]      max_buf;

reg [7:0] history0 [0:359];
reg [7:0] history1 [0:359];
reg [7:0] history2 [0:359];
reg [7:0] history3 [0:359];
reg [7:0] history4 [0:359];

wire                 zone_done;
wire [7:0]           hist0_cur;
wire [7:0]           hist1_cur;
wire [7:0]           hist2_cur;
wire [7:0]           hist3_cur;
wire [7:0]           hist4_cur;
wire [7:0]           BL_max;
wire [7:0]           BL_ave;
wire [7:0]           BL_diff;
wire [7:0]           max_gray_now;
wire [13:0]          ave_sum_h_now;
wire [13:0]          ave_row_now;
wire [13:0]          ave_sum_v_now;

wire [10:0]          desktop_raw_sum;
wire [10:0]          video_raw_sum;
wire [10:0]          mixed_high_sum;
wire [10:0]          mixed_low_sum;
wire [7:0]           desktop_raw;
wire [7:0]           video_raw;
wire [7:0]           mixed_raw;

wire [10:0]          desktop_filtered_sum;
wire [9:0]           video_filtered_sum;
wire [9:0]           mixed_filtered_sum;
wire [7:0]           desktop_filtered;
wire [7:0]           video_filtered;
wire [7:0]           mixed_filtered;

reg  [7:0]          selected_raw;
reg  [7:0]          selected_filtered;

assign zone_done = data_de && flag && (cnt_h53 == 6'd52) && (cnt_v53 == 6'd52);

assign hist0_cur = history0[cnt_360];
assign hist1_cur = history1[cnt_360];
assign hist2_cur = history2[cnt_360];
assign hist3_cur = history3[cnt_360];
assign hist4_cur = history4[cnt_360];

assign max_gray_now = (cnt_h53 == 6'd0) ? data_gray : ((data_gray > max_gray) ? data_gray : max_gray);
assign ave_sum_h_now = (cnt_h53 == 6'd0) ? {6'd0, data_gray} : (ave_sum_h + {6'd0, data_gray});
assign ave_row_now = ave_sum_h_now / 14'd53;
assign ave_sum_v_now = (cnt_h53 == 6'd52) ? (ave_sum_v[(cnt_h24 * 14) +: 14] + ave_row_now)
                                           : ave_sum_v[(cnt_h24 * 14) +: 14];

assign BL_max  = (max_gray_now > max_buf[(cnt_h24 * 8) +: 8]) ? max_gray_now : max_buf[(cnt_h24 * 8) +: 8];
assign BL_ave  = ave_sum_v_now / 14'd53;
assign BL_diff = BL_max - BL_ave;

assign desktop_raw_sum = ({3'b0, BL_ave} << 2) + ({3'b0, BL_ave} << 1) + {3'b0, BL_ave} + {3'b0, BL_max};
assign video_raw_sum   = ({3'b0, BL_max} << 2) + ({3'b0, BL_max} << 1) + {3'b0, BL_max} + {3'b0, BL_ave};
assign mixed_high_sum  = ({3'b0, BL_max} << 1) + {3'b0, BL_max} + ({3'b0, BL_ave} << 2) + {3'b0, BL_ave};
assign mixed_low_sum   = ({3'b0, BL_max} << 2) + {3'b0, BL_max} + ({3'b0, BL_ave} << 1) + {3'b0, BL_ave};

assign desktop_raw = desktop_raw_sum / 11'd8;
assign video_raw   = video_raw_sum / 11'd8;
assign mixed_raw   = (BL_diff > 8'd96) ? (mixed_high_sum / 11'd8) : (mixed_low_sum / 11'd8);

assign desktop_filtered_sum = {3'b0, hist0_cur} + {3'b0, hist1_cur} + {3'b0, hist2_cur} +
                              {3'b0, hist3_cur} + {3'b0, hist4_cur} + {3'b0, desktop_raw};
assign video_filtered_sum   = {2'b0, hist0_cur} + {2'b0, video_raw} + {2'b0, video_raw} + {2'b0, video_raw};
assign mixed_filtered_sum   = {2'b0, hist0_cur} + {2'b0, hist1_cur} + {2'b0, mixed_raw} + {2'b0, mixed_raw};

assign desktop_filtered = desktop_filtered_sum / 11'd6;
assign video_filtered   = video_filtered_sum / 10'd4;
assign mixed_filtered   = mixed_filtered_sum / 10'd4;

always @* begin
    case (gray_mode)
        MODE_DESKTOP: begin
            selected_raw      = desktop_raw;
            selected_filtered = desktop_filtered;
        end

        MODE_VIDEO: begin
            selected_raw      = video_raw;
            selected_filtered = video_filtered;
        end

        MODE_MIXED: begin
            selected_raw      = mixed_raw;
            selected_filtered = mixed_filtered;
        end

        default: begin
            selected_raw      = mixed_raw;
            selected_filtered = mixed_filtered;
        end
    endcase
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        flag <= 1'b0;
    end
    else if ((pix_x > 11'd3) && (pix_x <= H_TOTAL - 11'd4) &&
             (pix_y > 11'd2) && (pix_y <= V_TOTAL - 11'd3)) begin
        flag <= 1'b1;
    end
    else begin
        flag <= 1'b0;
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt_h53 <= 6'd0;
    end
    else if (data_de && flag) begin
        if (cnt_h53 == 6'd52)
            cnt_h53 <= 6'd0;
        else
            cnt_h53 <= cnt_h53 + 1'b1;
    end
    else if (!flag) begin
        cnt_h53 <= 6'd0;
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt_h24 <= 5'd0;
    end
    else if (data_de && flag) begin
        if (cnt_h53 == 6'd52) begin
            if (cnt_h24 == 5'd23)
                cnt_h24 <= 5'd0;
            else
                cnt_h24 <= cnt_h24 + 1'b1;
        end
    end
    else if (r_Hsync_0) begin
        cnt_h24 <= 5'd0;
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt_v53 <= 6'd0;
    end
    else if (data_de && flag) begin
        if ((cnt_h53 == 6'd52) && (cnt_h24 == 5'd23)) begin
            if (cnt_v53 == 6'd52)
                cnt_v53 <= 6'd0;
            else
                cnt_v53 <= cnt_v53 + 1'b1;
        end
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt_360 <= 9'd0;
    end
    else if (data_de && flag) begin
        if (zone_done) begin
            if (cnt_360 == 9'd359)
                cnt_360 <= 9'd0;
            else
                cnt_360 <= cnt_360 + 1'b1;
        end
    end
    else if (r_Vsync_0) begin
        cnt_360 <= 9'd0;
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        max_gray <= 8'd0;
    end
    else if (data_de && flag) begin
        if (cnt_h53 == 6'd0)
            max_gray <= data_gray;
        else if (data_gray > max_gray)
            max_gray <= data_gray;
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        max_buf <= {(24*8){1'b0}};
    end
    else if (data_de && flag) begin
        if (cnt_h53 == 6'd52) begin
            if (cnt_v53 == 6'd52)
                max_buf[(cnt_h24 * 8) +: 8] <= 8'd0;
            else if (max_gray_now > max_buf[(cnt_h24 * 8) +: 8])
                max_buf[(cnt_h24 * 8) +: 8] <= max_gray_now;
        end
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        ave_sum_h <= 14'd0;
    end
    else if (data_de && flag) begin
        if (cnt_h53 == 6'd0)
            ave_sum_h <= {6'd0, data_gray};
        else
            ave_sum_h <= ave_sum_h + {6'd0, data_gray};
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        ave_sum_v <= {(24*14){1'b0}};
    end
    else if (data_de && flag) begin
        if (cnt_h53 == 6'd52) begin
            if (cnt_v53 == 6'd52)
                ave_sum_v[(cnt_h24 * 14) +: 14] <= 14'd0;
            else
                ave_sum_v[(cnt_h24 * 14) +: 14] <= ave_sum_v[(cnt_h24 * 14) +: 14] + ave_row_now;
        end
    end
end

always @(posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n) begin
        buf_360_flatted <= 8'd0;
        flag_done       <= 1'b0;
    end
    else begin
        flag_done <= zone_done;

        if (zone_done) begin
            buf_360_flatted     <= selected_filtered;
            history4[cnt_360]   <= history3[cnt_360];
            history3[cnt_360]   <= history2[cnt_360];
            history2[cnt_360]   <= history1[cnt_360];
            history1[cnt_360]   <= history0[cnt_360];
            history0[cnt_360]   <= selected_raw;
        end
    end
end

endmodule
