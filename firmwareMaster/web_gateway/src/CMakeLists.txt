idf_component_register(SRCS "main.c" "network.c" "server.c" "control_bridge.c" "radio_protocol.c"
    INCLUDE_DIRS "../inc"
    REQUIRES esp_wifi esp_netif esp_event nvs_flash esp_http_server esp_http_client json mbedtls esp_timer
    EMBED_FILES "../generated/web.bin")
