module miniled_top
(
    input           I_clk,
    input           I_rst_n,

    output  [3:0]   O_led,

    input           I_clkin_p,
    input           I_clkin_n,
    input   [3:0]   I_din_p,
    input   [3:0]   I_din_n,

    output          O_clkout_p,
    output          O_clkout_n,
    output  [3:0]   O_dout_p,
    output  [3:0]   O_dout_n,

    // These three inputs are now the recommended Raspberry Pi scene GPIO link.
    // They remain active-low to match the existing board pull-ups:
    //   max_mode -> video
    //   ave_mode -> desktop
    //   cor_mode -> mixed
    input           max_mode,
    input           ave_mode,
    input           cor_mode,

    output          LE,
    output          DCLK,
    output          SDI,
    output          GCLK,
    output          scan1,
    output          scan2,
    output          scan3,
    output          scan4,
    input   [1:0]   led_mode,

    inout           sda,
    output          scl
);

wire [7:0]  r_R_0;
wire [7:0]  r_G_0;
wire [7:0]  r_B_0;
wire        r_Vsync_0;
wire        r_Hsync_0;
wire        r_DE_0;
wire        rx_sclk;

wire [7:0]  led_light;
wire [7:0]  data_gray;
wire [10:0] pix_x;
wire [10:0] pix_y;
wire [8:0]  cnt_360;
wire        flag_done;
wire [7:0]  bright_data;
wire [1:0]  gray_mode;

assign O_led[3] = (2'b00 == led_mode) ? 1'b1 : 1'b0;
assign O_led[2] = (2'b01 == led_mode) ? 1'b1 : 1'b0;
assign O_led[1] = (2'b10 == led_mode) ? 1'b1 : 1'b0;
assign O_led[0] = (2'b11 == led_mode) ? 1'b1 : 1'b0;

pi_scene_gpio_if u_pi_scene_gpio_if
(
    .clk         (rx_sclk  ),
    .rst_n       (I_rst_n  ),
    .i_video_n   (max_mode ),
    .i_desktop_n (ave_mode ),
    .i_mixed_n   (cor_mode ),
    .o_gray_mode (gray_mode)
);

LVDS_7to1_RX_Top u_lvds_rx
(
    .I_rst_n         (I_rst_n   ),
    .I_clkin_p       (I_clkin_p ),
    .I_clkin_n       (I_clkin_n ),
    .I_din_p         (I_din_p   ),
    .I_din_n         (I_din_n   ),
    .O_pllphase      (          ),
    .O_pllphase_lock (          ),
    .O_clkpat_lock   (          ),
    .O_pix_clk       (rx_sclk   ),
    .O_vs            (r_Vsync_0 ),
    .O_hs            (r_Hsync_0 ),
    .O_de            (r_DE_0    ),
    .O_data_r        (r_R_0     ),
    .O_data_g        (r_G_0     ),
    .O_data_b        (r_B_0     )
);

LVDS_7to1_TX_Top u_lvds_tx
(
    .I_rst_n        (I_rst_n    ),
    .I_pix_clk      (rx_sclk    ),
    .I_vs           (r_Vsync_0  ),
    .I_hs           (r_Hsync_0  ),
    .I_de           (r_DE_0     ),
    .I_data_r       (r_R_0      ),
    .I_data_g       (r_G_0      ),
    .I_data_b       (r_B_0      ),
    .O_clkout_p     (O_clkout_p ),
    .O_clkout_n     (O_clkout_n ),
    .O_dout_p       (O_dout_p   ),
    .O_dout_n       (O_dout_n   )
);

MiniLED_driver u_miniled_driver
(
    .I_clk          (I_clk       ),
    .I_rst_n        (I_rst_n     ),
    .I_led_light    (led_light   ),
    .I_led_mode     (led_mode    ),
    .i_pix_clk      (rx_sclk     ),
    .cnt_360        (cnt_360     ),
    .flag_done      (flag_done   ),
    .I_bright       (bright_data ),
    .LE             (LE          ),
    .DCLK           (DCLK        ),
    .SDI            (SDI         ),
    .GCLK           (GCLK        ),
    .scan1          (scan1       ),
    .scan2          (scan2       ),
    .scan3          (scan3       ),
    .scan4          (scan4       )
);

rgb_to_data_gray u_rgb_to_gray
(
    .i_pix_clk      (rx_sclk   ),
    .rst_n          (I_rst_n   ),
    .data_de        (r_DE_0    ),
    .data_r         (r_R_0     ),
    .data_g         (r_G_0     ),
    .data_b         (r_B_0     ),
    .data_gray      (data_gray ),
    .pix_x          (pix_x     ),
    .pix_y          (pix_y     )
);

AP3216_driver u_ap3216_driver
(
    .I_clk          (I_clk       ),
    .I_reset        (I_rst_n     ),
    .sda            (sda         ),
    .scl            (scl         ),
    .O_bright_data  (bright_data )
);

block_360_pro u_backlight_algorithm
(
    .i_pix_clk       (rx_sclk     ),
    .rst_n           (I_rst_n     ),
    .data_de         (r_DE_0      ),
    .pix_x           (pix_x       ),
    .pix_y           (pix_y       ),
    .data_gray       (data_gray   ),
    .gray_mode       (gray_mode   ),
    .r_Vsync_0       (r_Vsync_0   ),
    .r_Hsync_0       (r_Hsync_0   ),
    .cnt_360         (cnt_360     ),
    .flag_done       (flag_done   ),
    .buf_360_flatted (led_light   )
);

endmodule
