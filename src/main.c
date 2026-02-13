#include <stdio.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include "kinematics.h"

#define MAX_VEHICLES 2048

typedef struct {
    int id;
    double lat;
    double lon;
    long ts; // epoch seconds of last seen
    int has_prev;
    double prev_lat;
    double prev_lon;
    long prev_ts;
} Vehicle;

// A small sample of stops (lat, lon) — extend as needed
Stop STOPS[] = {
    {1, "30th Street Station", 39.9556, -75.1810},
    {2, "Suburban Station", 39.9558, -75.1645},
    {3, "Jefferson Station", 39.9526, -75.1579},
    {4, "Temple University", 39.9777, -75.1565},
    {5, "Norristown - Elm Street", 40.1211, -75.3371}
};
int N_STOPS = sizeof(STOPS) / sizeof(STOPS[0]);

static Vehicle vehicles[MAX_VEHICLES];


Vehicle *find_vehicle(int id) {
    for (int i = 0; i < MAX_VEHICLES; ++i) {
        if (vehicles[i].id == id) return &vehicles[i];
        if (vehicles[i].id == 0) {
            vehicles[i].id = id;
            vehicles[i].has_prev = 0;
            return &vehicles[i];
        }
    }
    return NULL;
}

// Nearest stop and distance calculations moved to include/kinematics.h and src/kinematics.c

int main() {
    // Expect lines of: [id] [lat] [lon] [epoch]
    int train_id;
    double lat, lon;
    long epoch;

    printf("[C Engine] Ready — waiting for input lines: id lat lon epoch\n");

    while (scanf("%d %lf %lf %ld", &train_id, &lat, &lon, &epoch) == 4) {
        printf("\n[C Engine] Data Received!\n");
        printf("Tracking Train: %d\n", train_id);
        printf("Coordinates: %.6f, %.6f @ %ld\n", lat, lon, epoch);

        Vehicle *v = find_vehicle(train_id);
        if (!v) {
            printf("No slot available for vehicle %d\n", train_id);
            continue;
        }

        double speed_m_s = -1.0;
        if (v->has_prev) {
            double dist = haversine_m(v->prev_lat, v->prev_lon, lat, lon);
            long dt = epoch - v->prev_ts;
            if (dt > 0) {
                speed_m_s = dist / (double)dt;
            }
        }

        // Update vehicle history
        v->prev_lat = lat;
        v->prev_lon = lon;
        v->prev_ts = epoch;
        v->has_prev = 1;

        if (speed_m_s > 0) {
            printf("Estimated speed: %.2f m/s (%.2f km/h)\n", speed_m_s, speed_m_s * 3.6);
        } else {
            printf("Estimated speed: unknown (using fallback)\n");
            speed_m_s = 10.0; // fallback ~36 km/h
        }

        int si = nearest_stop_index(STOPS, N_STOPS, lat, lon);
        Stop s = STOPS[si];
        double dist_to_stop = haversine_m(lat, lon, s.lat, s.lon);
        double eta_seconds = eta_seconds_between(lat, lon, s.lat, s.lon, speed_m_s);

        time_t predicted = (time_t)(epoch + (long)round(eta_seconds));
        char timestr[64];
        struct tm tm;
    #if defined(_MSC_VER)
        gmtime_s(&tm, &predicted);
    #elif defined(_WIN32)
        {
            struct tm *tmp = gmtime(&predicted);
            if (tmp) tm = *tmp;
            else memset(&tm, 0, sizeof(tm));
        }
    #else
        gmtime_r(&predicted, &tm);
    #endif
        strftime(timestr, sizeof(timestr), "%Y-%m-%dT%H:%M:%SZ", &tm);

        printf("Nearest stop: %s (id=%d) — %.0f meters away\n", s.name, s.id, dist_to_stop);
        printf("Predicted arrival: %s (in %.0f seconds)\n", timestr, eta_seconds);
        fflush(stdout);
    }

    printf("[C Engine] Input stream closed.\n");
    return 0;
}