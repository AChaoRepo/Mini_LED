// =============================================================================
// LVDS RX 配置开关
// -----------------------------------------------------------------------------
// 本文件集中定义参考 LVDS 接收器的编译期开关。
// 当前工程选择与 MiniLED 硬件相匹配的配置：
// - 手动相位模式
// - 内部 RPLL
// - 单路 LVDS
// - VESA 映射
// - RGB888 输出
// - 使用 CLKDIV 3.5 的 7:1 时钟模式
// =============================================================================

// -----------------------------------------------------------------------------
// RX 相位选择策略。
// AUTO_PHASE 允许位对齐状态机动态调整 PSDA。
// MANUAL_PHASE 跳过自动调节，直接使用固定相位。
// 本工程当前采用固定/手动相位路径。
// `define AUTO_PHASE
`define MANUAL_PHASE

`ifdef AUTO_PHASE
    `define AUTO_INIT_PHASE 4'd0
    // `define SIM
`endif

`ifdef MANUAL_PHASE
    `define RX_CLKOUTP_PHASE 4'd10
`endif

// -----------------------------------------------------------------------------
// RX 高速时钟的 PLL 来源选择。
`define RX_USE_RPLL
// `define RX_USE_PLLVR

// -----------------------------------------------------------------------------
// 通道数量选择。
// MiniLED 工程使用单路 LVDS，并带四对数据线。
`define RX_ONE_CHANNEL
// `define RX_TWO_CHANNEL

`ifdef RX_ONE_CHANNEL
    // 每条数据线的静态输入延时微调。
    `define D0_IODELAY 0
    `define D1_IODELAY 0
    `define D2_IODELAY 0
    `define D3_IODELAY 0
`endif

`ifdef RX_TWO_CHANNEL
    // `define DO0_IODELAY 0
    // `define DO1_IODELAY 0
    // `define DO2_IODELAY 0
    // `define DO3_IODELAY 0
    // `define DE0_IODELAY 0
    // `define DE1_IODELAY 0
    // `define DE2_IODELAY 0
    // `define DE3_IODELAY 0
`endif

// -----------------------------------------------------------------------------
// 像素映射标准。
`define RX_VESA
// `define RX_JEIDA

// 解串后的输出颜色位宽。
`define RX_RGB888
// `define RX_RGB666

// LVDS 数据流中期望看到的时钟训练图样。
`define RX_CLK_PATTERN_1100011
// `define RX_CLK_PATTERN_1100001

// 使用 7:1 LVDS 接口所需的 3.5 分频模式。
`define RX_USE_CLKDIV_3_5
