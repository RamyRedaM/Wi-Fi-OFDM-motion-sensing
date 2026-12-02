// Wi-Fi OFDM motion sensing: CSI streamer firmware for ESP32 / ESP32-S3 / ESP32-C3.
//
// Captures 802.11 Channel State Information (64 OFDM subcarriers, L-LTF) from
// frames sent by the home router, streams it over UDP to host/aggregator, and
// shows the aggregator's verdict on an SSD1306 OLED, an LED and a buzzer.
//
// Configure with:  idf.py menuconfig  ->  "CSI Streamer configuration"
#include "esp_log.h"
#include "nvs_flash.h"
#include "csi.h"
#include "ui.h"

static const char *TAG = "main";

void app_main(void)
{
    esp_err_t r = nvs_flash_init();
    if (r == ESP_ERR_NVS_NO_FREE_PAGES || r == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        r = nvs_flash_init();
    }
    ESP_ERROR_CHECK(r);

    ESP_LOGI(TAG, "Wi-Fi OFDM motion sensing node starting");
    ui_start();    // LED, buzzer, button, OLED
    csi_start();   // WiFi, CSI, ping traffic, UDP
}
