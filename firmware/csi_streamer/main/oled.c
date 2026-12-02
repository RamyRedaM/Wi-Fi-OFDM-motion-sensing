#include <string.h>
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "oled.h"
#include "font5x7.h"

static const char *TAG = "oled";
static i2c_master_bus_handle_t s_bus;
static i2c_master_dev_handle_t s_dev;
static bool    s_ok;
static uint8_t s_fb[OLED_W * OLED_H / 8];   // page-major, like the SSD1306 GDDRAM

static esp_err_t cmd_list(const uint8_t *cmds, size_t n)
{
    uint8_t buf[1 + 32];
    buf[0] = 0x00;                            // control byte: command stream
    memcpy(&buf[1], cmds, n);
    return i2c_master_transmit(s_dev, buf, n + 1, 50);
}

esp_err_t oled_init(int sda, int scl, uint8_t addr)
{
    i2c_master_bus_config_t bus_cfg = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = sda,
        .scl_io_num = scl,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    ESP_ERROR_CHECK(i2c_new_master_bus(&bus_cfg, &s_bus));

    if (i2c_master_probe(s_bus, addr, 50) != ESP_OK) {
        ESP_LOGW(TAG, "no SSD1306 at 0x%02X (SDA %d, SCL %d), running without display", addr, sda, scl);
        return ESP_ERR_NOT_FOUND;
    }
    i2c_device_config_t dev_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = addr,
        .scl_speed_hz = 400000,
    };
    ESP_ERROR_CHECK(i2c_master_bus_add_device(s_bus, &dev_cfg, &s_dev));

    static const uint8_t init_seq[] = {
        0xAE,             // display off
        0xD5, 0x80,       // clock divide
        0xA8, 0x3F,       // multiplex 64
        0xD3, 0x00,       // display offset 0
        0x40,             // start line 0
        0x8D, 0x14,       // charge pump on
        0x20, 0x00,       // horizontal addressing
        0xA1,             // segment remap (column 127 = SEG0)
        0xC8,             // COM scan descending
        0xDA, 0x12,       // COM pins
        0x81, 0xCF,       // contrast
        0xD9, 0xF1,       // pre-charge
        0xDB, 0x40,       // VCOMH
        0xA4,             // resume RAM content
        0xA6,             // normal (not inverted)
        0xAF,             // display on
    };
    esp_err_t err = cmd_list(init_seq, sizeof(init_seq));
    s_ok = (err == ESP_OK);
    oled_clear();
    oled_flush();
    ESP_LOGI(TAG, "SSD1306 ready at 0x%02X", addr);
    return err;
}

bool oled_present(void) { return s_ok; }

void oled_clear(void) { memset(s_fb, 0, sizeof(s_fb)); }

void oled_pixel(int x, int y, bool on)
{
    if (x < 0 || y < 0 || x >= OLED_W || y >= OLED_H) return;
    uint8_t *b = &s_fb[(y >> 3) * OLED_W + x];
    if (on) *b |= (1 << (y & 7)); else *b &= ~(1 << (y & 7));
}

void oled_hline(int x, int y, int w) { for (int i = 0; i < w; i++) oled_pixel(x + i, y, true); }
void oled_vline(int x, int y, int h) { for (int i = 0; i < h; i++) oled_pixel(x, y + i, true); }

void oled_rect(int x, int y, int w, int h)
{
    oled_hline(x, y, w);
    oled_hline(x, y + h - 1, w);
    oled_vline(x, y, h);
    oled_vline(x + w - 1, y, h);
}

void oled_fill_rect(int x, int y, int w, int h, bool on)
{
    for (int j = 0; j < h; j++)
        for (int i = 0; i < w; i++)
            oled_pixel(x + i, y + j, on);
}

int oled_text_width(const char *s, int scale) { return (int)strlen(s) * 6 * scale; }

int oled_text(int x, int y, const char *s, int scale)
{
    for (; *s; s++) {
        unsigned char c = (unsigned char)*s;
        if (c < 0x20 || c > 0x7E) c = '?';
        const uint8_t *g = FONT5X7[c - 0x20];
        for (int col = 0; col < 5; col++) {
            for (int row = 0; row < 8; row++) {
                if (g[col] & (1 << row)) {
                    oled_fill_rect(x + col * scale, y + row * scale, scale, scale, true);
                }
            }
        }
        x += 6 * scale;
    }
    return x;
}

esp_err_t oled_flush(void)
{
    if (!s_ok) return ESP_ERR_INVALID_STATE;
    static const uint8_t window[] = { 0x21, 0, 127, 0x22, 0, 7 };   // full screen
    esp_err_t err = cmd_list(window, sizeof(window));
    if (err != ESP_OK) return err;

    uint8_t chunk[1 + 128];
    chunk[0] = 0x40;                          // control byte: data stream
    for (int off = 0; off < (int)sizeof(s_fb); off += 128) {
        memcpy(&chunk[1], &s_fb[off], 128);
        err = i2c_master_transmit(s_dev, chunk, sizeof(chunk), 50);
        if (err != ESP_OK) return err;
    }
    return ESP_OK;
}
