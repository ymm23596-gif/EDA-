# 引脚复用表

SIM-A · 模拟手册 SIM-A 表 1～3

| 脚号 | 焊盘 | 网络 | 手册功能及 AF | 契约选择 |
|---|---|---|---|---|
| "1" | "P1" | "BOOT0" | {"BOOT": "FIXED"} | {"af": "FIXED", "function": "BOOT", "level": "0", "net": "BOOT0", "pad": "P1", "pin": "1"} |
| "2" | "P2" | "SWDIO" | {"SWDIO": "FIXED"} | {"af": "FIXED", "function": "SWDIO", "net": "SWDIO", "pad": "P2", "pin": "2"} |
| "3" | "P3" | "GND" | {"GND": "FIXED"} | null |
| "4" | "P4" | "VDD" | {"VDD": "FIXED"} | null |
| "5" | "P5" | "LED_OUT" | {"GPIO1_OUT": "AF2", "GPIO_IN": "AF0"} | {"af": "AF2", "function": "GPIO1_OUT", "net": "LED_OUT", "pad": "P5", "pin": "5"} |
| "6" | "P6" | "CONSOLE_TX" | {"GPIO_IN": "AF0", "UART1_TX": "AF2"} | {"af": "AF2", "function": "UART1_TX", "net": "CONSOLE_TX", "pad": "P6", "pin": "6"} |
| "7" | "P7" | "CONSOLE_RX" | {"GPIO_IN": "AF0", "UART1_RX": "AF2"} | {"af": "AF2", "function": "UART1_RX", "net": "CONSOLE_RX", "pad": "P7", "pin": "7"} |
| "8" | "P8" | "STORE_SCK" | {"GPIO_IN": "AF0", "SPI1_SCK": "AF2"} | {"af": "AF2", "function": "SPI1_SCK", "net": "STORE_SCK", "pad": "P8", "pin": "8"} |
| "9" | "P9" | "STORE_MISO" | {"GPIO_IN": "AF0", "SPI1_MISO": "AF2"} | {"af": "AF2", "function": "SPI1_MISO", "net": "STORE_MISO", "pad": "P9", "pin": "9"} |
| "10" | "P10" | "STORE_MOSI" | {"GPIO_IN": "AF0", "SPI1_MOSI": "AF2"} | {"af": "AF2", "function": "SPI1_MOSI", "net": "STORE_MOSI", "pad": "P10", "pin": "10"} |
| "11" | "P11" | "SENSOR_SDA" | {"GPIO_IN": "AF0", "I2C1_SDA": "AF2"} | {"af": "AF2", "function": "I2C1_SDA", "net": "SENSOR_SDA", "pad": "P11", "pin": "11"} |
| "12" | "P12" | "SENSOR_SCL" | {"GPIO_IN": "AF0", "I2C1_SCL": "AF2"} | {"af": "AF2", "function": "I2C1_SCL", "net": "SENSOR_SCL", "pad": "P12", "pin": "12"} |
| "13" | "P13" | "SENSE_IN" | {"ADC1_IN": "AF2", "GPIO_IN": "AF0"} | {"af": "AF2", "function": "ADC1_IN", "net": "SENSE_IN", "pad": "P13", "pin": "13"} |
| "14" | "P14" | null | {"GPIO_IN": "AF0", "UART3_TX": "AF2"} | null |
