// Wire protocol shared with host/aggregator/csi_protocol.py. Little-endian.
#pragma once
#include <stdint.h>

#define CSI_MAGIC       0x31495343u   // "CSI1"
#define FEEDBACK_MAGIC  0x314B4246u   // "FBK1"
#define MAX_CSI_LEN     384

// flags in csi_hdr_t
#define CSI_FLAG_BUTTON     0x01      // button currently held
#define CSI_FLAG_RECAL_REQ  0x02      // long press: ask the host to recalibrate

// ESP32 -> host, one per received frame from the AP
typedef struct __attribute__((packed)) {
    uint32_t magic;
    uint32_t seq;
    uint32_t ts_us;       // rx_ctrl.timestamp (local us)
    int8_t   rssi;        // dBm
    uint8_t  channel;
    uint8_t  node_id;
    uint8_t  flags;
    uint8_t  mac[6];      // transmitter (the AP BSSID)
    uint16_t len;         // bytes of CSI that follow, [imag, real] int8 pairs
} csi_hdr_t;              // 24 bytes

typedef struct {
    csi_hdr_t hdr;
    int8_t    data[MAX_CSI_LEN];
} csi_pkt_t;

// host -> ESP32, a few times per second
typedef struct __attribute__((packed)) {
    uint32_t magic;
    uint8_t  node_id;
    uint8_t  motion;       // 0 / 1
    uint8_t  calibrating;  // 0 / 1
    uint8_t  reserved;
    float    score;        // 0..1 motion score
    float    threshold;    // 0..1
    float    proximity;    // 0..1 proximity index
    float    breath_bpm;   // 0 = unknown
} feedback_t;              // 24 bytes

_Static_assert(sizeof(csi_hdr_t) == 24, "csi_hdr_t must be 24 bytes");
_Static_assert(sizeof(feedback_t) == 24, "feedback_t must be 24 bytes");
