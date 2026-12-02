// WiFi station + CSI capture + UDP streaming + host feedback.
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/event_groups.h"
#include "esp_wifi.h"
#include "esp_mac.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "lwip/sockets.h"
#include "lwip/ip_addr.h"
#include "ping/ping_sock.h"
#include "sdkconfig.h"

#include "csi.h"
#include "csi_proto.h"
#include "app_state.h"

#if CONFIG_IDF_TARGET_ESP32C5 || CONFIG_IDF_TARGET_ESP32C6 || CONFIG_IDF_TARGET_ESP32C61
#error "ESP32-C5/C6 use a different wifi_csi_config_t. Use the ESPHome (ESPectre) firmware on these chips."
#endif

#define QUEUE_DEPTH  48
#define BIT_GOT_IP   BIT0

static const char *TAG = "csi";

app_state_t g_state = { .lock = portMUX_INITIALIZER_UNLOCKED };

static QueueHandle_t      s_queue;
static EventGroupHandle_t s_evt;
static uint8_t            s_ap_bssid[6];
static volatile bool      s_bssid_valid;
static uint32_t           s_seq;
static volatile uint32_t  s_frames_this_second;
static ip_addr_t          s_gw;
static esp_ping_handle_t  s_ping;

bool app_state_get_feedback(feedback_t *out, uint32_t max_age_ms)
{
    int64_t age_us = esp_timer_get_time() - g_state.last_feedback_us;
    if (g_state.last_feedback_us == 0 || age_us > (int64_t)max_age_ms * 1000) {
        return false;
    }
    taskENTER_CRITICAL(&g_state.lock);
    *out = g_state.fb;
    taskEXIT_CRITICAL(&g_state.lock);
    return true;
}

// ----------------------------------------------------------------------------
// CSI callback. Runs in the WiFi task: copy and return, never block.
// ----------------------------------------------------------------------------
static void csi_rx_cb(void *ctx, wifi_csi_info_t *info)
{
    if (!info || !info->buf || info->len == 0 || !s_bssid_valid) return;
    if (memcmp(info->mac, s_ap_bssid, 6) != 0) return;   // only the router link

    csi_pkt_t pkt;
    uint16_t n = info->len > MAX_CSI_LEN ? MAX_CSI_LEN : info->len;

    pkt.hdr.magic   = CSI_MAGIC;
    pkt.hdr.seq     = s_seq++;
    pkt.hdr.ts_us   = info->rx_ctrl.timestamp;
    pkt.hdr.rssi    = info->rx_ctrl.rssi;
    pkt.hdr.channel = info->rx_ctrl.channel;
    pkt.hdr.node_id = CONFIG_CSI_NODE_ID;
    pkt.hdr.flags   = g_state.tx_flags;
    memcpy(pkt.hdr.mac, info->mac, 6);
    pkt.hdr.len     = n;
    memcpy(pkt.data, info->buf, n);

    g_state.rssi = info->rx_ctrl.rssi;
    s_frames_this_second++;
    if (xQueueSend(s_queue, &pkt, 0) != pdTRUE) {
        g_state.dropped++;
    }
}

// ----------------------------------------------------------------------------
// UDP sender: queue -> aggregator
// ----------------------------------------------------------------------------
static void udp_tx_task(void *arg)
{
    xEventGroupWaitBits(s_evt, BIT_GOT_IP, pdFALSE, pdTRUE, portMAX_DELAY);

    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
    struct sockaddr_in dst = { .sin_family = AF_INET, .sin_port = htons(CONFIG_CSI_AGG_PORT) };
    inet_pton(AF_INET, CONFIG_CSI_AGG_IP, &dst.sin_addr);
    ESP_LOGI(TAG, "streaming CSI to %s:%d", CONFIG_CSI_AGG_IP, CONFIG_CSI_AGG_PORT);

    csi_pkt_t pkt;
    for (;;) {
        if (xQueueReceive(s_queue, &pkt, portMAX_DELAY) == pdTRUE) {
            size_t sz = sizeof(csi_hdr_t) + pkt.hdr.len;
            if (sendto(sock, &pkt, sz, 0, (struct sockaddr *)&dst, sizeof(dst)) < 0) {
                vTaskDelay(pdMS_TO_TICKS(5));   // e.g. ENOMEM during reconnect
            }
        }
    }
}

// ----------------------------------------------------------------------------
// Feedback receiver: aggregator -> OLED / LED / buzzer
// ----------------------------------------------------------------------------
static void udp_rx_task(void *arg)
{
    xEventGroupWaitBits(s_evt, BIT_GOT_IP, pdFALSE, pdTRUE, portMAX_DELAY);

    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
    struct sockaddr_in me = {
        .sin_family = AF_INET,
        .sin_port = htons(CONFIG_CSI_FEEDBACK_PORT),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };
    bind(sock, (struct sockaddr *)&me, sizeof(me));
    ESP_LOGI(TAG, "listening for feedback on UDP %d", CONFIG_CSI_FEEDBACK_PORT);

    feedback_t fb;
    for (;;) {
        int n = recv(sock, &fb, sizeof(fb), 0);
        if (n == sizeof(fb) && fb.magic == FEEDBACK_MAGIC && fb.node_id == CONFIG_CSI_NODE_ID) {
            taskENTER_CRITICAL(&g_state.lock);
            g_state.fb = fb;
            taskEXIT_CRITICAL(&g_state.lock);
            g_state.last_feedback_us = esp_timer_get_time();
        }
    }
}

// ----------------------------------------------------------------------------
// 1 Hz statistics
// ----------------------------------------------------------------------------
static void stats_task(void *arg)
{
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        g_state.pps = s_frames_this_second;
        s_frames_this_second = 0;
        ESP_LOGD(TAG, "pps %lu rssi %d dropped %lu",
                 (unsigned long)g_state.pps, g_state.rssi, (unsigned long)g_state.dropped);
    }
}

// ----------------------------------------------------------------------------
// Traffic generator: ICMP echo to the gateway every CSI_PING_INTERVAL_MS.
// Each reply from the router is one CSI frame.
// ----------------------------------------------------------------------------
static void start_ping(void)
{
    if (s_ping) {
        esp_ping_stop(s_ping);
        esp_ping_delete_session(s_ping);
        s_ping = NULL;
    }
    esp_ping_config_t cfg = ESP_PING_DEFAULT_CONFIG();
    cfg.target_addr     = s_gw;
    cfg.count           = ESP_PING_COUNT_INFINITE;
    cfg.interval_ms     = CONFIG_CSI_PING_INTERVAL_MS;
    cfg.timeout_ms      = 1000;
    cfg.data_size       = 1;
    cfg.task_stack_size = 4096;

    esp_ping_callbacks_t cbs = { 0 };
    ESP_ERROR_CHECK(esp_ping_new_session(&cfg, &cbs, &s_ping));
    ESP_ERROR_CHECK(esp_ping_start(s_ping));
    ESP_LOGI(TAG, "ping traffic every %d ms", CONFIG_CSI_PING_INTERVAL_MS);
}

static void enable_csi(void)
{
    wifi_ap_record_t ap;
    if (esp_wifi_sta_get_ap_info(&ap) != ESP_OK) return;
    memcpy(s_ap_bssid, ap.bssid, 6);
    s_bssid_valid = true;
    ESP_LOGI(TAG, "AP " MACSTR "  channel %d  rssi %d dBm", MAC2STR(ap.bssid), ap.primary, ap.rssi);

    wifi_csi_config_t csi = {
        .lltf_en           = true,    // 64 subcarriers from the legacy LTF
        .htltf_en          = false,
        .stbc_htltf2_en    = false,
        .ltf_merge_en      = true,
        .channel_filter_en = false,   // raw per-subcarrier values
        .manu_scale        = false,
        .shift             = 0,
    };
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi));
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(csi_rx_cb, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
}

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_bssid_valid = false;
        g_state.wifi_up = false;
        xEventGroupClearBits(s_evt, BIT_GOT_IP);
        ESP_LOGW(TAG, "disconnected, retrying in 1 s");
        vTaskDelay(pdMS_TO_TICKS(1000));
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *e = (ip_event_got_ip_t *)data;
        ESP_LOGI(TAG, "got IP " IPSTR "  gateway " IPSTR, IP2STR(&e->ip_info.ip), IP2STR(&e->ip_info.gw));
        s_gw.type = IPADDR_TYPE_V4;
        s_gw.u_addr.ip4.addr = e->ip_info.gw.addr;
        enable_csi();
        start_ping();
        g_state.wifi_up = true;
        xEventGroupSetBits(s_evt, BIT_GOT_IP);
    }
}

void csi_start(void)
{
    s_evt   = xEventGroupCreate();
    s_queue = xQueueCreate(QUEUE_DEPTH, sizeof(csi_pkt_t));

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL));

    wifi_config_t wc = { 0 };
    strlcpy((char *)wc.sta.ssid, CONFIG_CSI_WIFI_SSID, sizeof(wc.sta.ssid));
    strlcpy((char *)wc.sta.password, CONFIG_CSI_WIFI_PASSWORD, sizeof(wc.sta.password));
    wc.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;

    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wc));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));   // radio always awake

    xTaskCreatePinnedToCore(udp_tx_task, "csi_tx", 6144, NULL, 6, NULL, 1);
    xTaskCreatePinnedToCore(udp_rx_task, "csi_fb", 4096, NULL, 4, NULL, 1);
    xTaskCreate(stats_task, "csi_stats", 3072, NULL, 2, NULL);
}
