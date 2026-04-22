# Mini-LED 项目会话交接总结（2026-04-22）

## 1. 这份文档的目的

这份文档用于把当前会话中已经完成的项目分析、代码改动、方案决策、文档产出和后续建议完整整理下来，确保在新的会话中不需要重新摸索，就能直接理解并继续推进本项目。

本文档覆盖以下几个工作区：

- `E:\CodeX\Mini_LED_FPGA`
- `E:\CodeX\Mini_LED_PI`
- `E:\CodeX\Mini_LED_Doc`

## 2. 项目总体目标

项目名称为：

**基于FPGA与深度学习的Mini-LED智能分区背光系统设计**

英文可译为：

**Design of an FPGA- and Deep Learning-Based Intelligent Mini-LED Local Dimming Backlight System**

项目目标是构建一套 Mini-LED 智能分区背光显示系统，核心思想是：

1. 用 FPGA 负责高速视频接收、显示直通、分区亮度计算和 Mini-LED 灯板驱动。
2. 用树莓派负责轻量级场景识别。
3. 根据树莓派识别出的画面类别，动态切换 FPGA 内部分区背光算法。
4. 同时保留环境光传感器闭环调节，实现整体亮度自适应。

当前项目不是“直接用 AI 算 360 个分区亮度”，而是：

- 树莓派负责**识别内容类型**
- FPGA 负责**实时执行对应背光策略**

## 3. 工作区结构与职责

### 3.1 `E:\CodeX\Mini_LED_FPGA`

这是 FPGA 主工程目录。真正的 Gowin 工程和源码主要在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code`

其中关键文件包括：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\miniled.gprj`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\miniled_top.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\algorithm\block_360_pro.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\algorithm\rgb_to_gray.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\MiniLED_driver.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\ramflag_In.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\i2c\AP3216_driver.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\pi_scene_gpio_if.v`

### 3.2 `E:\CodeX\Mini_LED_PI`

这是树莓派端的深度学习与部署目录。当前实际接入 FPGA 的关键脚本和文档主要在：

- `E:\CodeX\Mini_LED_PI\docs\MINI_LED_CONTEXT_PACK_2026-04-20.md`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\movinet_hdmi_classifier.py`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\setup_rpi_env.sh`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\README.md`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\README.md`

### 3.3 `E:\CodeX\Mini_LED_Doc`

这是课题相关文档目录，包含任务书、开题材料、论文模板，以及本会话中生成的毕业论文初稿和交接文档。

当前已确认的文件包括：

- `E:\CodeX\Mini_LED_Doc\任务书.doc`
- `E:\CodeX\Mini_LED_Doc\基于FPGA与深度学习的Mini-LED智能分区背光系统设计.doc`
- `E:\CodeX\Mini_LED_Doc\论文模板.docx`
- `E:\CodeX\Mini_LED_Doc\毕业论文_基于FPGA与深度学习的Mini-LED智能分区背光系统设计.md`
- `E:\CodeX\Mini_LED_Doc\毕业论文_基于FPGA与深度学习的Mini-LED智能分区背光系统设计.docx`

## 4. 项目目前的真实系统架构

当前已经梳理清楚的系统主线为：

**LVDS 视频输入 -> FPGA 接收并恢复 RGB888 -> 一路直通回 LVDS 输出到屏幕 -> 另一路转灰度并做 360 分区亮度计算 -> 输出给 Mini-LED 背光驱动链路 -> 灯板刷新**

同时还有两条辅助控制链：

1. **环境光链路**  
   AP3216 采集环境光，经过 FPGA 平滑处理后生成整体亮度缩放因子。

2. **场景识别链路**  
   树莓派对同源视频做场景分类，把类别通过 GPIO 发给 FPGA，FPGA 根据类别切换分区背光算法。

这意味着系统内部并行存在：

- 显示数据链
- 背光控制链
- 环境光闭环链
- 场景识别控制链

## 5. FPGA 工程逻辑总结

### 5.1 顶层模块职责

FPGA 顶层在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\miniled_top.v`

它目前承担以下连接职责：

1. 接收 LVDS 视频输入。
2. 恢复 `RGB888 + VS/HS/DE + pixel clock`。
3. 将原始 RGB 数据直通送回 LVDS 输出。
4. 将 RGB 数据送入灰度转换模块。
5. 将灰度和坐标送入 360 分区背光算法。
6. 将算法输出送入 Mini-LED 驱动链路。
7. 读取 AP3216 环境光传感器。
8. 接收树莓派的场景模式输入并解码为算法控制量。

### 5.2 LVDS 收发链路

当前 FPGA 侧仍然保留“显示主链路不改画面”的设计。

也就是说：

- `LVDS_7to1_RX_Top` 负责解串和同步恢复
- `LVDS_7to1_TX_Top` 负责重新编码并输出

显示路径的本质仍然是：

**原画透传**

这点非常重要，因为目前系统的智能化主要加在“背光怎么打”上，而不是“画面像素怎么改”上。

### 5.3 灰度转换

灰度模块在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\algorithm\rgb_to_gray.v`

其作用是：

1. 将 `RGB888` 转成 8 bit 灰度。
2. 在 `data_de` 有效期间生成像素坐标 `pix_x/pix_y`。

采用的是亮度近似公式的整数化实现：

- `Gray ≈ 0.299R + 0.587G + 0.114B`

在硬件里通过整数系数完成。

### 5.4 360 分区背光算法

核心算法在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\algorithm\block_360_pro.v`

这是当前系统最关键的业务逻辑之一。它现在不再只是单一算法，而是已经升级为：

**场景自适应的三套分区背光 profile**

当前逻辑如下：

1. 把 1280×800 图像映射为 24×15 共 360 个分区。
2. 对每个分区同时提取：
   - 最大亮度特征
   - 平均亮度特征
3. 根据不同场景模式，采用不同的分区亮度合成策略。
4. 再做不同强度的时域平滑。
5. 顺序输出 360 个分区亮度值。

当前三种策略含义如下：

- 文档/桌面类模式  
  偏重平均亮度，平滑更强，重点压光晕，适合代码、文档、黑底白字、窗口边缘清晰的场景。

- 视频/高亮动态类模式  
  偏重峰值亮度，平滑更弱，重点保留高亮区域冲击力和亮部细节。

- 混合类模式  
  根据分区内部亮暗差异做折中控制，在亮部表现和暗场稳定性之间平衡。

### 5.5 这次算法改动的关键实现点

这部分是在会话中已经实际改过的内容。

#### 5.5.1 新增三模式算法选择

在 `block_360_pro.v` 中引入了三种模式常量，并通过外部的 `gray_mode` 选择不同 profile。

#### 5.5.2 修复分区尾像素统计问题

原始算法在分区边界统计上存在末尾像素可能未被正确纳入统计的问题。本次改动引入了“当前拍即时值”的处理思路，修复了这一边界问题。

相关中间量包括：

- 当前块最大灰度即时值
- 当前横向累加即时值
- 当前行平均值
- 当前纵向累加即时值

#### 5.5.3 加入多档时域平滑

不同模式对应不同历史滤波强度：

- 文档类最强
- 视频类最弱
- 混合类居中

### 5.6 背光驱动链路

Mini-LED 驱动入口在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\MiniLED_driver.v`

它不是具体算法，而是算法和灯板驱动之间的桥接层。当前职责是：

1. 接收 360 分区亮度顺序流。
2. 调用缓存/打包模块整理为驱动侧地址和数据。
3. 生成灯板所需时钟。
4. 驱动下游 SPI/扫描逻辑。

其下游关键模块是：

- `ramflag_In.v`
- `sram_top_gowin_top_sim.v`
- `SPI7001_gowin.vp`

### 5.7 背光输出模式 `led_mode`

要区分两个概念：

1. **树莓派控制的场景模式**  
   影响的是：分区背光“怎么算”

2. **板上原有的 `led_mode`**  
   影响的是：分区亮度“如何送给灯板”

目前 `led_mode` 仍然保留以下模式：

- `00`：固定全亮，用于点亮验证
- `01`：左右对比演示
- `10`：分区背光 + 环境光缩放
- `11`：纯分区背光

因此目前系统属于“两层控制并存”：

- 场景识别控制算法风格
- 板级模式控制输出方式

### 5.8 环境光控制

环境光驱动在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\i2c\AP3216_driver.v`

底层 I2C 通路在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\i2c\i2c_top.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\i2c\i2c_controller.v`

当前逻辑不是直接用原始 ALS 值，而是：

1. 采样 AP3216 光照值
2. 做滑动平均
3. 做变化确认
4. 逐步平滑逼近目标亮度
5. 输出 8 bit 亮度缩放因子给背光驱动

也就是说，环境光模块负责的是：

**整体亮度闭环**

而不是局部分区亮度本身。

## 6. 树莓派端逻辑总结

### 6.1 当前树莓派的职责

树莓派不直接计算 360 个背光分区值，它的职责是：

1. 获取 HDMI 视频采集输入。
2. 组织为视频片段。
3. 运行轻量级视频场景识别模型。
4. 输出稳定的场景标签。
5. 通过 GPIO 把场景类型送给 FPGA。

### 6.2 关键脚本

主脚本在：

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\movinet_hdmi_classifier.py`

启动脚本在：

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh`

环境安装脚本在：

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\setup_rpi_env.sh`

### 6.3 当前模型与输出逻辑

树莓派端采用的是基于视频片段的轻量级模型部署方案，已经能输出稳定标签。

程序流程是：

1. 从采集卡读帧
2. 组成 clip
3. 送入模型推理
4. 得到原始分类结果
5. 通过滑动窗口投票得到稳定标签
6. 把稳定标签输出给 GPIO

这里的一个重要结论是：

**GPIO 输出使用的是稳定标签，而不是瞬时分类结果**

这样做是为了避免误判导致 FPGA 背光模式频繁来回切换。

### 6.4 当前 GPIO 输出能力

已经在树莓派脚本中加入了 one-hot GPIO 输出类，支持：

- 文档/桌面模式引脚
- 视频模式引脚
- 混合模式引脚

默认是：

- **低有效**
- **one-hot**

也就是任一时刻只激活一根模式线，其余保持无效。

### 6.5 启动方式

启动脚本会读取以下环境变量：

- `GPIO_DESKTOP_PIN`
- `GPIO_VIDEO_PIN`
- `GPIO_MIXED_PIN`
- `GPIO_ACTIVE_HIGH`

当前推荐接线示例为：

- `GPIO_DESKTOP_PIN=17`
- `GPIO_VIDEO_PIN=27`
- `GPIO_MIXED_PIN=22`

然后启动：

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh`

## 7. 树莓派与 FPGA 之间的通信方案决策

这是本会话中非常关键的一项结论。

### 7.1 已经做出的方案选择

树莓派和 FPGA 之间当前**推荐且已落地的最优通信方案**是：

**低速 GPIO one-hot 模式信号 + 电平转换**

明确结论是：

- 不选 UART
- 不选 SPI
- 不选 I2C
- 选 GPIO

### 7.2 为什么选 GPIO

原因如下：

1. 树莓派发给 FPGA 的不是大数据流，只是低频模式切换信息。
2. GPIO 延迟最低，状态最直观。
3. FPGA 逻辑最轻，不需要额外协议解析状态机。
4. 可以直接复用 FPGA 板上原有三根模式输入脚。
5. 调试成本最低，最适合当前样机阶段。

### 7.3 三根模式线映射关系

当前映射是：

- `max_mode` <- 视频类模式
- `ave_mode` <- 文档/桌面类模式
- `cor_mode` <- 混合类模式

在 FPGA 顶层中，三根输入先进：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\pi_scene_gpio_if.v`

然后该模块完成：

1. 双触发器同步
2. active-low one-hot 解码
3. 映射到 2 bit 的算法模式控制信号

### 7.4 电平注意事项

树莓派 GPIO 是 3.3V，FPGA 对应 bank 是 2.5V。

因此：

**必须加 3.3V -> 2.5V 电平转换**

不能直接硬连。

## 8. 已经做过的代码改动总结

### 8.1 注释补充与中文化

之前对 `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code` 下的大量代码文件做过注释补充工作。

处理结果包括：

1. 给核心 Verilog 文件补了详细注释。
2. 给 LVDS 参考模块补了配置和职责说明。
3. 给约束和工程文件补了用途说明。
4. 对自动生成/受保护文件只加了文件级说明，不改主体。
5. 后续又把新增注释统一翻译为中文版本。

需要注意：

- 某些自动生成文件本身原来就存在编码或乱码问题，终端回显未必可靠。
- 注释已尽量统一为可读中文，但自动生成主体没有深改。

### 8.2 FPGA 场景模式接入改动

新增文件：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\pi_scene_gpio_if.v`

改动文件：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\miniled_top.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\algorithm\block_360_pro.v`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\miniled.gprj`
- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\miniled.cst`

### 8.3 树莓派 GPIO 输出改动

改动文件：

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\movinet_hdmi_classifier.py`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\setup_rpi_env.sh`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\README.md`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\README.md`

## 9. 当前已知风险与工程问题

这部分非常重要，新会话里应优先保留这些认知。

### 9.1 `ramflag_In.v` 跨时钟域风险

在：

- `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\ramflag_In.v`

中，分区亮度缓存涉及从像素时钟域到驱动时钟域的过渡，但当前实现没有做严格的 CDC 加固。

这意味着：

- 当前功能可能能跑
- 但量产级稳定性仍然不足

这是后续最值得优先加强的硬件/逻辑风险点之一。

### 9.2 `AP3216_driver.v` 中的旧逻辑可疑

在环境光驱动代码里，曾发现用于判断亮度变化幅度的条件写法比较可疑，逻辑上容易“基本恒真”。

这不一定立刻导致完全失效，但属于应继续复核的历史遗留问题。

### 9.3 `miniled.sdc` 约束可能存在陈旧项

之前分析时发现约束文件里有对旧层级信号的引用痕迹，说明工程约束与当前源码可能并非完全同步。

因此：

- 后续做 Gowin 全量综合时，约束告警值得重点检查。

### 9.4 文档与实际实现并不完全一致

项目文档里曾提到如：

- 直方图算法
- 异步 FIFO
- MobileNet-V3 在系统内直接运行
- 更复杂的智能闭环结构

但当前实际代码里已经确认的主实现是：

- LVDS 直通显示
- 360 分区最大值/平均值类算法
- 环境光闭环
- 树莓派外部场景识别 + GPIO 模式切换

也就是说，**文档中的“设计愿景”与“当前真实实现”不能混为一谈**。

## 10. 已完成的验证工作

### 10.1 FPGA 侧

已做过：

- 关键 Verilog 文件的 `module/endmodule` 结构检查
- 新增/修改模块的逻辑梳理

尚未做过：

- Gowin 全量综合验证
- 上板联调完整回归
- 时序收敛级验证

### 10.2 树莓派侧

已做过：

- `movinet_hdmi_classifier.py` 的 Python 编译检查
- shell 脚本基础语法检查

未完全做过：

- 实机 GPIO 到 FPGA 的完整长时间联调
- 实际采集场景下的大样本稳定性验证

### 10.3 结论

当前状态适合描述为：

**方案、代码和联动方向已经明确，核心路径已接通，但离完整工程化验证还有一步。**

## 11. 已完成的文档分析与论文产出

### 11.1 已分析的原始文档

通过 Word 文档读取，已经系统分析过：

- `E:\CodeX\Mini_LED_Doc\任务书.doc`
- `E:\CodeX\Mini_LED_Doc\基于FPGA与深度学习的Mini-LED智能分区背光系统设计.doc`
- `E:\CodeX\Mini_LED_Doc\论文模板.docx`

结论如下：

1. **任务书**  
   明确了研究目标、主要任务和进度安排。

2. **开题/综述材料**  
   提供了研究背景、相关研究现状、拟采用方法和参考文献。

3. **论文模板**  
   给出了标准本科毕业论文结构：
   - 摘要
   - 绪论
   - 理论基础
   - 硬件设计
   - 软件设计
   - 测试分析
   - 总结展望
   - 参考文献
   - 致谢

### 11.2 已生成的毕业论文初稿

已经生成并保存：

- `E:\CodeX\Mini_LED_Doc\毕业论文_基于FPGA与深度学习的Mini-LED智能分区背光系统设计.md`
- `E:\CodeX\Mini_LED_Doc\毕业论文_基于FPGA与深度学习的Mini-LED智能分区背光系统设计.docx`

这版论文的特点是：

1. 不是照搬开题报告，而是结合**当前真实工程实现**来写。
2. 已经把 FPGA + 树莓派 + 环境光 + 360 分区 + GPIO 模式切换 全部纳入论文主线。
3. 摘要部分后来已经做过一轮优化，尽量避免直接使用代码变量名和工程内部模式名，改成更适合论文的文字表达。

### 11.3 摘要优化结论

在后续优化中，已经将摘要中偏工程化的表述改成了论文语气，例如：

- 不再强调内部模式变量名
- 用“文档与桌面界面类策略”“视频与高亮动态内容类策略”“图文混合或过渡类策略”替代裸模式名
- 用“最大亮度特征、平均亮度特征、三路模式信号”等文字替代太硬的代码表达

## 12. 新会话最应该先知道的关键结论

如果后续开一个全新的会话，最关键的共识应是以下几点：

1. 项目当前已经不是纯传统分区背光，而是**FPGA + 树莓派场景识别协同系统**。
2. 显示主链路是**LVDS 原画直通**，智能化主要体现在**背光控制**而不是像素改写。
3. 当前最优的 Pi-FPGA 通信方案已经定为：  
   **GPIO one-hot + 电平转换**
4. FPGA 分区背光算法已经升级为**三种场景 profile 可切换**。
5. 环境光 AP3216 仍然保留并参与整体亮度缩放。
6. 当前系统主要风险点是：
   - `ramflag_In.v` 的跨时钟域
   - 约束文件和旧逻辑的陈旧痕迹
7. 已经写好了毕业论文初稿，可以继续在此基础上润色，而不需要从头开始。

## 13. 推荐的新会话切入顺序

如果新会话要继续推进项目，建议按以下顺序建立上下文：

### 路线 A：先理解系统逻辑

先看：

1. `E:\CodeX\Mini_LED_Doc\PROJECT_CONTEXT_SUMMARY_2026-04-22.md`
2. `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\miniled_top.v`
3. `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\algorithm\block_360_pro.v`
4. `E:\CodeX\Mini_LED_FPGA\Repo\Template_Code\src\MiniLED_driver.v`
5. `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\movinet_hdmi_classifier.py`

### 路线 B：先继续联调

优先关注：

1. 树莓派 GPIO 引脚映射和启动方式
2. FPGA 顶层 `pi_scene_gpio_if.v`
3. `ramflag_In.v` 的 CDC 风险
4. 上板后模式切换是否稳定

### 路线 C：先继续论文

优先关注：

1. `E:\CodeX\Mini_LED_Doc\毕业论文_基于FPGA与深度学习的Mini-LED智能分区背光系统设计.docx`
2. 摘要、绪论、测试分析是否还要润色
3. 是否需要补图、目录、图号和学校模板格式

## 14. 后续最值得做的事情

目前最合理的后续方向有三类。

### 14.1 工程联调类

- 上板验证三根 GPIO 模式线经过电平转换后是否稳定切换 profile
- 检查 `led_mode` 与 `gray_mode` 同时作用时是否出现冲突
- 做长时间视频播放下的模式切换稳定性测试

### 14.2 逻辑稳健性类

- 优先修 `ramflag_In.v` 的 CDC
- 重新检查 `miniled.sdc`
- 复核 AP3216 变化判定逻辑

### 14.3 论文收尾类

- 进一步论文语气润色
- 按学校模板精修封面、目录、图表编号
- 若需要，补测试截图、流程图和系统框图

## 15. 备注

1. 终端里有时会出现中文乱码回显，不代表文件实际内容损坏。Word 文档与 UTF-8 文本文件应以实际文件内容为准。
2. 论文文档和项目源码是并行推进的，两者都已更新，但论文内容仍应以“当前真实实现”为准，不要直接照搬早期设想。
3. 如果新会话需要继续改代码，优先从 `Mini_LED_FPGA` 和 `Mini_LED_PI` 两边的“模式切换联动链路”切入。

---

**一句话总述：**  
这个项目当前已经形成了“FPGA 负责实时显示与 360 分区背光控制，树莓派负责轻量级场景识别并通过 GPIO 切换背光策略，AP3216 负责环境光闭环”的完整系统雏形，代码、文档和论文初稿都已具备继续推进的基础。
