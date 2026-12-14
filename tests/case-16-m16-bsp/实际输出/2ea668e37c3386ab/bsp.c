#include "bsp.h"

static const bsp_device dev_led = {"GPIO1", "", "", 24000000u, 1u, 1u};
int bsp_led_write(unsigned level) {
    return port_gpio_write(&dev_led, level);
}

static const bsp_device dev_console = {"UART1", "DMA1", "IRQUART1", 24000000u, 115200u, 0u};
int bsp_console_send(const unsigned char *data, unsigned count) {
    return port_uart_send(&dev_console, data, count);
}

int bsp_console_receive(unsigned char *data, unsigned count) {
    return port_uart_receive(&dev_console, data, count);
}

static const bsp_device dev_store = {"SPI1", "DMA2", "IRQSPI1", 24000000u, 4000000u, 0u};
int bsp_store_transfer(const unsigned char *tx, unsigned char *rx, unsigned count) {
    return port_spi_transfer(&dev_store, tx, rx, count);
}

static const bsp_device dev_sensor = {"I2C1", "DMA3", "IRQI2C1", 24000000u, 400000u, 0u};
int bsp_sensor_transfer(unsigned address, const unsigned char *tx, unsigned tx_len, unsigned char *rx, unsigned rx_len) {
    return port_i2c_transfer(&dev_sensor, address, tx, tx_len, rx, rx_len);
}

static const bsp_device dev_sense = {"ADC1", "DMA4", "IRQADC1", 24000000u, 10000u, 0u};
int bsp_sense_sample(unsigned *value) {
    return port_adc_sample(&dev_sense, value);
}

int bsp_init(void) {
    if (port_clock("internal", 8000000u, 6u, 1u, 48000000u)) return -1;
    if (port_mux("P5", "GPIO1_OUT", "AF2", 1u)) return -2;
    if (port_start(&dev_led)) return -3;
    if (port_mux("P6", "UART1_TX", "AF2", 0u)) return -2;
    if (port_mux("P7", "UART1_RX", "AF2", 0u)) return -2;
    if (port_start(&dev_console)) return -3;
    if (port_mux("P8", "SPI1_SCK", "AF2", 0u)) return -2;
    if (port_mux("P9", "SPI1_MISO", "AF2", 0u)) return -2;
    if (port_mux("P10", "SPI1_MOSI", "AF2", 0u)) return -2;
    if (port_start(&dev_store)) return -3;
    if (port_mux("P11", "I2C1_SDA", "AF2", 0u)) return -2;
    if (port_mux("P12", "I2C1_SCL", "AF2", 0u)) return -2;
    if (port_start(&dev_sensor)) return -3;
    if (port_mux("P13", "ADC1_IN", "AF2", 0u)) return -2;
    if (port_start(&dev_sense)) return -3;
    return 0;
}
