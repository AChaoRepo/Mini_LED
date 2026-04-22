module i2c_controller (
    input  wire       I_clk,           // 控制器侧时钟
    input  wire       I_reset,         // 高有效复位
    input  wire       I_start,         // 启动一次字节事务
    input  wire [7:0] I_data_in,       // 写操作时待发送的数据字节
    input  wire       I_write_enable,  // 请求写事务
    input  wire       I_read_enable,   // 请求读事务
    output reg  [7:0] O_data_out,      // 读操作采样得到的数据字节
    output reg        O_busy,          // 事务进行中标志
    output reg        scl,             // 生成的 I2C 时钟
    inout  wire       sda              // 双向 I2C 数据线
);

// =============================================================================
// i2c_controller 模块说明
// -----------------------------------------------------------------------------
// 本模块是位级 I2C 引擎。
//
// 职责包括：
// - 从本地控制时钟生成 SCL
// - 根据协议阶段驱动或释放 SDA
// - 发送从设备地址与 R/W 位
// - 移位发送写数据或采样读取数据
// - 观察 ACK/NACK，并在一个字节事务结束后退出
//
// 上层模块 i2c_top 决定下一步要写哪个字节、读哪个字节。
// =============================================================================

localparam IDLE       = 3'b000;
localparam START      = 3'b001;
localparam SEND_ADDR  = 3'b010;
localparam SEND_RW    = 3'b011;
localparam WAIT_ACK   = 3'b100;
localparam WRITE_DATA = 3'b101;
localparam READ_DATA  = 3'b110;
localparam STOP       = 3'b111;

reg [2:0] state;
reg [2:0] next_state;
reg [3:0] bit_cnt;
reg       sda_out;
reg       sda_enable;
wire [6:0] i2c_addr;
wire       raw_sda;
wire       sda_in;
reg        rw_flag;
reg        mode_change;
reg        sda_rw_change;
reg        data_to_write;
reg        addr_to_write;
reg [1:0]  clk_count;

// 开漏风格的 SDA 方向控制。
assign sda    = sda_enable ? sda_out : 1'bz;
assign sda_in = sda;

// AP3216 的 7bit 从设备地址。
assign i2c_addr = 7'h1E;

// -----------------------------------------------------------------------------
// SCL 生成逻辑。
// 状态机在 clk_count 的不同子相位上推进，从而让 SDA 能避开关键 SCL 边沿更新。
always @(posedge I_clk or posedge I_reset) begin
    if (I_reset) begin
        clk_count <= 0;
        scl       <= 0;
    end
    else if (clk_count == 0) begin
        scl       <= ~scl;
        clk_count <= clk_count + 1'b1;
    end
    else if (clk_count == 2) begin
        scl       <= ~scl;
        clk_count <= clk_count + 1'b1;
    end
    else if (clk_count == 3) begin
        clk_count <= 1'b0;
    end
    else begin
        clk_count <= clk_count + 1'b1;
    end
end

// 在稳定的内部相位上锁存当前地址位/数据位。
always @(posedge I_clk or posedge I_reset) begin
    if (I_reset) begin
        state <= IDLE;
    end
    else begin
        if (clk_count == 1) begin
            data_to_write <= I_data_in[bit_cnt];
            addr_to_write <= i2c_addr[bit_cnt];
            state         <= next_state;
        end
    end
end

// -----------------------------------------------------------------------------
// 主位级控制器。
always @(posedge I_clk or posedge I_reset) begin
    if (I_reset) begin
        next_state  <= IDLE;
        O_busy      <= 0;
        O_data_out  <= 0;
        sda_out     <= 1;
        sda_enable  <= 0;
    end
    else if (clk_count == 1) begin
        if (mode_change) begin
            sda_out     <= 0;
            mode_change <= 0;
        end
    end
    else if (clk_count == 2) begin
        if (sda_rw_change == 1) begin
            sda_enable    <= ~sda_enable;
            sda_rw_change <= 0;
        end
    end
    else if (clk_count == 3) begin
        case (state)
            // 空闲等待，直到上层发起读或写事务。
            IDLE: begin
                O_busy <= 0;
                if (I_start) begin
                    if (I_write_enable) begin
                        O_busy     <= 1;
                        rw_flag    <= 0;
                        next_state <= START;
                    end
                    else if (I_read_enable) begin
                        O_busy     <= 1;
                        rw_flag    <= 1;
                        next_state <= START;
                    end
                    else begin
                        next_state <= IDLE;
                    end
                end
                else begin
                    next_state <= IDLE;
                end
            end

            // 产生 I2C 起始条件，并准备开始移位发送地址。
            START: begin
                sda_enable  <= 1;
                mode_change <= 1;
                next_state  <= SEND_ADDR;
                bit_cnt     <= 6;
            end

            // 发送 7bit 从设备地址，高位先发。
            SEND_ADDR: begin
                sda_out <= addr_to_write;
                if (bit_cnt == 0) begin
                    next_state <= SEND_RW;
                    bit_cnt    <= 4'd7;
                end
                else begin
                    bit_cnt <= bit_cnt - 1'b1;
                end
            end

            // 发送读写方向位。
            SEND_RW: begin
                sda_out       <= rw_flag;
                sda_rw_change <= 1;
                next_state    <= WAIT_ACK;
            end

            // 等待 ACK/NACK，并决定后续是继续数据阶段还是结束。
            WAIT_ACK: begin
                if (rw_flag == 1 && sda_enable == 1) begin
                    sda_out    <= 1;
                    O_busy     <= 0;
                    next_state <= STOP;
                end
                else if (sda_in == 0) begin
                    if (O_busy) begin
                        if (rw_flag == 0)
                            next_state <= WRITE_DATA;
                        else
                            next_state <= READ_DATA;
                    end
                    else if (I_write_enable) begin
                        O_busy     <= 1;
                        bit_cnt    <= 4'd7;
                        next_state <= WRITE_DATA;
                    end
                    else if (I_read_enable) begin
                        O_busy     <= 1;
                        rw_flag    <= 1;
                        sda_out    <= 1;
                        next_state <= START;
                    end
                    else begin
                        sda_rw_change <= 1;
                        next_state    <= STOP;
                    end
                end
                else begin
                    next_state <= STOP;
                end
            end

            // 移位发送一个数据字节。
            WRITE_DATA: begin
                sda_enable <= 1;
                sda_out    <= data_to_write;
                if (bit_cnt == 0) begin
                    O_busy        <= 0;
                    bit_cnt       <= 4'd7;
                    sda_rw_change <= 1;
                    next_state    <= WAIT_ACK;
                end
                else begin
                    bit_cnt <= bit_cnt - 1'b1;
                end
            end

            // 从从设备采样一个数据字节。
            READ_DATA: begin
                sda_enable       <= 0;
                O_data_out[bit_cnt] <= sda_in;
                if (bit_cnt == 0) begin
                    bit_cnt       <= 4'd7;
                    sda_rw_change <= 1;
                    next_state    <= STOP;
                end
                else begin
                    bit_cnt <= bit_cnt - 1'b1;
                end
            end

            // 释放 SDA 为高，形成停止条件。
            STOP: begin
                sda_out    <= 1;
                next_state <= IDLE;
            end
        endcase
    end
    else begin
        next_state <= next_state;
    end
end

endmodule
