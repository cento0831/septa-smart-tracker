#ifndef KINEMATICS_H
#define KINEMATICS_H

/** Minimal stop definition used for nearest-stop kinematics. */
typedef struct {
    int id;
    const char *name;
    double lat;
    double lon;
} Stop;

double deg2rad(double deg);
double haversine_m(double lat1, double lon1, double lat2, double lon2);
int nearest_stop_index(const Stop *stops, int n_stops, double lat, double lon);
double estimate_speed_m_s(double prev_lat, double prev_lon, long prev_ts, double lat, double lon, long ts, double fallback);
double eta_seconds_between(double lat, double lon, double stop_lat, double stop_lon, double speed_m_s);

#endif // KINEMATICS_H
