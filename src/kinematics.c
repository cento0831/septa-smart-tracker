#include <math.h>
#include <string.h>
#include "kinematics.h"

double deg2rad(double deg) { return deg * (M_PI / 180.0); }

double haversine_m(double lat1, double lon1, double lat2, double lon2) {
    double R = 6371000.0; // Earth radius meters
    double dlat = deg2rad(lat2 - lat1);
    double dlon = deg2rad(lon2 - lon1);
    double a = sin(dlat/2)*sin(dlat/2) + cos(deg2rad(lat1))*cos(deg2rad(lat2))*sin(dlon/2)*sin(dlon/2);
    double c = 2 * atan2(sqrt(a), sqrt(1-a));
    return R * c;
}

int nearest_stop_index(const Stop *stops, int n_stops, double lat, double lon) {
    if (n_stops <= 0) return -1;
    int best = 0;
    double best_d = haversine_m(lat, lon, stops[0].lat, stops[0].lon);
    for (int i = 1; i < n_stops; ++i) {
        double d = haversine_m(lat, lon, stops[i].lat, stops[i].lon);
        if (d < best_d) { best_d = d; best = i; }
    }
    return best;
}

double estimate_speed_m_s(double prev_lat, double prev_lon, long prev_ts, double lat, double lon, long ts, double fallback) {
    if (prev_ts <= 0 || ts <= prev_ts) return fallback;
    double dist = haversine_m(prev_lat, prev_lon, lat, lon);
    long dt = ts - prev_ts;
    if (dt <= 0) return fallback;
    return dist / (double)dt;
}

double eta_seconds_between(double lat, double lon, double stop_lat, double stop_lon, double speed_m_s) {
    if (speed_m_s <= 0) return -1.0;
    double dist = haversine_m(lat, lon, stop_lat, stop_lon);
    return dist / speed_m_s;
}
