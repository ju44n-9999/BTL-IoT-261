#include "../inc/network.h"
#include "ap_config.h"
#include <stdio.h>
#include <string.h>
#include "esp_event.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_random.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/semphr.h"
#include "nvs.h"

static EventGroupHandle_t events;
static SemaphoreHandle_t lock;
static esp_netif_t *sta_netif;
static char backend_url[192], sta_ssid[33], ap_name[33], setup_key[17];
static bool sta_enabled;
#define CONNECTED BIT0

static void wifi_event(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg; (void)data;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) esp_wifi_connect();
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(events, CONNECTED);
        /* Driver reconnects asynchronously; AP remains available for recovery. */
        if (sta_enabled) esp_wifi_connect();
    }
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) xEventGroupSetBits(events, CONNECTED);
}

void network_rotate_setup_key(void) {
    snprintf(setup_key, sizeof(setup_key), "%08lx%08lx", (unsigned long)esp_random(), (unsigned long)esp_random());
}
const char *network_setup_key(void) { return setup_key; }
bool network_online(void) { return (xEventGroupGetBits(events) & CONNECTED) != 0; }
void network_backend(char *out, size_t size) {
    xSemaphoreTake(lock, portMAX_DELAY);
    snprintf(out, size, "%s", backend_url);
    xSemaphoreGive(lock);
}

cJSON *network_status(void) {
    cJSON *json = cJSON_CreateObject();
    esp_netif_ip_info_t ip = {0};
    esp_netif_get_ip_info(sta_netif, &ip);
    char address[16]; snprintf(address, sizeof(address), IPSTR, IP2STR(&ip.ip));
    xSemaphoreTake(lock, portMAX_DELAY);
    cJSON_AddStringToObject(json, "ssid", sta_ssid);
    cJSON_AddStringToObject(json, "backend_url", backend_url);
    xSemaphoreGive(lock);
    cJSON_AddStringToObject(json, "ap_ssid", ap_name);
    cJSON_AddStringToObject(json, "ap_ip", "192.168.4.1");
    cJSON_AddStringToObject(json, "sta_ip", address);
    cJSON_AddBoolToObject(json, "sta_connected", network_online());
    return json;
}

esp_err_t network_save(const char *ssid, const char *password, const char *backend) {
    if (strlen(ssid) > 32 || strlen(password) > 63 || (strlen(password) && strlen(password) < 8) || strlen(backend) >= sizeof(backend_url)) return ESP_ERR_INVALID_ARG;
    if (*backend && strncmp(backend, "http://", 7) && strncmp(backend, "https://", 8)) return ESP_ERR_INVALID_ARG;
    if (strchr(backend, '\r') || strchr(backend, '\n') || strchr(backend, '?') || strchr(backend, '#') || strchr(backend, '@')) return ESP_ERR_INVALID_ARG;
    if (*backend) {
        const char *host = strstr(backend, "://") + 3;
        if (!*host || *host == '/') return ESP_ERR_INVALID_ARG;
        const char *slash = strchr(host, '/');
        if (slash && slash[1]) return ESP_ERR_INVALID_ARG;
        for (const char *p = backend; *p; ++p) if ((unsigned char)*p <= 32 || (unsigned char)*p >= 127) return ESP_ERR_INVALID_ARG;
    }
    nvs_handle_t nvs;
    esp_err_t err = nvs_open("vendoai", NVS_READWRITE, &nvs);
    if (err != ESP_OK) return err;
    if ((err = nvs_set_str(nvs, "ssid", ssid)) == ESP_OK) err = nvs_set_str(nvs, "password", password);
    if (err == ESP_OK) err = nvs_set_str(nvs, "backend", backend);
    if (err == ESP_OK) err = nvs_commit(nvs);
    nvs_close(nvs);
    if (err != ESP_OK) return err;
    xSemaphoreTake(lock, portMAX_DELAY);
    snprintf(sta_ssid, sizeof(sta_ssid), "%s", ssid);
    snprintf(backend_url, sizeof(backend_url), "%s", backend);
    size_t n = strlen(backend_url);
    while (n && backend_url[n-1] == '/') backend_url[--n] = 0;
    xSemaphoreGive(lock);
    sta_enabled = false;
    xEventGroupClearBits(events, CONNECTED);
    esp_wifi_disconnect();
    if (!*ssid) return esp_wifi_set_mode(WIFI_MODE_AP);
    wifi_config_t config = {0};
    memcpy(config.sta.ssid, ssid, strlen(ssid));
    memcpy(config.sta.password, password, strlen(password));
    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_APSTA), "wifi", "APSTA");
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_STA, &config), "wifi", "STA config");
    sta_enabled = true;
    err = esp_wifi_connect();
    return err == ESP_ERR_WIFI_CONN ? ESP_OK : err;
}

void network_start(void) {
    events = xEventGroupCreate(); lock = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_ap(); sta_netif = esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, NULL));
    snprintf(ap_name, sizeof(ap_name), "%s", GATEWAY_AP_SSID);
    const char *ap_password = GATEWAY_AP_PASSWORD;
    char password[64] = {0};
    nvs_handle_t nvs; ESP_ERROR_CHECK(nvs_open("vendoai", NVS_READWRITE, &nvs));
    size_t size = sizeof(sta_ssid); nvs_get_str(nvs, "ssid", sta_ssid, &size);
    size = sizeof(password); nvs_get_str(nvs, "password", password, &size);
    size = sizeof(backend_url); nvs_get_str(nvs, "backend", backend_url, &size);
    nvs_close(nvs);
    /* Physical access to the serial console is required for initial provisioning. */
    snprintf(setup_key, sizeof(setup_key), "%08lx%08lx", (unsigned long)esp_random(), (unsigned long)esp_random());
    wifi_config_t ap = {0};
    memcpy(ap.ap.ssid, ap_name, strlen(ap_name));
    ap.ap.ssid_len = strlen(ap_name); ap.ap.channel = GATEWAY_AP_CHANNEL; ap.ap.max_connection = GATEWAY_AP_MAX_CLIENTS;
    memcpy(ap.ap.password, ap_password, strlen(ap_password)); ap.ap.authmode = WIFI_AUTH_WPA2_PSK;
    sta_enabled = *sta_ssid != 0;
    ESP_ERROR_CHECK(esp_wifi_set_mode(sta_enabled ? WIFI_MODE_APSTA : WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap));
    if (sta_enabled) {
        wifi_config_t sta = {0};
        memcpy(sta.sta.ssid, sta_ssid, strlen(sta_ssid)); memcpy(sta.sta.password, password, strlen(password));
        ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &sta));
    }
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_sntp_config_t time_config = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    ESP_ERROR_CHECK(esp_netif_sntp_init(&time_config));
    ESP_LOGI("setup", "AP: %s | Wi-Fi password: %s", ap_name, ap_password);
    ESP_LOGI("setup", "Open http://192.168.4.1/wifi for admin-authorized setup");
}
