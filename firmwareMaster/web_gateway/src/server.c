#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "../inc/network.h"
#include "server.h"
#include "control_bridge.h"
#include "web_assets.h"
#include "mbedtls/md.h"
#if __has_include("provisioning_secret.h")
#include "provisioning_secret.h"
#else
#define PROVISIONING_SECRET ""
#endif

extern const unsigned char web_start[] asm("_binary_web_bin_start");
static SemaphoreHandle_t proxy_slots;

static esp_err_t json_error(httpd_req_t *req, const char *status, const char *code) {
    char body[160]; snprintf(body, sizeof(body), "{\"error\":{\"code\":\"%s\"}}", code);
    httpd_resp_set_status(req, status);
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, body, HTTPD_RESP_USE_STRLEN);
}

static char *read_body(httpd_req_t *req, size_t limit) {
    if (req->content_len > limit) return NULL;
    char *body = calloc(1, req->content_len + 1);
    if (!body) return NULL;
    size_t read = 0;
    while (read < req->content_len) {
        int n = httpd_req_recv(req, body + read, req->content_len - read);
        if (n <= 0) { free(body); return NULL; }
        read += n;
    }
    return body;
}

/* All privilege checks use the configured backend; never trust a browser role. */
static bool setup_authorized(httpd_req_t *req) {
    char backend[192], auth[1024]; network_backend(backend,sizeof(backend));
    if (!network_online() || !*backend || httpd_req_get_hdr_value_str(req,"Authorization",auth,sizeof(auth))!=ESP_OK) return false;
    char url[240]; snprintf(url,sizeof(url),"%s/api/v1/auth/me",backend);
    esp_http_client_config_t config={.url=url,.timeout_ms=4000,.disable_auto_redirect=true,.crt_bundle_attach=esp_crt_bundle_attach};
    esp_http_client_handle_t client=esp_http_client_init(&config); if(!client)return false;
    esp_http_client_set_header(client,"Authorization",auth);
    char response[1024]={0}; bool allowed=false;
    if(esp_http_client_open(client,0)==ESP_OK) {
        esp_http_client_fetch_headers(client);
        int n=esp_http_client_read_response(client,response,sizeof(response)-1);
        if(n>0 && esp_http_client_get_status_code(client)==200) {
            cJSON *j=cJSON_Parse(response); const cJSON *role=cJSON_GetObjectItemCaseSensitive(j,"role");
            allowed=cJSON_IsString(role)&&!strcmp(role->valuestring,"ADMIN"); cJSON_Delete(j);
        }
    }
    esp_http_client_cleanup(client); return allowed;
}
static esp_err_t challenge(httpd_req_t *req) {
    char body[96];snprintf(body,sizeof(body),"{\"nonce\":\"%s\",\"configured\":%s}",network_setup_key(),network_online()?"true":"false");
    httpd_resp_set_type(req,"application/json");httpd_resp_set_hdr(req,"Cache-Control","no-store");
    return httpd_resp_send(req,body,HTTPD_RESP_USE_STRLEN);
}
static esp_err_t settings(httpd_req_t *req) {
    if(req->method==HTTP_GET) {
        if(!setup_authorized(req))return json_error(req,"403 Forbidden","ADMIN_REQUIRED");
    } else {
        char *raw=read_body(req,4096); if(!raw)return json_error(req,"400 Bad Request","INVALID_CONFIG");
        cJSON *envelope=cJSON_Parse(raw);free(raw);
        const cJSON *payload=cJSON_GetObjectItemCaseSensitive(envelope,"payload"),*signature=cJSON_GetObjectItemCaseSensitive(envelope,"signature");
        unsigned char digest[32];char expected[65]={0};bool valid=false;
        if(strlen(PROVISIONING_SECRET)>=32 && cJSON_IsString(payload)&&cJSON_IsString(signature)&&strlen(signature->valuestring)==64) {
            const mbedtls_md_info_t *md=mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
            if(mbedtls_md_hmac(md,(const unsigned char*)PROVISIONING_SECRET,strlen(PROVISIONING_SECRET),(const unsigned char*)payload->valuestring,strlen(payload->valuestring),digest)==0) {
                for(int i=0;i<32;i++)snprintf(expected+i*2,3,"%02x",digest[i]);
                unsigned char diff=0;for(int i=0;i<64;i++)diff|=expected[i]^signature->valuestring[i];valid=diff==0;
            }
        }
        cJSON *j=valid?cJSON_Parse(payload->valuestring):NULL;
        const cJSON *nonce=cJSON_GetObjectItemCaseSensitive(j,"nonce"),*role=cJSON_GetObjectItemCaseSensitive(j,"role");
        const cJSON *ssid=cJSON_GetObjectItemCaseSensitive(j,"ssid"),*password=cJSON_GetObjectItemCaseSensitive(j,"password"),*backend=cJSON_GetObjectItemCaseSensitive(j,"backend_url");
        valid=valid && cJSON_IsString(nonce)&&!strcmp(nonce->valuestring,network_setup_key())&&cJSON_IsString(role)&&!strcmp(role->valuestring,"ADMIN")&&cJSON_IsString(ssid)&&cJSON_IsString(password)&&cJSON_IsString(backend);
        esp_err_t err=valid?network_save(ssid->valuestring,password->valuestring,backend->valuestring):ESP_ERR_INVALID_ARG;
        cJSON_Delete(j);cJSON_Delete(envelope);
        if(!valid)return json_error(req,"403 Forbidden","ADMIN_SIGNATURE_INVALID");
        if(err!=ESP_OK)return json_error(req,"400 Bad Request","INVALID_CONFIG");
        network_rotate_setup_key();
    }
    cJSON *j=network_status();char *body=cJSON_PrintUnformatted(j);cJSON_Delete(j);
    if(!body)return ESP_ERR_NO_MEM;
    httpd_resp_set_type(req,"application/json");httpd_resp_set_hdr(req,"Cache-Control","no-store");
    esp_err_t err=httpd_resp_send(req,body,HTTPD_RESP_USE_STRLEN);free(body);return err;
}

static esp_err_t hardware(httpd_req_t *req) {
    if (!setup_authorized(req)) return json_error(req,"403 Forbidden","ADMIN_REQUIRED");
    if (req->method==HTTP_POST) {
        char *body=read_body(req,512);
        if(!body) return json_error(req,"400 Bad Request","INVALID_COMMAND");
        cJSON *json=cJSON_Parse(body);free(body);
        const char *error=NULL;
        if(!strcmp(req->uri,"/device/control/peer")) {
            cJSON *mac=cJSON_GetObjectItemCaseSensitive(json,"mac"),*ch=cJSON_GetObjectItemCaseSensitive(json,"channel");
            if(!cJSON_IsString(mac) || !cJSON_IsNumber(ch) || ch->valuedouble<1 || ch->valuedouble>13 || ch->valuedouble!=(int)ch->valuedouble) error="INVALID_PEER";
            else {
                esp_err_t err=control_bridge_configure(mac->valuestring,ch->valueint);
                if(err!=ESP_OK) error=err==ESP_ERR_INVALID_STATE?"COMMAND_PENDING":"INVALID_PEER";
            }
        } else {
            cJSON *id=cJSON_GetObjectItemCaseSensitive(json,"id"),*flag=cJSON_GetObjectItemCaseSensitive(json,"servo");
            if(!cJSON_IsNumber(id) || !cJSON_IsNumber(flag) || id->valuedouble<1 || id->valuedouble>3 || id->valuedouble!=(int)id->valuedouble || (flag->valuedouble!=0 && flag->valuedouble!=1)) error="INVALID_COMMAND";
            else error=control_bridge_send(id->valueint,flag->valueint);
        }
        cJSON_Delete(json);
        if(error) return json_error(req,"409 Conflict",error);
    }
    cJSON *json=control_bridge_status();char *body=cJSON_PrintUnformatted(json);cJSON_Delete(json);
    if(!body) return ESP_ERR_NO_MEM;
    httpd_resp_set_type(req,"application/json");httpd_resp_set_hdr(req,"Cache-Control","no-store");
    if(req->method==HTTP_POST && !strcmp(req->uri,"/device/control/command")) httpd_resp_set_status(req,"202 Accepted");
    esp_err_t err=httpd_resp_send(req,body,HTTPD_RESP_USE_STRLEN);free(body);return err;
}

typedef struct { char content_type[128]; } upstream_headers_t;
static esp_err_t upstream_event(esp_http_client_event_t *event) {
    upstream_headers_t *headers = event->user_data;
    if (event->event_id == HTTP_EVENT_ON_HEADER && !strcasecmp(event->header_key, "Content-Type"))
        snprintf(headers->content_type, sizeof(headers->content_type), "%s", event->header_value);
    return ESP_OK;
}

static void proxy_worker(void *arg) {
    httpd_req_t *req = arg;
    char backend[192]; network_backend(backend, sizeof(backend));
    esp_http_client_handle_t client = NULL;
    char *body = NULL, *buffer = NULL;
    if (!network_online() || !*backend) { json_error(req, "503 Service Unavailable", "BACKEND_UNAVAILABLE"); goto done; }
    if (req->content_len > 16384) { json_error(req, "413 Payload Too Large", "REQUEST_TOO_LARGE"); goto done; }
    body = read_body(req, 16384);
    if (!body) { json_error(req, "400 Bad Request", "INVALID_REQUEST"); goto done; }
    char url[1024];
    if (snprintf(url, sizeof(url), "%s%s", backend, req->uri) >= sizeof(url)) { json_error(req, "414 URI Too Long", "INVALID_REQUEST"); goto done; }
    upstream_headers_t headers = {0};
    esp_http_client_config_t config = {
        .url = url, .timeout_ms = 65000, .disable_auto_redirect = true,
        .crt_bundle_attach = esp_crt_bundle_attach, .event_handler = upstream_event, .user_data = &headers,
        .buffer_size = 2048, .buffer_size_tx = 2048,
    };
    client = esp_http_client_init(&config);
    if (!client) { json_error(req, "503 Service Unavailable", "OUT_OF_MEMORY"); goto done; }
    esp_http_client_method_t method = HTTP_METHOD_GET;
    switch (req->method) {
        case HTTP_POST: method = HTTP_METHOD_POST; break;
        case HTTP_PUT: method = HTTP_METHOD_PUT; break;
        case HTTP_PATCH: method = HTTP_METHOD_PATCH; break;
        case HTTP_DELETE: method = HTTP_METHOD_DELETE; break;
        default: break;
    }
    esp_http_client_set_method(client, method);
    const char *forward[] = {"Authorization", "Content-Type", "Idempotency-Key", "Accept", "Accept-Language"};
    char value[1536];
    for (size_t i = 0; i < sizeof(forward)/sizeof(forward[0]); ++i) {
        if (httpd_req_get_hdr_value_str(req, forward[i], value, sizeof(value)) == ESP_OK)
            esp_http_client_set_header(client, forward[i], value);
    }
    /* Preserve binary QR responses; don't ask upstream for compressed bodies. */
    esp_http_client_set_header(client, "Accept-Encoding", "identity");
    if (esp_http_client_open(client, req->content_len) != ESP_OK) { json_error(req, "502 Bad Gateway", "BACKEND_UNAVAILABLE"); goto done; }
    size_t sent = 0;
    while (sent < req->content_len) {
        int n = esp_http_client_write(client, body + sent, req->content_len - sent);
        if (n <= 0) { json_error(req, "502 Bad Gateway", "BACKEND_UNAVAILABLE"); goto done; }
        sent += n;
    }
    if (esp_http_client_fetch_headers(client) < 0) { json_error(req, "502 Bad Gateway", "BACKEND_UNAVAILABLE"); goto done; }
    int status = esp_http_client_get_status_code(client);
    char status_line[40]; snprintf(status_line, sizeof(status_line), "%d Upstream", status);
    httpd_resp_set_status(req, status_line);
    httpd_resp_set_type(req, *headers.content_type ? headers.content_type : "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    if (status == 204 || status == 304) { httpd_resp_send(req, NULL, 0); goto done; }
    buffer = malloc(2048);
    if (!buffer) { json_error(req, "503 Service Unavailable", "OUT_OF_MEMORY"); goto done; }
    int n;
    while ((n = esp_http_client_read(client, buffer, 2048)) > 0) {
        if (httpd_resp_send_chunk(req, buffer, n) != ESP_OK) goto done;
    }
    if (n >= 0 && esp_http_client_is_complete_data_received(client)) httpd_resp_send_chunk(req, NULL, 0);
    /* On truncated upstream responses, close the connection without a terminating chunk. */
    else httpd_sess_trigger_close(req->handle, httpd_req_to_sockfd(req));
done:
    if (client) esp_http_client_cleanup(client);
    free(body); free(buffer);
    httpd_req_async_handler_complete(req);
    xSemaphoreGive(proxy_slots);
    vTaskDelete(NULL);
}

static esp_err_t proxy(httpd_req_t *req) {
    /* Bound concurrency without blocking static UI/config requests during AI calls. */
    if (xSemaphoreTake(proxy_slots, 0) != pdTRUE) return json_error(req, "503 Service Unavailable", "GATEWAY_BUSY");
    httpd_req_t *copy = NULL;
    if (httpd_req_async_handler_begin(req, &copy) != ESP_OK) { xSemaphoreGive(proxy_slots); return ESP_FAIL; }
    if (xTaskCreate(proxy_worker, "backend_proxy", 8192, copy, 4, NULL) != pdPASS) {
        json_error(copy, "503 Service Unavailable", "OUT_OF_MEMORY");
        httpd_req_async_handler_complete(copy); xSemaphoreGive(proxy_slots);
    }
    return ESP_OK;
}

static esp_err_t serve_ui(httpd_req_t *req) {
    char path[256]; size_t len = strcspn(req->uri, "?");
    if (len >= sizeof(path)) return httpd_resp_send_err(req, HTTPD_414_URI_TOO_LONG, "Path too long");
    memcpy(path, req->uri, len); path[len] = 0;
    const web_asset_t *asset = NULL, *index = NULL;
    for (size_t i = 0; i < sizeof(WEB_ASSETS)/sizeof(WEB_ASSETS[0]); ++i) {
        if (!strcmp(WEB_ASSETS[i].path, "/index.html")) index = &WEB_ASSETS[i];
        if (!strcmp(WEB_ASSETS[i].path, path)) asset = &WEB_ASSETS[i];
    }
    const char *routes[] = {"/", "/wifi", "/hardware", "/login", "/overview", "/machines", "/inventory", "/dispense", "/products", "/payments", "/alerts", "/assistant", "/shop", "/sandbox/pay"};
    for (size_t i = 0; !asset && i < sizeof(routes)/sizeof(routes[0]); ++i) if (!strcmp(path, routes[i])) asset = index;
    if (!asset) return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "Not found");
    httpd_resp_set_type(req, asset->mime);
    httpd_resp_set_hdr(req, "X-Content-Type-Options", "nosniff");
    httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
    if (asset->gzip) httpd_resp_set_hdr(req, "Content-Encoding", "gzip");
    /* flash is memory mapped; assets never need to fit in RAM */
    for (size_t pos = 0; pos < asset->length; pos += 4096) {
        size_t n = asset->length - pos; if (n > 4096) n = 4096;
        if (httpd_resp_send_chunk(req, (const char *)web_start + asset->offset + pos, n) != ESP_OK) return ESP_FAIL;
    }
    return httpd_resp_send_chunk(req, NULL, 0);
}

void server_start(void) {
    proxy_slots = xSemaphoreCreateCounting(4, 4);
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.uri_match_fn = httpd_uri_match_wildcard;
    config.max_uri_handlers = 16; config.max_open_sockets = 10;
    config.stack_size = 8192; config.lru_purge_enable = true;
    config.recv_wait_timeout = 10; config.send_wait_timeout = 10;
    httpd_handle_t server = NULL; ESP_ERROR_CHECK(httpd_start(&server, &config));
    httpd_uri_t handler = {.uri = "/device/network", .method = HTTP_GET, .handler = settings};
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &handler));
    handler.method = HTTP_POST; ESP_ERROR_CHECK(httpd_register_uri_handler(server, &handler));
    handler.uri="/device/network/challenge";handler.method=HTTP_GET;handler.handler=challenge;
    ESP_ERROR_CHECK(httpd_register_uri_handler(server,&handler));
    handler.uri="/device/control";handler.method=HTTP_GET;handler.handler=hardware;
    ESP_ERROR_CHECK(httpd_register_uri_handler(server,&handler));
    handler.uri="/device/control/peer";handler.method=HTTP_POST;
    ESP_ERROR_CHECK(httpd_register_uri_handler(server,&handler));
    handler.uri="/device/control/command";
    ESP_ERROR_CHECK(httpd_register_uri_handler(server,&handler));
    httpd_method_t methods[] = {HTTP_GET, HTTP_POST, HTTP_PUT, HTTP_PATCH, HTTP_DELETE};
    for (size_t i = 0; i < sizeof(methods)/sizeof(methods[0]); ++i) {
        handler.uri = "/api/*"; handler.method = methods[i]; handler.handler = proxy;
        ESP_ERROR_CHECK(httpd_register_uri_handler(server, &handler));
    }
    handler.uri = "/health/*"; handler.method = HTTP_GET; handler.handler = proxy;
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &handler));
    handler.uri = "/*"; handler.handler = serve_ui;
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &handler));
}
