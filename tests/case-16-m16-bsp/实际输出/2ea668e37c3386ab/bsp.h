#ifndef EDA_BSP_H
#define EDA_BSP_H
#define BSP_CONTRACT "8fc9619a0c32916e683d31c97fcc80537ac74e133eae67a213a6ebffb3108f4c"
typedef struct {
    const char *instance, *dma, *irq;
    unsigned bus_hz, rate, initial;
} bsp_device;
int port_clock(const char *source, unsigned input, unsigned mul, unsigned div, unsigned hz);
int port_mux(const char *pad, const char *function, const char *af, unsigned initial);
int port_start(const bsp_device *device);
int bsp_init(void);
int port_gpio_write(const bsp_device *device, unsigned level);
int bsp_led_write(unsigned level);
int port_uart_send(const bsp_device *device, const unsigned char *data, unsigned count);
int bsp_console_send(const unsigned char *data, unsigned count);
int port_uart_receive(const bsp_device *device, unsigned char *data, unsigned count);
int bsp_console_receive(unsigned char *data, unsigned count);
int port_spi_transfer(const bsp_device *device, const unsigned char *tx, unsigned char *rx, unsigned count);
int bsp_store_transfer(const unsigned char *tx, unsigned char *rx, unsigned count);
int port_i2c_transfer(const bsp_device *device, unsigned address, const unsigned char *tx, unsigned tx_len, unsigned char *rx, unsigned rx_len);
int bsp_sensor_transfer(unsigned address, const unsigned char *tx, unsigned tx_len, unsigned char *rx, unsigned rx_len);
int port_adc_sample(const bsp_device *device, unsigned *value);
int bsp_sense_sample(unsigned *value);
#endif
