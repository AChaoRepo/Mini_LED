// ====================================================================================
//
//  .oooooo..o  o8o                                     oooooooooooo
// d8P'    `Y8  `"'                                    d'""""""d888'
// Y88bo.      oooo  oooo    ooo  .ooooo.  ooo. .oo.         .888P   ooo. .oo.
//  `"Y8888o.  `888   `88.  .8'  d88' `88b `888P"Y88b       d888'    `888P"Y88b
//      `"Y88b  888    `88..8'   888   888  888   888     .888P       888   888
// oo     .d8P  888     `888'    888   888  888   888    d888'    .P  888   888
// 8""88888P'  o888o     `8'     `Y8bod8P' o888o o888o .8888888888P  o888o o888o
//
//  [Code name   ] AP3216_driver.v
//  [Description ] AP3216 环境光传感器驱动
//
// ====================================================================================

module AP3216_driver (
    input I_clk,
    input I_reset,

    // 连接 AP3216 环境光传感器的 I2C 总线。
    inout wire sda,
    output wire scl,

    // 输出到背光路径的平滑 8bit 亮度因子。
    output reg [7:0] O_bright_data
);

// =============================================================================
// AP3216_driver 模块说明
// -----------------------------------------------------------------------------
// 本模块将 AP3216 原始环境光采样值转换为稳定的 8bit 亮度因子。
//
// 底层 I2C 事务由 i2c_top 完成，本模块额外实现：
// 1. 最近 ALS 样本的滑动平均
// 2. 大幅变化的延迟确认
// 3. 逐步爬升/下降的亮度调整，避免背光突变
// =============================================================================

wire [11:0] bright_data;

// 主亮度平滑状态机。
localparam DECTECT = 2'b00;
localparam WAIT    = 2'b01;
localparam CHANGE  = 2'b10;

reg [1:0] state;
reg [1:0] next_state;

// 亮度寄存器说明：
// - last_bright     ：上一次确认接受的 ALS 亮度
// - target_bright   ：下一次确认后的目标亮度
// - new_bright_data ：当前正在平滑逼近的输出亮度
reg [11:0] last_bright;
reg [11:0] target_bright;
reg [11:0] new_bright_data;

// 亮度平滑策略所需的延时寄存器。
reg        ms_delay_flag;
reg [26:0] ms_delay_count;
reg        s_delay_flag;
reg [30:0] s_delay_count;

// 早期分频实验留下的寄存器，当前逻辑没有实际使用。
reg clk_25M;
always @(posedge I_clk) begin
    if (!I_reset)
        clk_25M <= 0;
    else
        clk_25M <= ~clk_25M;
end

// 将内部 12bit 亮度值转换为 8bit 缩放因子，并强制保留一个最小可见亮度。
always @(posedge I_clk) begin
    if (new_bright_data < 64)
        O_bright_data <= 8'd4;
    else
        O_bright_data <= new_bright_data >> 4;
end

// -----------------------------------------------------------------------------
// 主状态机：
// DECTECT -> 观察是否出现大幅亮度变化
// WAIT    -> 等待并确认这种变化是否持续存在
// CHANGE  -> 平滑地逼近新的目标亮度
always @(posedge I_clk or negedge I_reset) begin
    if (!I_reset) begin
        s_delay_flag    <= 0;
        s_delay_count   <= 'd50_000_000;
        ms_delay_flag   <= 0;
        ms_delay_count  <= 'd50_000;

        last_bright     <= 12'd2048;
        target_bright   <= 12'd2048;
        new_bright_data <= 12'd2048;

        state           <= DECTECT;
        next_state      <= DECTECT;
    end
    else begin
        state = next_state;
        case (state)
            // 判断当前 ALS 读数与上一稳定值差异是否足够大，
            // 是否需要进入确认等待阶段。
            DECTECT: begin
                if (bright_data < last_bright + 1500 || bright_data > last_bright - 1500) begin
                    s_delay_flag <= 1;
                    next_state   <= WAIT;
                end
                else begin
                    last_bright <= bright_data;
                    next_state  <= DECTECT;
                end
            end

            // 等待一段观察窗口，确认亮度变化不是短时抖动。
            WAIT: begin
                if (s_delay_flag == 1) begin
                    if (s_delay_count == 0) begin
                        s_delay_count <= 'd100_000_000;
                        s_delay_flag  <= !s_delay_flag;
                        next_state    <= WAIT;
                    end
                    else begin
                        s_delay_count <= s_delay_count - 1'b1;
                        next_state    <= WAIT;
                    end
                end
                else begin
                    if (als_avg > last_bright + 1500 || als_avg < last_bright - 1500) begin
                        target_bright <= als_avg;
                        ms_delay_flag <= 1;
                        next_state    <= CHANGE;
                    end
                    else begin
                        last_bright <= als_avg;
                        next_state  <= DECTECT;
                    end
                end
            end

            // 每次只移动一步，让当前亮度平滑逼近目标亮度。
            CHANGE: begin
                if (ms_delay_flag == 1) begin
                    if (ms_delay_count == 0) begin
                        ms_delay_count <= 'd50_000;
                        ms_delay_flag  <= !ms_delay_flag;
                        next_state     <= CHANGE;
                    end
                    else begin
                        ms_delay_count <= ms_delay_count - 1'b1;
                        next_state     <= CHANGE;
                    end
                end
                else begin
                    if (new_bright_data > target_bright) begin
                        new_bright_data <= new_bright_data - 1'b1;
                        ms_delay_flag   = 1;
                        next_state      <= CHANGE;
                    end
                    else if (new_bright_data < target_bright) begin
                        new_bright_data <= new_bright_data + 1'b1;
                        ms_delay_flag   = 1;
                        next_state      <= CHANGE;
                    end
                    else begin
                        last_bright <= target_bright;
                        next_state  <= DECTECT;
                    end
                end
            end
        endcase
    end
end

// -----------------------------------------------------------------------------
// 10 个 ALS 样本的滑动平均窗口。
reg [11:0] als_value[9:0];
reg [11:0] als_avg;
reg [3:0]  als_cnt;
reg        als_100_clk;
reg [20:0] als_100_cnt;

// 持续计算滑动窗口内样本的平均值。
always @(posedge I_clk or negedge I_reset) begin
    if (!I_reset) begin
        als_avg <= 0;
    end
    else begin
        als_avg = (als_value[0] + als_value[1] + als_value[2] +
                   als_value[3] + als_value[4] + als_value[5] +
                   als_value[6] + als_value[7] + als_value[8] +
                   als_value[9]) / 10;
    end
end

// 将原始 ALS 数据采样到滑动窗口中。
always @(posedge als_100_clk or negedge I_reset) begin
    if (!I_reset) begin
        als_cnt <= 0;
    end
    else begin
        als_value[als_cnt] = bright_data;
        if (als_cnt == 9)
            als_cnt <= 0;
        else
            als_cnt <= als_cnt + 1'b1;
    end
end

// 生成 ALS 滑动窗口更新所需的低速辅助时钟。
always @(posedge I_clk or negedge I_reset) begin
    if (!I_reset) begin
        als_100_clk <= 0;
        als_100_cnt <= 'd249_999;
    end
    else if (als_100_cnt == 0) begin
        als_100_cnt <= 'd249_999;
        als_100_clk <= !als_100_clk;
    end
    else begin
        als_100_cnt <= als_100_cnt - 1'b1;
    end
end

// AP3216 的底层 I2C 事务引擎。
i2c_top i2c_top_inst (
    .I_clk         (I_clk       ),
    .I_reset       (I_reset     ),
    .sda           (sda         ),
    .scl           (scl         ),
    .O_bright_data (bright_data )
);

endmodule
