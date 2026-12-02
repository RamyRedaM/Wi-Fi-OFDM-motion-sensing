// State shared between the CSI/network side and the UI side.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "freertos/FreeRTOS.h"
#include "csi_proto.h"

typedef struct {
    volatile bool     wifi_up;
    volatile int8_t   rssi;              // last CSI frame RSSI
    volatile uint32_t pps;               // accepted CSI frames per second
    volatile uint32_t dropped;           // queue overflows since boot
    volatile int64_t  last_feedback_us;  // esp_timer time of last host packet
    volatile uint8_t  tx_flags;          // CSI_FLAG_* set by the UI
    feedback_t        fb;                // last status from the host (guarded)
    portMUX_TYPE      lock;
} app_state_t;

extern app_state_t g_state;

// Returns true and copies the last feedback if one arrived in the last max_age_ms.
bool app_state_get_feedback(feedback_t *out, uint32_t max_age_ms);
