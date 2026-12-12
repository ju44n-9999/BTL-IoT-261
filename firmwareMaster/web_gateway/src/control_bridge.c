#include "control_bridge.h"
#include "binary_radio.h"
#include "ap_config.h"
#include "radio_protocol.h"
#include <stdio.h>
#include <assert.h>
#include <string.h>
#include "esp_now.h"
#include "esp_wifi.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#define FRESH_MS 5000
#define ACK_MS 5000
static SemaphoreHandle_t mutex;
static QueueHandle_t frames;
static uint8_t peer[6];
static bool configured;
static uint8_t observed_peer[6];
static bool observed;
static int64_t last_received_ms;
static int expected_channel=GATEWAY_AP_CHANNEL;
static uint32_t tx_seq;
typedef struct { uint8_t mac[6]; size_t length; char data[251]; } frame_t;
typedef struct {
    radio_reading_t reading;
    int64_t received_ms, sent_ms;
    bool seen;
    uint32_t command_seq;
    int requested_flag;
    enum { IDLE, SENT, CONFIRMED, TIMEOUT, SEND_FAILED } command;
} slot_t;
static slot_t slots[3];
static int64_t now_ms(void) { return esp_timer_get_time()/1000; }
static uint8_t channel(void) {
    uint8_t primary=0; wifi_second_chan_t secondary;
    esp_wifi_get_channel(&primary,&secondary); return primary;
}
static bool parse_mac(const char *text,uint8_t mac[6]) {
    if (!text || strlen(text)!=17) return false;
    unsigned int bytes[6]; int consumed=0;
    if(sscanf(text,"%2x:%2x:%2x:%2x:%2x:%2x%n",&bytes[0],&bytes[1],&bytes[2],&bytes[3],&bytes[4],&bytes[5],&consumed)!=6 || consumed!=17) return false;
    for(int i=0;i<6;i++) mac[i]=bytes[i];
    static const uint8_t zero[6]={0};
    return !(mac[0]&1) && memcmp(mac,zero,6)!=0;
}
static esp_err_t install_peer(const uint8_t mac[6]) {
    esp_now_peer_info_t info={0}; memcpy(info.peer_addr,mac,6);
    /* AP is always enabled, including when STA reconnects. Channel 0 follows radio. */
    info.ifidx=WIFI_IF_AP; info.channel=0; info.encrypt=false;
    return esp_now_is_peer_exist(mac) ? ESP_OK : esp_now_add_peer(&info);
}
static void receive(const esp_now_recv_info_t *info,const uint8_t *data,int length) {
    if (!info || !data || length<=0 || length>250) return;
    if (vending_radio_receive) vending_radio_receive(data, length);
    frame_t frame={0}; memcpy(frame.mac,info->src_addr,6);
    frame.length=length; memcpy(frame.data,data,length);
    /* Wi-Fi callback does not parse JSON, allocate memory or wait on a mutex. */
    xQueueSend(frames,&frame,0);
}
static void rx_worker(void *arg) {
    (void)arg; frame_t frame;
    for (;;) {
        if(xQueueReceive(frames,&frame,portMAX_DELAY)!=pdTRUE) continue;
        radio_reading_t reading;
        if(!radio_parse(frame.data,frame.length,&reading)) continue;
        xSemaphoreTake(mutex,portMAX_DELAY);
        const int64_t now = now_ms();
        // USB telemetry can follow a live slave before the HTTP UI pairs it for commands.
        if (!configured && (!observed || now - last_received_ms > FRESH_MS)) {
            if (!observed || memcmp(observed_peer, frame.mac, sizeof(observed_peer))) {
                memset(slots, 0, sizeof(slots));
                memcpy(observed_peer, frame.mac, sizeof(observed_peer));
            }
            observed = true;
        }
        if (!memcmp(configured ? peer : observed_peer, frame.mac, sizeof(peer))) {
            slot_t *slot=&slots[reading.id-1];
            slot->reading=reading; slot->seen=true; slot->received_ms=now;
            last_received_ms = now;
            if(slot->command==SENT && reading.command_seq==slot->command_seq && reading.servo==slot->requested_flag && slot->received_ms-slot->sent_ms<=ACK_MS)
                slot->command=CONFIRMED;
        }
        xSemaphoreGive(mutex);
    }
}
bool control_bridge_snapshot(int distances_mm[3]) {
    bool online = false;
    xSemaphoreTake(mutex, portMAX_DELAY);
    const int64_t now = now_ms();
    for (int i = 0; i < 3; ++i) {
        const bool fresh = slots[i].seen && now - slots[i].received_ms < FRESH_MS;
        distances_mm[i] = fresh ? slots[i].reading.distance_mm : -1;
        online = online || fresh;
    }
    xSemaphoreGive(mutex);
    return online;
}
esp_err_t control_bridge_configure(const char *mac,int ch) {
    uint8_t new_peer[6];
    if(!parse_mac(mac,new_peer) || ch<1 || ch>13) return ESP_ERR_INVALID_ARG;
    xSemaphoreTake(mutex,portMAX_DELAY);
    for(int i=0;i<3;i++) if(slots[i].command==SENT && now_ms()-slots[i].sent_ms<=ACK_MS) { xSemaphoreGive(mutex);return ESP_ERR_INVALID_STATE; }
    esp_err_t err=install_peer(new_peer);
    nvs_handle_t nvs;
    if(err==ESP_OK) {
        err=nvs_open("control",NVS_READWRITE,&nvs);
        if(err==ESP_OK) {
            err=nvs_set_blob(nvs,"peer",new_peer,6);
            if(err==ESP_OK) err=nvs_set_u8(nvs,"channel",ch);
            if(err==ESP_OK) err=nvs_commit(nvs);
            nvs_close(nvs);
        }
    }
    if(err==ESP_OK) {
        if(configured && memcmp(peer,new_peer,6)) esp_now_del_peer(peer);
        memcpy(peer,new_peer,6); configured=true; expected_channel=ch;
        memset(slots,0,sizeof(slots));
    } else if(!configured || memcmp(peer,new_peer,6)) esp_now_del_peer(new_peer);
    xSemaphoreGive(mutex); return err;
}
const char *control_bridge_send(int id,int flag) {
    if(id<1 || id>3 || flag<0 || flag>1) return "INVALID_COMMAND";
    const char *error=NULL;
    xSemaphoreTake(mutex,portMAX_DELAY);
    slot_t *slot=&slots[id-1]; int64_t now=now_ms();
    if(!configured) error="PEER_NOT_CONFIGURED";
    else if(channel()!=expected_channel) error="RADIO_CHANNEL_MISMATCH";
    else if(!slot->seen || now-slot->received_ms>FRESH_MS) error="CONTROLLER_OFFLINE";
    else if(slot->command==SENT && now-slot->sent_ms<=ACK_MS) error="COMMAND_PENDING";
    else {
        uint32_t seq=++tx_seq; if(!seq) seq=++tx_seq;
        char body[96]; int size=snprintf(body,sizeof(body),"{\"id\":%d,\"servo\":%d,\"seq\":%lu}",id,flag,(unsigned long)seq);
        slot->command_seq=seq;slot->requested_flag=flag;slot->sent_ms=now;slot->command=SENT;
        if(esp_now_send(peer,(uint8_t *)body,size)!=ESP_OK) { slot->command=SEND_FAILED;error="RADIO_SEND_FAILED"; }
    }
    xSemaphoreGive(mutex); return error;
}
cJSON *control_bridge_status(void) {
    cJSON *json=cJSON_CreateObject(), *items=cJSON_AddArrayToObject(json,"slots");
    uint8_t local[6]={0}; esp_wifi_get_mac(WIFI_IF_AP,local);
    char mac[18];snprintf(mac,sizeof(mac),"%02X:%02X:%02X:%02X:%02X:%02X",local[0],local[1],local[2],local[3],local[4],local[5]);
    cJSON_AddStringToObject(json,"gateway_mac",mac);
    xSemaphoreTake(mutex,portMAX_DELAY);int64_t now=now_ms();
    snprintf(mac,sizeof(mac),"%02X:%02X:%02X:%02X:%02X:%02X",peer[0],peer[1],peer[2],peer[3],peer[4],peer[5]);
    cJSON_AddStringToObject(json,"peer_mac",configured?mac:"");
    cJSON_AddNumberToObject(json,"channel",channel());
    cJSON_AddNumberToObject(json,"expected_channel",expected_channel);
    for(int i=0;i<3;i++) {
        slot_t *slot=&slots[i]; cJSON *item=cJSON_CreateObject();cJSON_AddItemToArray(items,item);
        cJSON_AddNumberToObject(item,"id",i+1);
        bool fresh=slot->seen && now-slot->received_ms<FRESH_MS;
        cJSON_AddBoolToObject(item,"online",fresh);
        if(slot->seen) {
            cJSON_AddNumberToObject(item,"age_ms",now-slot->received_ms);
            cJSON_AddNumberToObject(item,"seq",slot->reading.seq);
            cJSON_AddNumberToObject(item,"telemetry_seq",slot->reading.seq);
            cJSON_AddNumberToObject(item,"sample_uptime_ms",slot->received_ms);
            cJSON_AddNumberToObject(item,"controller_command_seq",slot->reading.command_seq);
            cJSON_AddNumberToObject(item,"servo",slot->reading.servo);
            cJSON_AddNumberToObject(item,"angle_deg",slot->reading.angle_deg);
            cJSON_AddNumberToObject(item,"stock",slot->reading.stock);
            cJSON_AddStringToObject(item,"sensor_status",slot->reading.sensor_status);
            if(slot->reading.distance_mm>=0) cJSON_AddNumberToObject(item,"distance_mm",slot->reading.distance_mm);
            else cJSON_AddNullToObject(item,"distance_mm");
        }
        if(slot->command==SENT && now-slot->sent_ms>ACK_MS) slot->command=TIMEOUT;
        const char *labels[]={"idle","sent","confirmed","timeout","send_failed"};
        cJSON_AddStringToObject(item,"command_status",labels[slot->command]);
        cJSON_AddNumberToObject(item,"command_seq",slot->command_seq);
        cJSON_AddItemToObject(item,"requested_flag",slot->command==IDLE?cJSON_CreateNull():cJSON_CreateNumber(slot->requested_flag));
    }
    xSemaphoreGive(mutex); return json;
}
void control_bridge_start(void) {
    mutex=xSemaphoreCreateMutex();frames=xQueueCreate(8,sizeof(frame_t));
    ESP_ERROR_CHECK(mutex && frames ? ESP_OK : ESP_ERR_NO_MEM);tx_seq=esp_random();
    ESP_ERROR_CHECK(esp_now_init());
    nvs_handle_t nvs;
    if(nvs_open("control",NVS_READONLY,&nvs)==ESP_OK) {
        size_t size=6;uint8_t ch=GATEWAY_AP_CHANNEL;
        if(nvs_get_blob(nvs,"peer",peer,&size)==ESP_OK && size==6) {
            nvs_get_u8(nvs,"channel",&ch);expected_channel=ch;
            configured=install_peer(peer)==ESP_OK;
        }
        nvs_close(nvs);
    }
    BaseType_t started=xTaskCreate(rx_worker,"espnow_rx",4096,NULL,4,NULL);
    ESP_ERROR_CHECK(started==pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_now_register_recv_cb(receive));
}
