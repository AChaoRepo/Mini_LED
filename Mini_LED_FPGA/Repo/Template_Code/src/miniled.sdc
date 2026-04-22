//Copyright (C)2014-2024 GOWIN Semiconductor Corporation.
//All rights reserved.
//File Title: Timing Constraints file
//Tool Version: V1.9.10.02 
//Created Time: 2024-11-08 17:26:24

# -----------------------------------------------------------------------------
# 时序说明
# -----------------------------------------------------------------------------
# 本工程至少包含两个相互独立的时钟域：
# 1. 从 LVDS 输入流恢复出来的视频/像素时钟域。
# 2. 由外部 50 MHz 时钟驱动的板级控制时钟域。
#
# LVDS RX 内部会生成：
# - rx_sclk：恢复后的像素时钟，供算法链路使用。
# - eclko  ：更高频的解串相关时钟，供 LVDS RX 内部使用。
#
# 控制链路中使用：
# - I_clk        ：50 MHz 板级时钟，供 LED 驱动和 I2C 逻辑使用。
# - scl / i2c_clk：与传感器通信相关的低速时钟。
#
# 通过 exclusive 分组，可以避免 STA 把彼此无关的异步时钟错误地当作
# 同步路径去分析。
# -----------------------------------------------------------------------------

# LVDS RX 对齐/解串之后恢复出的像素时钟。
create_clock -name rx_sclk -period 14.245 -waveform {0 5.988} [get_nets {rx_sclk}] -add

# LVDS RX 解串逻辑内部使用的高速时钟。
create_clock -name eclko -period 4.07 -waveform {0 1.711} [get_nets {LVDS_7to1_RX_Top_inst/lvds_71_rx/eclko}] -add

# 顶层端口看到的原始 LVDS 输入时钟。
create_clock -name I_clkin_p -period 14.245 -waveform {0 5.988} [get_ports {I_clkin_p}] -add

# 外部 I2C SCL 参考时钟。
create_clock -name scl -period 10000 -waveform {0 5000} [get_ports {scl}] -add

# I2C 内部辅助时钟。
# 这个约束看起来来自模板路径，如果后续层级名变化，需要同步刷新。
create_clock -name i2c_clk -period 2500 -waveform {0 1250} [get_regs {AP3216_driver_inst/i2c_top_inst/clk_s1}] -add

# 50 MHz 板级控制/LED 驱动时钟。
create_clock -name I_clk -period 20 -waveform {0 10} [get_ports {I_clk}] -add

# 将恢复时钟互斥分组，避免错误的跨域时序关联。
set_clock_groups -exclusive -group [get_clocks {I_clkin_p}] -group [get_clocks {rx_sclk}] -group [get_clocks {eclko}]
