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
//  [Code name   ] rgb_to_data_gray.v
//  [Description ] 灰度处理模块
//
// ====================================================================================

module rgb_to_data_gray(
    input               i_pix_clk,
    input               rst_n,
    input               data_de,

    input  [7:0]        data_r,
    input  [7:0]        data_g,
    input  [7:0]        data_b,

    output reg [7:0]    data_gray,
    output reg [10:0]   pix_x,
    output reg [10:0]   pix_y
);

// =============================================================================
// 模块说明
// -----------------------------------------------------------------------------
// - 将 RGB888 像素转换为 8bit 灰度值。
// - 以 data_de 作为有效门控，跟踪有效显示区域的 x/y 坐标。
// - 假定输入有效图像分辨率为 1280 x 800。
//
// 这里使用的亮度近似公式为：
// gray ~= 0.299 * R + 0.587 * G + 0.114 * B
// 在硬件中通过整数系数实现：
// gray = (306 * R + 601 * G + 117 * B) / 1024
// =============================================================================

// 有效显示区域内的横向像素计数器。
always @ (posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n)
        pix_x <= 11'd0;
    else if (data_de) begin
        if (pix_x == 11'd1280)
            pix_x <= 11'd1;
        else
            pix_x <= pix_x + 1'b1;
    end
    else
        pix_x <= 11'd0;
end

// 有效显示区域内的纵向行计数器。
always @ (posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n)
        pix_y <= 11'd1;
    else if (data_de) begin
        if (pix_x == 11'd1279) begin
            if (pix_y == 11'd800)
                pix_y <= 11'd1;
            else
                pix_y <= pix_y + 1'b1;
        end
    end
end

// 逐像素 RGB888 转灰度。
always @ (posedge i_pix_clk or negedge rst_n) begin
    if (!rst_n)
        data_gray <= 8'd0;
    else if (data_de)
        data_gray <= (10'd306 * data_r + 10'd601 * data_g + 10'd117 * data_b) / 10'd1024;
end

endmodule
