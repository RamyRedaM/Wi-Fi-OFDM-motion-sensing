idf_component_register(
    SRCS "main.c" "csi.c" "oled.c" "ui.c"
    INCLUDE_DIRS "."
    REQUIRES esp_wifi esp_netif esp_event nvs_flash lwip esp_timer esp_driver_gpio esp_driver_i2c
)
