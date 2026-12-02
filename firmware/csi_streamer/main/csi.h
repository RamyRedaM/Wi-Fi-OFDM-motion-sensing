#pragma once
// Starts WiFi STA, CSI capture, gateway ping traffic, the UDP sender and
// the feedback receiver. Returns immediately; work runs in FreeRTOS tasks.
void csi_start(void);
