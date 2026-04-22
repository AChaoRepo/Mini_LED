//Copyright (C)2014-2024 Gowin Semiconductor Corporation.
//All rights reserved.
//File Title: Template file for instantiation
//Tool Version: V1.9.10.02
//Part Number: GW2A-LV55PG484C8/I7
//Device: GW2A-55
//Created Time: Thu Nov  7 20:42:37 2024

// -----------------------------------------------------------------------------
// LVDS RX PLL 包装文件的厂商自动生成例化模板。
// -----------------------------------------------------------------------------

// 请将实例名和端口连接替换为设计中的实际信号名
//--------从这里复制到设计中--------

    LVDS_RX_rPLL2 your_instance_name(
        .clkout(clkout), // 输出 clkout
        .lock(lock), // 输出 lock
        .clkoutp(clkoutp), // 输出 clkoutp
        .reset(reset), // 输入 reset
        .clkin(clkin), // 输入 clkin
        .psda(psda), // 输入 [3:0] psda
        .dutyda(dutyda), // 输入 [3:0] dutyda
        .fdly(fdly) // 输入 [3:0] fdly
    );

//--------复制结束-------------------
