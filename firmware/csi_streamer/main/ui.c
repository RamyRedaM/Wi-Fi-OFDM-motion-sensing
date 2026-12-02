// User interface: motion LED, buzzer alerts, push button, OLED status screens.
//
// Button:  short press (< 1.5 s)  toggles buzzer alerts (saved in NVS)
//          long press  (>= 2 s)   asks the aggregator to recalibrate
// LED:     on = motion, slow blink = no aggregator, fast blink = calibrating
// Buzzer:  one 120 ms beep on each new motion event (if enabled, 3 s cooldown)
#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs.h"
#include "sdkconfig.h"

#include "ui.h"
#include "oled.h"
#include "app_state.h"

#define TICK_MS            20
#define SHORT_PRESS_MAX_MS 1500
#define LONG_PRESS_MS      2000
#define RECAL_FLAG_MS      2000
#define FEEDBACK_TIMEOUT   3000
#define BEEP_COOLDOWN_MS   3000

static const char *TAG = "ui";

static bool    s_buzzer_enabled = true;
static int64_t s_beep_until_us;
static int     s_beeps_left;
static int64_t s_last_motion_beep_us;

// ---------------------------------------------------------------- buzzer
static void beep(int count)
{
    s_beeps_left = count;
    s_beep_until_us = 0;
}

static void buzzer_service(int64_t now)
{
    // Pattern: 120 ms on, 120 ms off, repeated s_beeps_left times
    static bool on;
    if (s_beeps_left <= 0 && !on) { gpio_set_level(CONFIG_CSI_PIN_BUZZER, 0); return; }
    if (now < s_beep_until_us) return;
    on = !on;
    if (on) s_beeps_left--;
    gpio_set_level(CONFIG_CSI_PIN_BUZZER, on);
    s_beep_until_us = now + 120000;
}

// ---------------------------------------------------------------- NVS
static void load_settings(void)
{
    nvs_handle_t h;
    if (nvs_open("ui", NVS_READONLY, &h) == ESP_OK) {
        uint8_t v;
        if (nvs_get_u8(h, "buzzer", &v) == ESP_OK) s_buzzer_enabled = v;
        nvs_close(h);
    }
}

static void save_settings(void)
{
    nvs_handle_t h;
    if (nvs_open("ui", NVS_READWRITE, &h) == ESP_OK) {
        nvs_set_u8(h, "buzzer", s_buzzer_enabled);
        nvs_commit(h);
        nvs_close(h);
    }
}

// ---------------------------------------------------------------- button
static int64_t s_press_start_us;
static bool    s_pressed, s_long_fired;
static int64_t s_recal_flag_until_us;
static int64_t s_toast_until_us;
static char    s_toast[22];   // max 10 chars at scale 2 (128 px)

static void toast(const char *msg)
{
    strlcpy(s_toast, msg, sizeof(s_toast));
    s_toast_until_us = esp_timer_get_time() + 1500000;
}

static void button_service(int64_t now)
{
    // Debounce: require two equal samples 20 ms apart
    static int last_raw = 1;
    int raw = gpio_get_level(CONFIG_CSI_PIN_BUTTON);
    bool down = (raw == 0) && (last_raw == 0);
    bool up   = (raw == 1) && (last_raw == 1);
    last_raw = raw;

    if (down && !s_pressed) {
        s_pressed = true;
        s_long_fired = false;
        s_press_start_us = now;
    } else if (s_pressed && down && !s_long_fired && now - s_press_start_us >= LONG_PRESS_MS * 1000LL) {
        s_long_fired = true;
        s_recal_flag_until_us = now + RECAL_FLAG_MS * 1000LL;
        beep(2);
        toast("RECAL");
        ESP_LOGI(TAG, "long press: recalibration requested");
    } else if (s_pressed && up) {
        s_pressed = false;
        if (!s_long_fired && now - s_press_start_us < SHORT_PRESS_MAX_MS * 1000LL) {
            s_buzzer_enabled = !s_buzzer_enabled;
            save_settings();
            if (s_buzzer_enabled) beep(1);
            toast(s_buzzer_enabled ? "BUZZER ON" : "BUZZER OFF");
            ESP_LOGI(TAG, "buzzer alerts %s", s_buzzer_enabled ? "on" : "off");
        }
    }

    uint8_t f = 0;
    if (s_pressed) f |= CSI_FLAG_BUTTON;
    if (now < s_recal_flag_until_us) f |= CSI_FLAG_RECAL_REQ;
    g_state.tx_flags = f;
}

// ---------------------------------------------------------------- display
static void draw_centered(int y, const char *s, int scale)
{
    int w = oled_text_width(s, scale);
    oled_text((OLED_W - w) / 2, y, s, scale);
}

static void draw_bar(int y, float v, float thr)
{
    if (v < 0) v = 0;
    if (v > 1) v = 1;
    oled_rect(0, y, 128, 10);
    oled_fill_rect(2, y + 2, (int)(v * 124), 6, true);
    if (thr > 0 && thr < 1) {
        int tx = 2 + (int)(thr * 124);
        oled_vline(tx, y - 2, 14);       // threshold marker sticks out of the bar
    }
}

static const char *prox_label(float p)
{
    if (p < 0.15f) return "far";
    if (p < 0.45f) return "approach";
    return "NEAR";
}

static void render(int64_t now, bool have_fb, const feedback_t *fb)
{
    char line[32];
    oled_clear();

    if (now < s_toast_until_us) {
        draw_centered(12, "Wi-Fi OFDM", 1);
        draw_centered(28, s_toast, 2);
        oled_flush();
        return;
    }

    if (!g_state.wifi_up) {
        draw_centered(2, "Wi-Fi OFDM", 1);
        draw_centered(12, "motion sensing", 1);
        draw_centered(30, "WiFi...", 2);
        snprintf(line, sizeof(line), "%.21s", CONFIG_CSI_WIFI_SSID);
        draw_centered(54, line, 1);
        oled_flush();
        return;
    }

    // status row: node, RSSI, CSI rate, buzzer state
    snprintf(line, sizeof(line), "N%d %4ddBm %3lupps %s", CONFIG_CSI_NODE_ID, g_state.rssi,
             (unsigned long)g_state.pps, s_buzzer_enabled ? "B" : "-");
    oled_text(0, 0, line, 1);
    oled_hline(0, 9, 128);

    if (!have_fb) {
        draw_centered(16, "NO HOST", 2);
        draw_centered(38, "streaming to", 1);
        draw_centered(50, CONFIG_CSI_AGG_IP, 1);
    } else if (fb->calibrating) {
        draw_centered(14, "CALIB", 2);
        draw_centered(36, "keep the room empty", 1);
        draw_bar(50, fb->score, 0);
    } else {
        draw_centered(13, fb->motion ? "MOTION" : "idle", 2);
        draw_bar(32, fb->score, fb->threshold);
        snprintf(line, sizeof(line), "s%.2f p%.2f %s", fb->score, fb->proximity, prox_label(fb->proximity));
        oled_text(0, 45, line, 1);
        if (fb->breath_bpm > 0) snprintf(line, sizeof(line), "breath %4.1f bpm", fb->breath_bpm);
        else                    snprintf(line, sizeof(line), "breath --");
        oled_text(0, 56, line, 1);
    }
    oled_flush();
}

// ---------------------------------------------------------------- LED + main loop
static void ui_task(void *arg)
{
    bool    last_motion = false;
    int     tick = 0;

    for (;;) {
        int64_t now = esp_timer_get_time();
        feedback_t fb;
        bool have_fb = app_state_get_feedback(&fb, FEEDBACK_TIMEOUT);

        button_service(now);

        // LED
        int led;
        if (!have_fb)            led = (now / 500000) & 1;        // 1 Hz blink: no host
        else if (fb.calibrating) led = (now / 125000) & 1;        // 4 Hz blink: calibrating
        else                     led = fb.motion;
        gpio_set_level(CONFIG_CSI_PIN_LED, led);

        // Buzzer on a new motion event
        bool motion = have_fb && !fb.calibrating && fb.motion;
        if (motion && !last_motion && s_buzzer_enabled &&
            now - s_last_motion_beep_us > BEEP_COOLDOWN_MS * 1000LL) {
            beep(1);
            s_last_motion_beep_us = now;
        }
        last_motion = motion;
        buzzer_service(now);

        // Display at 5 Hz
        if (oled_present() && (tick % 10) == 0) {
            render(now, have_fb, &fb);
        }
        tick++;
        vTaskDelay(pdMS_TO_TICKS(TICK_MS));
    }
}

void ui_start(void)
{
    gpio_config_t out = {
        .pin_bit_mask = (1ULL << CONFIG_CSI_PIN_LED) | (1ULL << CONFIG_CSI_PIN_BUZZER),
        .mode = GPIO_MODE_OUTPUT,
    };
    gpio_config(&out);
    gpio_set_level(CONFIG_CSI_PIN_LED, 0);
    gpio_set_level(CONFIG_CSI_PIN_BUZZER, 0);

    gpio_config_t in = {
        .pin_bit_mask = 1ULL << CONFIG_CSI_PIN_BUTTON,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    gpio_config(&in);

    load_settings();

#if CONFIG_CSI_OLED_ENABLE
    oled_init(CONFIG_CSI_PIN_SDA, CONFIG_CSI_PIN_SCL, CONFIG_CSI_OLED_ADDR);
#endif
    beep(2);   // power-on chirp
    xTaskCreate(ui_task, "ui", 4096, NULL, 3, NULL);
}
