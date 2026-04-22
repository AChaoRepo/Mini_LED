module i2c_top(
    input I_clk,
    input I_reset,

    inout wire sda,
    output wire scl,

    output reg [11:0] O_bright_data
);

// =============================================================================
// i2c_top 模块说明
// -----------------------------------------------------------------------------
// 本模块是构建在 i2c_controller 之上的 AP3216 事务级访问调度器。
//
// 访问顺序如下：
// 1. 写入 0x00 = 0x01，开启 ALS 模式。
// 2. 读取寄存器 0x0D，获取 ALS 高位。
// 3. 读取寄存器 0x0C，获取 ALS 低位。
// 4. 将二者拼接成一个 12bit 亮度样本。
//
// i2c_controller 负责逐字节 I2C 时序，本模块负责决定下一步访问哪个寄存器，
// 以及如何拼接返回数据。
// =============================================================================

reg [7:0] data_in;

reg start;
reg read_enable;
reg write_enable;

reg [12:0] cnt_5000;
reg [13:0] cnt_10000;

wire [7:0] O_data_out;
wire       busy;

// 事务级状态机状态定义。
localparam START       = 3'b000;
localparam WRITE_START = 3'b001;
localparam READ_START  = 3'b010;
localparam WAITING     = 3'b011;
localparam WAIT_STOP   = 3'b100;
localparam STOP        = 3'b101;

// 本访问流程中会用到的 AP3216 寄存器字节。
wire [7:0] init_data_0;
wire [7:0] init_data_1;
wire [7:0] read_data_0;
wire [7:0] read_data_1;

reg  [2:0] state;
reg  [2:0] next_state;
reg  [7:0] data[3:0];
reg  [2:0] data_count;
reg        RW;
reg [11:0] getData;
reg        init_flag;

// 控制器侧辅助时钟。
reg        clk;
reg [7:0]  clk_cnt;

// 表示“先虚写寄存器地址，再重复起始后读取”的阶段。
reg dummy_write;

// 本设计用到的 AP3216 寄存器定义：
// 0x00 = 系统配置寄存器
// 0x01 = 用于开启 ALS 模式的配置值
// 0x0D = ALS 高字节（高 4bit 有效）
// 0x0C = ALS 低字节
assign init_data_0 = 8'h00;
assign init_data_1 = 8'h01;
assign read_data_0 = 8'h0d;
assign read_data_1 = 8'h0c;

// 对板级时钟进行分频，生成控制器侧辅助时钟。
always @(posedge I_clk or negedge I_reset) begin
    if (!I_reset) begin
        clk_cnt <= 8'd0;
        clk     <= 0;
    end
    else begin
        if (clk_cnt == 124) begin
            clk_cnt <= 0;
            clk     <= ~clk;
        end
        else begin
            clk_cnt <= clk_cnt + 1'b1;
        end
    end
end

// -----------------------------------------------------------------------------
// 事务调度状态机。
// 这里以 SCL 边沿为节拍，因为底层控制器是按 I2C 时钟相位推进字节事务的。
always @(posedge scl or negedge I_reset) begin
    if (!I_reset) begin
        next_state   <= START;
        state        <= START;
        start        <= 0;
        read_enable  <= 0;
        write_enable <= 0;
        data_in      <= 0;
        getData      <= 0;

        data[0]      <= init_data_0;
        data[1]      <= init_data_1;
        data[2]      <= read_data_0;
        data[3]      <= read_data_1;

        data_count   <= 0;
        RW           <= 1;
    end
    else begin
        state        = next_state;
        start        <= 0;
        write_enable <= 0;
        read_enable  <= 0;

        case (state)
            // 决定下一次底层事务是写还是读。
            START: begin
                if (RW) begin
                    start        <= 1;
                    write_enable <= 1;
                    next_state   <= WRITE_START;
                end
                else begin
                    start        <= 1;
                    read_enable  <= 1;
                    next_state   <= READ_START;
                end
            end

            // 将下一个待发送字节送给底层控制器。
            WRITE_START: begin
                data_in    <= data[data_count];
                next_state <= WAITING;
            end

            // 清空临时接收寄存器，等待读回结果。
            READ_START: begin
                getData    <= 0;
                next_state <= WAITING;
            end

            // 等待当前底层事务完成，再调度下一步 AP3216 访问动作。
            WAITING: begin
                if (busy) begin
                    if (RW == 0)
                        next_state <= WAITING;
                    else
                        next_state <= WAITING;
                end
                else begin
                    if (data_count == 0) begin
                        // 在写完寄存器地址后，继续发送配置数据字节。
                        start        <= 1;
                        write_enable <= 1;
                        data_count   <= data_count + 1'd1;
                        next_state   <= WRITE_START;
                    end
                    else if (data_count == 1) begin
                        // 配置写入完成，切换到读取寄存器的准备流程。
                        data_count   <= data_count + 1'd1;
                        RW           <= 1;
                        dummy_write  <= 1;
                        next_state   <= WAIT_STOP;
                    end
                    else if (data_count == 2) begin
                        if (dummy_write == 1) begin
                            // 先虚写目标寄存器地址，再发起重复起始读操作。
                            start       <= 1;
                            read_enable <= 1;
                            RW          <= 0;
                            next_state  <= READ_START;
                            dummy_write = ~dummy_write;
                        end
                        else begin
                            // 收到低字节。
                            getData[7:0] <= O_data_out;
                            data_count   <= data_count + 1'd1;
                            start        <= 1;
                            write_enable <= 1;
                            RW           <= 1;
                            dummy_write  <= 1;
                            next_state   <= WAIT_STOP;
                        end
                    end
                    else if (data_count == 3) begin
                        if (dummy_write == 1) begin
                            // 对第二个 ALS 寄存器重复同样的操作流程。
                            start       <= 1;
                            read_enable <= 1;
                            RW          <= 0;
                            next_state  <= READ_START;
                            dummy_write = ~dummy_write;
                        end
                        else begin
                            // 收到高 4bit，拼成完整的 12bit 样本。
                            getData[11:8] <= O_data_out[3:0];
                            data_count    <= 0;
                            RW            <= 0;
                            next_state    <= STOP;
                        end
                    end
                end
            end

            // 在相邻事务之间额外插入一个控制器周期。
            WAIT_STOP: begin
                next_state <= START;
            end

            // 输出拼接完成的 12bit ALS 样本，并返回到循环读取状态。
            STOP: begin
                O_bright_data <= getData;
                data_count    <= 2;
                RW            <= 1;
                dummy_write   <= 1;
                next_state    <= START;
            end

            default: begin
                state <= state;
            end
        endcase
    end
end

// 面向位级时序的底层 I2C 引擎。
i2c_controller i2c_controller_inst(
    .I_clk          (clk          ),
    .I_reset        (!I_reset     ),
    .I_start        (start        ),
    .I_data_in      (data_in      ),
    .I_write_enable (write_enable ),
    .I_read_enable  (read_enable  ),
    .O_data_out     (O_data_out   ),
    .O_busy         (busy         ),
    .scl            (scl          ),
    .sda            (sda          )
);

endmodule
