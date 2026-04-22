module MiniLED_driver
(
    input           I_clk       ,  // 50 MHz 板级/控制时钟
    input           I_rst_n     ,
    input [7:0]     I_led_light ,  // 算法输出的单个 8bit 分区值
    input [1:0]     I_led_mode  ,

    // 来自 360 分区算法的像素域握手信号。
    input           i_pix_clk   ,
    input [8:0]     cnt_360     ,
    input           flag_done   ,
    input [7:0]     I_bright    ,  // 环境光亮度缩放因子

    // 背光驱动板控制输出。
    output          LE          ,
    output          DCLK        ,
    output          SDI         ,
    output          GCLK        ,
    output          scan1       ,
    output          scan2       ,
    output          scan3       ,
    output          scan4
);

// =============================================================================
// MiniLED_driver 模块说明
// -----------------------------------------------------------------------------
// 本模块位于高层分区背光算法与低层背光驱动板协议之间，起桥接作用。
//
// 数据流如下：
// 1. 算法在像素时钟域逐个输出 360 个分区亮度值。
// 2. ramflag_In 对其进行缓存，并整理成写地址/写数据格式。
// 3. sram_top_gowin_top 将这些写入打包成下游串行器需要的帧格式。
// 4. SPI7001_gowin_top 最终产生 LE / DCLK / SDI / GCLK / scan 信号。
//
// 底部两个实例是厂商生成的辅助模块，更适合作为实现 IP 使用，而不是
// 手工长期维护的业务逻辑。
// =============================================================================

wire        clk25M;
wire        clk1M;
wire        sdbpflag;
wire [9:0]  wtaddr;
wire [6:0]  cntlatch;
wire        frame_flag;
wire        latch_flag;
wire [95:0] datain;
wire [15:0] wtdina;
wire        scan1_wire;

// 由 50 MHz 板级时钟生成 LED 驱动侧所需时钟：
// - clk25M 驱动写入/更新路径
// - clk1M 供工具生成的背光驱动辅助逻辑使用
SPI7001_25M_1M_rPLL SPI7001_25M_1M_rPLL_inst
(
    .clkout   (clk25M),
    .clkoutd  (clk1M ),
    .clkin    (I_clk )
);

// 对 360 分区顺序流进行缓存和重整，转换为驱动侧所需的地址/数据写入格式。
ramflag_In u1_pro
(
    .clk            (clk25M      ),
    .rst_n          (I_rst_n     ),
    .i_pix_clk      (i_pix_clk   ),
    .I_light_reg    (I_led_light ),
    .cnt_360        (cnt_360     ),
    .flag_done      (flag_done   ),
    .mode_selector  (I_led_mode  ),
    .I_bright       (I_bright    ),
    .sdbpflag_wire  (sdbpflag    ),
    .wtdina_wire    (wtdina      ),
    .wtaddr_wire    (wtaddr      )
);

// 厂商生成的缓存/打包阶段。
sram_top_gowin_top u2
(
    .clka       (clk25M     ),
    .clkb       (clk1M      ),
    .sdbpflag   (sdbpflag   ),
    .wtaddr     (wtaddr     ),
    .wtdina     (wtdina     ),
    .rst_n      (I_rst_n    ),
    .latch_flag (latch_flag ),
    .frame_flag (frame_flag ),
    .datain     (datain     ),
    .cntlatch   (cntlatch   )
);

// 厂商生成的串行器/扫描驱动模块。
SPI7001_gowin_top u3
(
    .clock      (clk25M      ),
    .clk_1M     (clk1M       ),
    .rst_n      (I_rst_n     ),
    .frame_f    (frame_flag  ),
    .rgb_f      (latch_flag  ),
    .rgb_data   (datain      ),
    .cntlatch   (cntlatch    ),
    .LE         (LE          ),
    .DCLK       (DCLK        ),
    .SDI        (SDI         ),
    .GCLK       (GCLK        ),
    .scan1      (scan1       ),
    .scan2      (scan2       ),
    .scan3      (scan3       ),
    .scan4      (scan4       ),
    .scan1_wire (scan1_wire  ),
    .cnt_s      (10'b0       ),
    .cnt_ms     (10'b0       ),
    .cnt_us     (10'b0       )
);

endmodule
