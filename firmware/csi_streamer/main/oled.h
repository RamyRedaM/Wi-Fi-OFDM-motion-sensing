// Minimal SSD1306 128x64 I2C driver with a RAM framebuffer.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#define OLED_W 128
#define OLED_H 64

esp_err_t oled_init(int sda, int scl, uint8_t addr);
bool      oled_present(void);
void      oled_clear(void);
void      oled_pixel(int x, int y, bool on);
void      oled_hline(int x, int y, int w);
void      oled_vline(int x, int y, int h);
void      oled_rect(int x, int y, int w, int h);          // outline
void      oled_fill_rect(int x, int y, int w, int h, bool on);
// Text with the 5x7 font. scale 1 = 6x8 cell, 2 = 12x16 cell. Returns end x.
int       oled_text(int x, int y, const char *s, int scale);
int       oled_text_width(const char *s, int scale);
esp_err_t oled_flush(void);
