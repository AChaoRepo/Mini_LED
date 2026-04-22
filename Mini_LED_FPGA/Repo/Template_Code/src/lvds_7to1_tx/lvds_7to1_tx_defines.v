// =============================================================================
// LVDS TX 配置开关
// -----------------------------------------------------------------------------
// 本文件定义参考 LVDS 发送器的编译期开关。
// 当前 MiniLED 工程配置为：
// - TLVDS 输出缓冲
// - 内部 RPLL 生成串行时钟
// - 单路 LVDS
// - VESA 映射
// - RGB888 输入
// - 7:1 时钟图样 1100011
// =============================================================================

// 物理接口所使用的输出缓冲类型。
`define USE_TLVDS_OBUF
// `define USE_ELVDS_OBUF

// -----------------------------------------------------------------------------
// 串行时钟来源。
// 若不定义 TX_USE_EXTERNAL_CLK，则在模块内部生成串行时钟。
// `define TX_USE_EXTERNAL_CLK

`ifdef TX_USE_EXTERNAL_CLK
`else
    `define TX_USE_RPLL
    // `define TX_USE_PLLVR
`endif

// -----------------------------------------------------------------------------
// 通道数量选择。
`define TX_ONE_CHANNEL
// `define TX_TWO_CHANNEL

`ifdef TX_TWO_CHANNEL
    `define TX_TWO_CHANNEL_ONE_CLOCK
    // `define TX_TWO_CHANNEL_TWO_CLOCK
`endif

// 像素映射标准。
`define TX_VESA
// `define TX_JEIDA

// 输入颜色位宽。
`define TX_RGB888
// `define TX_RGB666

// 输出到 LVDS 时钟通道上的训练图样。
`define TX_CLK_PATTERN_1100011
// `define TX_CLK_PATTERN_1100001
