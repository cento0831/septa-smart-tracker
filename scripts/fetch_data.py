import argparse
import json
import os
import subprocess
import time
import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

try:
    import psycopg2
except Exception:
    psycopg2 = None

try:
    import redis
except Exception:
    redis = None

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ENGINE_PATH = os.path.join(REPO_ROOT, "bin", "engine.exe")
DEFAULT_LIVE_STATE_PATH = os.path.join(REPO_ROOT, "web", "data", "live_state.json")
SEPTA_URL = os.environ.get("SEPTA_URL", "https://www3.septa.org/api/TrainView/index.php")


def _to_float(val):
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_int(val):
    if val is None or val == "":
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _direction_from_heading(heading):
    h = _to_float(heading)
    if h is None:
        return None
    if h >= 315 or h < 45:
        return "Northbound"
    if h < 135:
        return "Eastbound"
    if h < 225:
        return "Southbound"
    return "Westbound"


class PersistentEngine:
    """Manages a single long-lived C kinematics subprocess over stdin/stdout."""

    def __init__(self, engine_path):
        self.engine_path = engine_path
        self.proc = None

    def start(self):
        if not self.engine_path or not os.path.isfile(self.engine_path):
            return False
        if self.proc is not None and self.proc.poll() is None:
            return True
        self.proc = subprocess.Popen(
            [self.engine_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        return True

    def query(self, vehicle_id, lat, lon, epoch):
        if not self.start():
            return None
        clean_id = "".join(str(vehicle_id).split())[:31] or "unknown"
        try:
            self.proc.stdin.write(f"{clean_id} {lat} {lon} {epoch}\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
            if not line:
                return None
            return json.loads(line)
        except Exception as e:
            print(f"Engine pipe failed for {clean_id}: {e}")
            self.close()
            return None

    def close(self):
        if self.proc is None:
            return
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()
        finally:
            self.proc = None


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


def write_live_state(output_path, trains, updated_at):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    tmp_path = f"{output_path}.tmp"
    doc = {
        "ok": True,
        "updated_at": updated_at,
        "count": len(trains),
        "data": trains,
    }
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    os.replace(tmp_path, output_path)


def fetch_once(pg_conn=None, r=None, engine=None, output_path=DEFAULT_LIVE_STATE_PATH, verbose=True):
    try:
        resp = requests.get(SEPTA_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        if verbose:
            print(f"Failed to fetch SEPTA data: {e}")
        return

    if not isinstance(data, list):
        if verbose:
            print("Unexpected non-list data returned from SEPTA.")
        return

    epoch = int(time.time())
    ts_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
    enriched_trains = []

    for train in data:
        trainno = str(train.get("trainno") or train.get("ID") or "unknown").strip()
        lat = _to_float(train.get("lat"))
        lon = _to_float(train.get("lon"))
        speed = _to_float(train.get("speed"))
        bearing = _to_float(train.get("bearing") or train.get("heading"))
        trip_id = train.get("trip_id") or train.get("trip")
        route_id = train.get("line")

        engine_result = None
        if engine and lat is not None and lon is not None:
            engine_result = engine.query(trainno, lat, lon, epoch)

        enriched = {
            "train_id": trainno,
            "line": route_id,
            "lat": lat,
            "lon": lon,
            "next_stop": train.get("nextstop"),
            "delay": _to_int(train.get("late")),
            "direction": train.get("DIRECTION") or train.get("direction") or _direction_from_heading(bearing),
            "speed_mps": engine_result.get("speed_mps") if engine_result else None,
            "eta_sec": engine_result.get("eta_sec") if engine_result else None,
            "nearest_stop": engine_result.get("nearest_stop") if engine_result else None,
            "ts": ts_iso,
        }
        enriched_trains.append(enriched)

        if pg_conn and psycopg2:
            try:
                cur = pg_conn.cursor()
                cur.execute(
                    "INSERT INTO vehicle_positions (vehicle_id, trip_id, route_id, lat, lon, speed, bearing) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (
                        trainno,
                        trip_id,
                        route_id,
                        lat,
                        lon,
                        enriched["speed_mps"] if enriched["speed_mps"] is not None else speed,
                        bearing,
                    ),
                )
                pg_conn.commit()
            except Exception as e:
                if verbose:
                    print(f"Postgres insert failed: {e}")

        if r and redis:
            try:
                key = f"vehicle:{trainno}"
                r.set(key, json.dumps(enriched))
                r.publish("vehicles", json.dumps({"type": "position", "data": enriched}))
            except Exception as e:
                if verbose:
                    print(f"Redis write failed: {e}")

    write_live_state(output_path, enriched_trains, ts_iso)
    if verbose:
        print(f"[Python] Wrote {len(enriched_trains)} enriched trains to {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Fetch SEPTA train data, enrich via C engine, and write live_state.json")
    parser.add_argument("--loop", type=int, default=0, help="If >0, poll every N seconds")
    parser.add_argument("--engine", default=os.environ.get("ENGINE_PATH", DEFAULT_ENGINE_PATH), help="Path to C engine binary")
    parser.add_argument("--output", default=os.environ.get("LIVE_STATE_PATH", DEFAULT_LIVE_STATE_PATH), help="Output JSON path")
    parser.add_argument("--no-redis", action="store_true")
    parser.add_argument("--no-pg", action="store_true")
    args = parser.parse_args()

    pg_conn = None
    r = None

    if not args.no_pg and psycopg2:
        database_url = os.environ.get("DATABASE_URL")
        if database_url:
            try:
                pg_conn = psycopg2.connect(database_url)
                init_postgres(pg_conn)
                print("Connected to Postgres")
            except Exception as e:
                print(f"Failed to connect to Postgres: {e}")
                pg_conn = None

    if not args.no_redis and redis:
        redis_url = os.environ.get("REDIS_URL")
        if redis_url:
            try:
                r = redis.from_url(redis_url)
                r.ping()
                print("Connected to Redis")
            except Exception as e:
                print(f"Failed to connect to Redis: {e}")
                r = None

    engine = PersistentEngine(args.engine) if args.engine else None
    if engine:
        if engine.start():
            print(f"Started persistent C engine: {args.engine}")
        else:
            print(f"Warning: C engine not found at {args.engine}; running without C enrichment")

    try:
        if args.loop and args.loop > 0:
            print(f"Polling every {args.loop}s. Ctrl-C to stop.")
            while True:
                fetch_once(pg_conn=pg_conn, r=r, engine=engine, output_path=args.output)
                time.sleep(args.loop)
        else:
            fetch_once(pg_conn=pg_conn, r=r, engine=engine, output_path=args.output)
    except KeyboardInterrupt:
        print("Stopped by user")
    finally:
        if engine:
            engine.close()
        if pg_conn:
            pg_conn.close()


if __name__ == "__main__":
    main()
