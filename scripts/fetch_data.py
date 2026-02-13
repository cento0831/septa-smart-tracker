import os
import time
import json
import argparse
import requests
import subprocess

try:
    import psycopg2
except Exception:
    psycopg2 = None

try:
    import redis
except Exception:
    redis = None

SEPTA_URL = os.environ.get("SEPTA_URL", "https://www3.septa.org/api/TrainView/index.php")


def init_postgres(conn):
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS vehicle_positions (
        id SERIAL PRIMARY KEY,
        vehicle_id TEXT,
        trip_id TEXT,
        route_id TEXT,
        lat DOUBLE PRECISION,
        lon DOUBLE PRECISION,
        speed DOUBLE PRECISION,
        bearing DOUBLE PRECISION,
        ts TIMESTAMP WITH TIME ZONE DEFAULT now()
    );
    """)
    conn.commit()


def fetch_once(pg_conn=None, r=None, engine_path=None, verbose=True):
    try:
        resp = requests.get(SEPTA_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        if verbose:
            print(f"Failed to fetch SEPTA data: {e}")
        return

    if not data:
        if verbose:
            print("No data returned from SEPTA.")
        return

    # Handle multiple trains; write each
    for train in data:
        trainno = str(train.get("trainno") or train.get("ID") or "unknown")
        lat = train.get("lat")
        lon = train.get("lon")
        speed = train.get("speed")
        bearing = train.get("bearing")
        trip_id = train.get("trip_id") or train.get("trip")

        payload = {
            "vehicle_id": trainno,
            "trip_id": trip_id,
            "lat": lat,
            "lon": lon,
            "speed": speed,
            "bearing": bearing,
            "raw": train,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        }

        if verbose:
            print("[Python] Retrieved:", payload)

        if pg_conn and psycopg2:
            try:
                cur = pg_conn.cursor()
                cur.execute(
                    "INSERT INTO vehicle_positions (vehicle_id, trip_id, lat, lon, speed, bearing) VALUES (%s,%s,%s,%s,%s,%s)",
                    (payload["vehicle_id"], payload["trip_id"], payload["lat"], payload["lon"], payload["speed"], payload["bearing"])
                )
                pg_conn.commit()
            except Exception as e:
                if verbose:
                    print(f"Postgres insert failed: {e}")

        if r and redis:
            try:
                key = f"vehicle:{payload['vehicle_id']}"
                r.set(key, json.dumps(payload))
                # publish a lightweight message for realtime subscribers
                r.publish("vehicles", json.dumps({"type": "position", "data": payload}))
            except Exception as e:
                if verbose:
                    print(f"Redis write failed: {e}")

        if engine_path:
            try:
                epoch = int(time.time())
                s = f"{payload['vehicle_id']} {payload['lat']} {payload['lon']} {epoch}\n"
                process = subprocess.Popen([engine_path], stdin=subprocess.PIPE, text=True)
                process.communicate(input=s)
            except Exception as e:
                if verbose:
                    print(f"Engine pipe failed: {e}")


def main():
    parser = argparse.ArgumentParser(description="Fetch SEPTA train data and write to DB/Redis or C engine")
    parser.add_argument("--loop", type=int, default=0, help="If >0, poll every N seconds")
    parser.add_argument("--engine", default=os.environ.get("ENGINE_PATH"), help="Path to C engine binary to pipe data into")
    parser.add_argument("--no-redis", action="store_true")
    parser.add_argument("--no-pg", action="store_true")
    args = parser.parse_args()

    pg_conn = None
    r = None

    if not args.no_pg and psycopg2:
        DATABASE_URL = os.environ.get("DATABASE_URL")
        if DATABASE_URL:
            try:
                pg_conn = psycopg2.connect(DATABASE_URL)
                init_postgres(pg_conn)
                print("Connected to Postgres")
            except Exception as e:
                print(f"Failed to connect to Postgres: {e}")
                pg_conn = None

    if not args.no_redis and redis:
        REDIS_URL = os.environ.get("REDIS_URL")
        if REDIS_URL:
            try:
                r = redis.from_url(REDIS_URL)
                # quick ping
                r.ping()
                print("Connected to Redis")
            except Exception as e:
                print(f"Failed to connect to Redis: {e}")
                r = None

    # run once, or loop
    if args.loop and args.loop > 0:
        print(f"Polling every {args.loop}s. Ctrl-C to stop.")
        try:
            while True:
                fetch_once(pg_conn=pg_conn, r=r, engine_path=args.engine)
                time.sleep(args.loop)
        except KeyboardInterrupt:
            print("Stopped by user")
    else:
        fetch_once(pg_conn=pg_conn, r=r, engine_path=args.engine)


if __name__ == "__main__":
    main()