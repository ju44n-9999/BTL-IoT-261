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
#include "esp_timer.h"
#include "freertos/task.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/semphr.h"
#include "nvs.h"

static EventGroupHandle_t events;
static SemaphoreHandle_t lock;
static esp_netif_t *sta_netif;
static char backend_url[192], sta_ssid[33], ap_name[33], setup_key[17];
static bool sta_enabled, apply_pending, attempt_active;
static TaskHandle_t wifi_task;
static int disconnect_reason;
static const char *connection_error="";
static int64_t connection_started;
#define CONNECTED BIT0

static void wifi_event(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START && wifi_task) {
        xSemaphoreTake(lock,portMAX_DELAY);bool start=sta_enabled && !apply_pending;xSemaphoreGive(lock);
        if(start)xTaskNotifyGive(wifi_task);
    }
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(events, CONNECTED);
        const wifi_event_sta_disconnected_t *event=data;
        xSemaphoreTake(lock,portMAX_DELAY);
        attempt_active=false;
        if(sta_enabled && !apply_pending && event) {
            disconnect_reason=event->reason;
            switch(event->reason) {
                case WIFI_REASON_AUTH_FAIL:
                case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
                case WIFI_REASON_HANDSHAKE_TIMEOUT: connection_error="auth_failed";break;
                case WIFI_REASON_NO_AP_FOUND: connection_error="ap_not_found";break;
                default: connection_error="disconnected";break;
            }
        }
        xSemaphoreGive(lock);
        if(event) ESP_LOGW("wifi", "STA disconnected: reason=%u",event->reason);
        /* One worker owns connect/reconfigure; never reconnect from this callback. */
    }
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xSemaphoreTake(lock,portMAX_DELAY);
        bool accept=sta_enabled && !apply_pending;
        if(accept) {disconnect_reason=0;connection_error="";attempt_active=false;}
        xSemaphoreGive(lock);
        if(accept) {
            xEventGroupSetBits(events, CONNECTED);
            const ip_event_got_ip_t *event=data;
            if(event)ESP_LOGI("wifi","STA got IP: " IPSTR,IP2STR(&event->ip_info.ip));
        }
    }
}

static void wifi_worker(void *arg) {
    (void)arg;
    for(;;) {
        ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(3000));
        xSemaphoreTake(lock,portMAX_DELAY);
        bool apply=apply_pending,enabled=sta_enabled;
        apply_pending=false;
        char ssid[33];snprintf(ssid,sizeof(ssid),"%s",sta_ssid);
        xSemaphoreGive(lock);
        if(apply) {
            /* The HTTP response has already been sent before changing AP/STA channels. */
            vTaskDelay(pdMS_TO_TICKS(250));
            char password[64]={0};nvs_handle_t nvs;
            esp_err_t err=nvs_open("vendoai",NVS_READONLY,&nvs);
            if(err==ESP_OK) {size_t size=sizeof(password);err=nvs_get_str(nvs,"password",password,&size);nvs_close(nvs);}
            esp_wifi_disconnect();
            /* Stop the old STA attempt before replacing credentials; AP stays active. */
            if(err==ESP_OK)err=esp_wifi_set_mode(WIFI_MODE_AP);
            if(err==ESP_OK && *ssid)err=esp_wifi_set_mode(WIFI_MODE_APSTA);
            if(err==ESP_OK && *ssid) {
                wifi_config_t config={0};
                memcpy(config.sta.ssid,ssid,strlen(ssid));memcpy(config.sta.password,password,strlen(password));
                err=esp_wifi_set_config(WIFI_IF_STA,&config);
            }
            memset(password,0,sizeof(password));
            xSemaphoreTake(lock,portMAX_DELAY);
            sta_enabled=enabled=err==ESP_OK && *ssid;
            attempt_active=false;
            connection_started=esp_timer_get_time();
            disconnect_reason=0;connection_error=err==ESP_OK?"":"configuration_failed";
            xSemaphoreGive(lock);
            if(err!=ESP_OK)ESP_LOGE("wifi","STA apply failed: %s",esp_err_to_name(err));
        }
        if(enabled && !network_online()) {
            xSemaphoreTake(lock,portMAX_DELAY);
            bool start=sta_enabled && !apply_pending && !attempt_active;
            if(start)attempt_active=true;
            xSemaphoreGive(lock);
            if(start) {
                esp_err_t err=esp_wifi_connect();
                if(err!=ESP_OK && err!=ESP_ERR_WIFI_CONN) {
                    xSemaphoreTake(lock,portMAX_DELAY);attempt_active=false;xSemaphoreGive(lock);
                    ESP_LOGW("wifi","STA connect request: %s",esp_err_to_name(err));
                }
            }
        }
    }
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
    const char *state=network_online()?"connected":!*sta_ssid?"unconfigured":*connection_error?"failed":"connecting";
    if(!network_online() && *sta_ssid && !*connection_error && connection_started && esp_timer_get_time()-connection_started>30000000) {
        state="failed";connection_error="connection_timeout";
    }
    cJSON_AddStringToObject(json,"connection_state",state);
    cJSON_AddStringToObject(json,"connection_error",connection_error);
    cJSON_AddNumberToObject(json,"disconnect_reason",disconnect_reason);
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
    xSemaphoreTake(lock,portMAX_DELAY);
    sta_enabled=false;disconnect_reason=0;connection_error="";connection_started=esp_timer_get_time();
    xSemaphoreGive(lock);
    xEventGroupClearBits(events,CONNECTED);
    return ESP_OK;
}

void network_apply_saved(void) {
    xSemaphoreTake(lock,portMAX_DELAY);apply_pending=true;xSemaphoreGive(lock);
    if(wifi_task)xTaskNotifyGive(wifi_task);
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
    /* Keep a boot-local identifier for legacy diagnostics. */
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
    connection_started=esp_timer_get_time();
    ESP_ERROR_CHECK(xTaskCreate(wifi_worker,"wifi_connect",4096,NULL,4,&wifi_task)==pdPASS?ESP_OK:ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_sntp_config_t time_config = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    ESP_ERROR_CHECK(esp_netif_sntp_init(&time_config));
    ESP_LOGI("setup", "AP: %s | Wi-Fi password: %s", ap_name, ap_password);
    ESP_LOGI("setup", "Open http://192.168.4.1/wifi to configure Wi-Fi");
}
