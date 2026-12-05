#include "esp_log.h"
#include "nvs_flash.h"
#include "../inc/network.h"
#include "server.h"
#include "control_bridge.h"

void app_main(void) {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    network_start();
    control_bridge_start();
    server_start();
}
