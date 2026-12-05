#include "radio_protocol.h"
#include <string.h>
#include <math.h>
#include "cJSON.h"
static bool number(const cJSON *obj, const char *key, double min, double max, double *out) {
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(obj, key);
    if (!cJSON_IsNumber(v) || !isfinite(v->valuedouble) || v->valuedouble < min || v->valuedouble > max || floor(v->valuedouble) != v->valuedouble) return false;
    *out = v->valuedouble; return true;
}
bool radio_parse(const char *data, size_t length, radio_reading_t *out) {
    if (!data || !out || !length || length > 250 || memchr(data, 0, length)) return false;
    const char *end = NULL;
    cJSON *j = cJSON_ParseWithLengthOpts(data, length, &end, false);
    if (!cJSON_IsObject(j)) { cJSON_Delete(j); return false; }
    while (end < data + length && (*end == ' ' || *end == '\r' || *end == '\n' || *end == '\t')) ++end;
    bool ok = end == data + length;
    for (const cJSON *a = j->child; a; a = a->next)
        for (const cJSON *b = a->next; b; b = b->next)
            if (a->string && b->string && !strcmp(a->string,b->string)) ok = false;
    radio_reading_t value = {0}; double n = 0;
#define FIELD(key, low, high, dest) do { if (!number(j,key,low,high,&n)) ok=false; else value.dest=n; } while(0)
    FIELD("id",1,3,id); FIELD("stock",0,1,stock); FIELD("servo",0,1,servo);
    FIELD("angle_deg",0,180,angle_deg); FIELD("seq",0,4294967295.0,seq);
    FIELD("command_seq",0,4294967295.0,command_seq);
#undef FIELD
    const cJSON *status = cJSON_GetObjectItemCaseSensitive(j,"sensor_status");
    if (!cJSON_IsString(status)) ok = false;
    else if (strcmp(status->valuestring,"OK") && strcmp(status->valuestring,"OUT_OF_RANGE") && strcmp(status->valuestring,"TIMEOUT") && strcmp(status->valuestring,"NOT_READY")) ok = false;
    else {
        strcpy(value.sensor_status,status->valuestring);
        if (!strcmp(value.sensor_status,"OK")) {
            if (!number(j,"distance_mm",0,8189,&n)) ok = false;
            else value.distance_mm=n;
        } else {
            value.distance_mm=-1;
            if (!cJSON_IsNull(cJSON_GetObjectItemCaseSensitive(j,"distance_mm"))) ok=false;
        }
    }
    cJSON_Delete(j);
    if (ok) *out=value;
    return ok;
}
