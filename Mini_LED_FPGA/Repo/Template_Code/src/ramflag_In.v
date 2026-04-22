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
//  [Code name   ] ramflag_In.v
//  [Description ] Top Driver for Miniled Backlight
//
// ====================================================================================

module ramflag_In(
    input           clk             ,   // LED 驱动侧 25 MHz 时钟
    input           rst_n           ,

    // 分区算法输出的像素域顺序流。
    input           i_pix_clk       ,
    input [7:0]     I_light_reg     ,
    input [8:0]     cnt_360         ,
    input           flag_done       ,

    input [1:0]     mode_selector   ,
    input [7:0]     I_bright        ,

    output          sdbpflag_wire   ,
    output [15:0]   wtdina_wire     ,
    output [9:0]    wtaddr_wire
);

// =============================================================================
// ramflag_In 模块说明
// -----------------------------------------------------------------------------
// 分区背光算法在像素时钟域顺序输出 360 个分区值。本模块对这条顺序流
// 进行缓存，并周期性地转换成下游背光驱动辅助逻辑所需的地址/数据/触发格式。
//
// mode_selector 含义：
// 00 -> 固定全背光演示模式
// 01 -> 左右对比模式
// 10 -> 分区背光 + 环境光缩放
// 11 -> 仅分区背光
// =============================================================================

// 上电启动计数器：延迟输出，等待下游逻辑准备完成。
reg [11:0] cnt;
// 一次驱动更新突发所对应的主周期计数器。
reg [30:0] cnt1;
// 演示模式用的辅助计数器。
reg [9:0]  cnt2;
reg [13:0] cnt3;

// 该标志拉高后，允许开始输出周期性更新突发。
reg        flag = 'd0;
// 送往下游驱动链的写入突发起始脉冲。
reg        sdbpflag;
// 送往下游驱动链的地址/数据对。
reg [15:0] wtdina;
reg [9:0]  wtaddr;

// 用于存储 360 个分区亮度值的影子缓存。
reg [7:0]  light_reg[360-1:0];

// 算法在同一个周期给出 (cnt_360, I_light_reg)，这里延迟索引是为了让
// 写入编号与当前捕获到的分区值对齐。
reg [8:0]  cnt_360_delay;

assign sdbpflag_wire = sdbpflag;
assign wtdina_wire   = wtdina;
assign wtaddr_wire   = wtaddr;

// -----------------------------------------------------------------------------
// 复位后先等待一段时间，再允许周期性更新突发启动。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        flag <= 0;
        cnt  <= 0;
    end
    else if (cnt < 2500) begin
        flag <= 0;
        cnt  <= cnt + 1;
    end
    else if (cnt == 2500) begin
        flag <= 1;
    end
end

// 主更新突发周期计数器。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt1 <= 0;
    end
    else if (cnt1 >= 420_000) begin
        cnt1 <= 0;
    end
    else begin
        cnt1 <= cnt1 + 1;
    end
end

// 演示模式辅助时间计数器。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt2 <= 0;
    end
    else if (cnt1 == 0 && flag) begin
        if (cnt2 == 19)
            cnt2 <= 0;
        else
            cnt2 <= cnt2 + 1;
    end
end

// 演示模式辅助位置计数器。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        cnt3 <= 0;
    end
    else if (cnt1 == 1 && cnt2 == 0 && flag) begin
        if (cnt3 >= 359)
            cnt3 <= 0;
        else
            cnt3 <= cnt3 + 1;
    end
end

// 生成下游逻辑所需的更新突发触发脉冲。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        sdbpflag <= 0;
    end
    else if (cnt1 == 1 && flag) begin
        sdbpflag <= 1;
    end
    else if (cnt1 == 30 && flag) begin
        sdbpflag <= 0;
    end
end

// 为 360 个分区生成顺序写地址。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        wtaddr <= 0;
    end
    else if (cnt1 == 3) begin
        wtaddr <= 0;
    end
    else if (cnt1 > 4 && cnt1 <= 4 + 360 && flag) begin
        wtaddr <= wtaddr + 1;
    end
    else if (cnt1 > 4 + 360) begin
        wtaddr <= 0;
    end
end

// 将 360 分区顺序流写入影子缓存。
// 注意：这里从 i_pix_clk 跨到 clk，没有做显式 CDC 加固。
always @(posedge i_pix_clk) begin
    if (!rst_n) begin
        cnt_360_delay <= 0;
    end
    else if (flag_done) begin
        light_reg[cnt_360_delay] <= I_light_reg;
        cnt_360_delay            <= cnt_360;
    end
end

// 根据所选模式生成送往下游的 16bit 写数据。
always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        wtdina <= 0;
    end
    else begin
        case (mode_selector)
            // 固定全背光模式，用于点亮验证/参考显示。
            2'b00: begin
                if (cnt1 > 3 && cnt1 <= 364 && flag)
                    wtdina <= 8'hE0 * 255;
                else
                    wtdina <= 0;
            end

            // 左右对比模式：
            // 一半区域强制高亮，另一半跟随分区数据。
            2'b01: begin
                if (wtaddr % 24 == 0  || (wtaddr - 1)  % 24 == 0 || (wtaddr - 2)  % 24 == 0 ||
                    (wtaddr - 3) % 24 == 0 || (wtaddr - 4)  % 24 == 0 || (wtaddr - 5)  % 24 == 0 ||
                    (wtaddr - 6) % 24 == 0 || (wtaddr - 7)  % 24 == 0 || (wtaddr - 8)  % 24 == 0 ||
                    (wtaddr - 9) % 24 == 0 || (wtaddr - 10) % 24 == 0 || (wtaddr - 11) % 24 == 0) begin
                    wtdina <= 8'hE0 * 255;
                end
                else begin
                    wtdina <= light_reg[wtaddr] * 255;
                end
            end

            // 带环境光缩放的分区背光模式。
            2'b10: begin
                if (cnt1 > 3 && cnt1 <= 364 && flag)
                    wtdina <= light_reg[wtaddr] * I_bright;
                else
                    wtdina <= 0;
            end

            // 不叠加环境光缩放的纯分区背光模式。
            2'b11: begin
                if (cnt1 > 3 && cnt1 <= 364 && flag)
                    wtdina <= light_reg[wtaddr] * 255;
                else
                    wtdina <= 0;
            end

            // 兜底模式：全通道全亮。
            default: begin
                if (cnt1 > 3 && cnt1 <= 364 && flag)
                    wtdina <= 16'hffff;
                else
                    wtdina <= 0;
            end
        endcase
    end
end

endmodule
