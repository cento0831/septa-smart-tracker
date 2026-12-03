#include <stdio.h>
#include <string.h>
#include "kinematics.h"

#define MAX_VEHICLES 2048
#define DEFAULT_SPEED_MPS 10.0

typedef struct {
    char id[32];
    int has_prev;
    double prev_lat;
    double prev_lon;
    long prev_ts;
} Vehicle;

/* Sample Regional Rail stops used for nearest-stop ETA estimation. */
static const Stop STOPS[] = {
    {1, "30th Street Station", 39.9556, -75.1810},
    {2, "Suburban Station", 39.9558, -75.1645},
    {3, "Jefferson Station", 39.9526, -75.1579},
    {4, "Temple University", 39.9777, -75.1565},
    {5, "Norristown - Elm Street", 40.1211, -75.3371}
};
static const int N_STOPS = (int)(sizeof(STOPS) / sizeof(STOPS[0]));

static Vehicle vehicles[MAX_VEHICLES];

/** Look up an existing vehicle slot by ID or allocate an unused slot. */
static Vehicle *find_vehicle(const char *id) {
    for (int i = 0; i < MAX_VEHICLES; ++i) {
        if (vehicles[i].id[0] == '\0') {
            snprintf(vehicles[i].id, sizeof(vehicles[i].id), "%s", id);
            vehicles[i].has_prev = 0;
            return &vehicles[i];
        }
        if (strcmp(vehicles[i].id, id) == 0) {
            return &vehicles[i];
        }
    }
    return NULL;
}

/** Write a JSON-escaped string value (including surrounding quotes). */
static void write_json_string(FILE *out, const char *s) {
    fputc('"', out);
    for (const unsigned char *p = (const unsigned char *)s; *p != '\0'; ++p) {
        if (*p == '"' || *p == '\\') {
            fputc('\\', out);
            fputc(*p, out);
        } else if (*p < 0x20) {
            fprintf(out, "\\u%04x", *p);
        } else {
            fputc(*p, out);
        }
    }
    fputc('"', out);
}

int main(void) {
    char line[256];
    char train_id[32];
    double lat, lon;
    long epoch;

    while (fgets(line, sizeof(line), stdin) != NULL) {
        if (sscanf(line, "%31s %lf %lf %ld", train_id, &lat, &lon, &epoch) != 4) {
            continue;
        }

        Vehicle *v = find_vehicle(train_id);
        double speed_m_s = DEFAULT_SPEED_MPS;
        if (v) {
            if (v->has_prev) {
                speed_m_s = estimate_speed_m_s(
                    v->prev_lat, v->prev_lon, v->prev_ts,
                    lat, lon, epoch, DEFAULT_SPEED_MPS
                );
            }
            v->prev_lat = lat;
            v->prev_lon = lon;
            v->prev_ts = epoch;
            v->has_prev = 1;
        }

        int si = nearest_stop_index(STOPS, N_STOPS, lat, lon);
        const char *stop_name = (si >= 0) ? STOPS[si].name : "Unknown";
        double eta_seconds = (si >= 0)
            ? eta_seconds_between(lat, lon, STOPS[si].lat, STOPS[si].lon, speed_m_s)
            : -1.0;

        fputs("{\"id\":", stdout);
        write_json_string(stdout, train_id);
        fprintf(stdout, ",\"speed_mps\":%.2f,\"eta_sec\":%.1f,\"nearest_stop\":", speed_m_s, eta_seconds);
        write_json_string(stdout, stop_name);
        fputs("}\n", stdout);
        fflush(stdout);
    }

    return 0;
}
