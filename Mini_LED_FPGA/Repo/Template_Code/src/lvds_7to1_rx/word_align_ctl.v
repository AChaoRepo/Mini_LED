module word_align_ctl
(
    input   wire        clk,             // 恢复出的像素时钟
    input   wire        rst,             // 异步复位
    input   wire [6:0]  clock_word,      // 来自 LVDS 时钟通道的解串字
    input   wire        align_enable,    // 位相位稳定后允许进行字对齐
    output  reg         slip,            // 脉冲触发解串器执行一次字滑移
    output  reg         clock_word_lock  // 检测到期望训练字时置位
);

// =============================================================================
// word_align_ctl 模块说明
// -----------------------------------------------------------------------------
// LVDS 时钟通道上会传输一个已知的 7 位训练图样。
// 在位级相位已经稳定之后，本模块会将每个恢复出的 7 位字与该图样比较：
// - 如果字不匹配，就发出一个单周期 slip 脉冲
// - 如果字匹配，就拉高 clock_word_lock
//
// 这是位对齐完成之后，最后一级“字边界”对齐逻辑。
// =============================================================================

`ifdef RX_CLK_PATTERN_1100011
    localparam RX_CLK_PT = 7'b1100011;
`endif

`ifdef RX_CLK_PATTERN_1100001
    localparam RX_CLK_PT = 7'b1100001;
`endif

reg [5:0] count;

// 小型自由运行计数器，用于限定 slip 脉冲宽度。
always @(posedge clk or posedge rst)
    if (rst)
        count <= 6'd0;
    else begin
        if (!align_enable)
            count <= 6'd0;
        else
            count <= count + 1'b1;
    end

// 当恢复出的字不是期望训练图样时，请求解串器执行一次字滑移。
always @(posedge clk or posedge rst)
    if (rst)
        slip <= 1'b0;
    else begin
        if ((count == 6'd1) && (clock_word != RX_CLK_PT))
            slip <= 1'b1;
        else if ((count == 6'd2) || !align_enable)
            slip <= 1'b0;
    end

// 锁定指示：当恢复出的时钟字匹配配置的训练图样时拉高。
always @(posedge clk or posedge rst) begin
    if (rst)
        clock_word_lock <= 1'b0;
    else if (clock_word == RX_CLK_PT)
        clock_word_lock <= 1'b1;
    else
        clock_word_lock <= 1'b0;
end

endmodule
