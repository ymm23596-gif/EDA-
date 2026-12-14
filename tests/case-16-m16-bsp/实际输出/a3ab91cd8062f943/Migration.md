# 迁移差异与验证清单

| 项目 | 原配置 | 新配置 |
|---|---|---|
| "mpn" | "SIM-A" | "SIM-B" |
| "cpu" | "cortex_m4" | "rv32imac" |
| "clock" | {"div": 1, "hz": 48000000, "input_hz": 8000000, "mul": 6, "source": "internal"} | {"div": 1, "hz": 64000000, "input_hz": 8000000, "mul": 8, "source": "internal"} |
| "console.instance" | "UART1" | "UART2" |
| "console.bus_hz" | 24000000 | 16000000 |
| "console.dma" | "DMA1" | "DMA5" |
| "console.irq" | "IRQUART1" | "IRQUART2" |
| "console.RX" | {"af": "AF2", "function": "UART1_RX", "net": "CONSOLE_RX", "pad": "P7", "pin": "7"} | {"af": "AF5", "function": "UART2_RX", "net": "CONSOLE_RX", "pad": "P7", "pin": "7"} |
| "console.TX" | {"af": "AF2", "function": "UART1_TX", "net": "CONSOLE_TX", "pad": "P6", "pin": "6"} | {"af": "AF5", "function": "UART2_TX", "net": "CONSOLE_TX", "pad": "P5", "pin": "5"} |
| "led.instance" | "GPIO1" | "GPIO2" |
| "led.bus_hz" | 24000000 | 16000000 |
| "led.OUT" | {"af": "AF2", "function": "GPIO1_OUT", "net": "LED_OUT", "pad": "P5", "pin": "5"} | {"af": "AF5", "function": "GPIO2_OUT", "net": "LED_OUT", "pad": "P6", "pin": "6"} |
| "sense.instance" | "ADC1" | "ADC2" |
| "sense.bus_hz" | 24000000 | 16000000 |
| "sense.dma" | "DMA4" | "DMA8" |
| "sense.irq" | "IRQADC1" | "IRQADC2" |
| "sense.IN" | {"af": "AF2", "function": "ADC1_IN", "net": "SENSE_IN", "pad": "P13", "pin": "13"} | {"af": "AF5", "function": "ADC2_IN", "net": "SENSE_IN", "pad": "P13", "pin": "13"} |
| "sensor.instance" | "I2C1" | "I2C2" |
| "sensor.bus_hz" | 24000000 | 16000000 |
| "sensor.dma" | "DMA3" | "DMA7" |
| "sensor.irq" | "IRQI2C1" | "IRQI2C2" |
| "sensor.SCL" | {"af": "AF2", "function": "I2C1_SCL", "net": "SENSOR_SCL", "pad": "P12", "pin": "12"} | {"af": "AF5", "function": "I2C2_SCL", "net": "SENSOR_SCL", "pad": "P12", "pin": "12"} |
| "sensor.SDA" | {"af": "AF2", "function": "I2C1_SDA", "net": "SENSOR_SDA", "pad": "P11", "pin": "11"} | {"af": "AF5", "function": "I2C2_SDA", "net": "SENSOR_SDA", "pad": "P11", "pin": "11"} |
| "store.instance" | "SPI1" | "SPI2" |
| "store.bus_hz" | 24000000 | 16000000 |
| "store.dma" | "DMA2" | "DMA6" |
| "store.irq" | "IRQSPI1" | "IRQSPI2" |
| "store.MISO" | {"af": "AF2", "function": "SPI1_MISO", "net": "STORE_MISO", "pad": "P9", "pin": "9"} | {"af": "AF5", "function": "SPI2_MISO", "net": "STORE_MISO", "pad": "P9", "pin": "9"} |
| "store.MOSI" | {"af": "AF2", "function": "SPI1_MOSI", "net": "STORE_MOSI", "pad": "P10", "pin": "10"} | {"af": "AF5", "function": "SPI2_MOSI", "net": "STORE_MOSI", "pad": "P10", "pin": "10"} |
| "store.SCK" | {"af": "AF2", "function": "SPI1_SCK", "net": "STORE_SCK", "pad": "P8", "pin": "8"} | {"af": "AF5", "function": "SPI2_SCK", "net": "STORE_SCK", "pad": "P8", "pin": "8"} |

- [ ] 核对启动电平、调试口和硬件版本读数
- [ ] 适配平台层，复核链接脚本和向量表，编译并核对镜像摘要
- [ ] 核实目标板后烧录、校验并回读时钟
- [ ] led · 输入输出电平，核对 16000000 Hz 总线、DMA 无、中断 无
- [ ] console · 通信回环，核对 16000000 Hz 总线、DMA DMA5、中断 IRQUART2
- [ ] store · 通信回环，核对 16000000 Hz 总线、DMA DMA6、中断 IRQSPI2
- [ ] sensor · 从机应答和读写回环，核对 16000000 Hz 总线、DMA DMA7、中断 IRQI2C2
- [ ] sense · 已知输入采样，核对 16000000 Hz 总线、DMA DMA8、中断 IRQADC2
