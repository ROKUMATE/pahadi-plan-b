import "leaflet/dist/leaflet.css";
import type { LatLngBoundsExpression } from "leaflet";
import { useEffect, useMemo, useState } from "react";
import {
  CircleMarker,
  MapContainer,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import { BAND_COLOR, BAND_LABEL } from "../lib/bands";
import { SEGMENTS, places } from "../lib/corridor";
import type { Band, Decision } from "../types";
import styles from "./TripMap.module.css";

const BOUNDS: LatLngBoundsExpression = [
  [28.4, 76.4],
  [32.7, 77.4],
];
const GREY = "#8a97a6";
const MAJOR = new Set(["Delhi", "Chandigarh", "Manali", "Sissu", "Keylong"]);

function FitBounds({ bounds }: { bounds: LatLngBoundsExpression }) {
  const map = useMap();
  useEffect(() => {
    map.fitBounds(bounds, { padding: [28, 28] });
  }, [map, bounds]);
  return null;
}

export default function TripMap({ decision }: { decision: Decision | null }) {
  const bands = useMemo(() => decision?.bands ?? {}, [decision]);
  // Zoom to the stretch with trouble (amber/red) when there is one: that is what to look at.
  const trouble = useMemo(
    () => SEGMENTS.filter((seg) => bands[seg.id] && bands[seg.id] !== "green"),
    [bands],
  );
  const [whole, setWhole] = useState(false);
  const focus = !whole && trouble.length > 0;
  const view: LatLngBoundsExpression = useMemo(
    () => (focus ? trouble.flatMap((s) => s.points) : BOUNDS),
    [focus, trouble],
  );
  return (
    <div className={styles.wrap}>
      {trouble.length > 0 && (
        <div className={styles.toggle} role="group" aria-label="Map view">
          <button aria-pressed={!whole} onClick={() => setWhole(false)}>
            Problem area
          </button>
          <button aria-pressed={whole} onClick={() => setWhole(true)}>
            Whole route
          </button>
        </div>
      )}
      <MapContainer
        bounds={BOUNDS}
        className={styles.map}
        scrollWheelZoom={false}
        zoomSnap={0.25}
        aria-label="Map of the Delhi to Keylong road corridor coloured by risk"
      >
        <FitBounds bounds={view} />
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {SEGMENTS.slice(0, -1).map((seg, i) => (
          <Polyline
            key={`gap-${seg.id}`}
            positions={[
              seg.points[seg.points.length - 1],
              SEGMENTS[i + 1].points[0],
            ]}
            pathOptions={{
              color: GREY,
              weight: 2,
              dashArray: "2 6",
              opacity: 0.8,
            }}
            interactive={false}
          />
        ))}
        {SEGMENTS.map((seg) => {
          const band = bands[seg.id] as Band | undefined;
          return (
            <Polyline
              key={seg.id}
              positions={seg.points}
              pathOptions={{
                color: band ? BAND_COLOR[band] : GREY,
                weight: 7,
                opacity: 0.95,
                dashArray: band ? undefined : "8 8",
              }}
            >
              <Tooltip sticky>
                <strong>{seg.name}</strong>
                <br />
                {band ? BAND_LABEL[band] : "Not scored yet"}
              </Tooltip>
            </Polyline>
          );
        })}
        {places().map((p) => (
          <CircleMarker
            key={p.name}
            center={p.at}
            radius={5}
            pathOptions={{
              color: "#16345a",
              weight: 2,
              fillColor: "#fff",
              fillOpacity: 1,
            }}
          >
            <Tooltip
              permanent={focus || MAJOR.has(p.name)}
              direction="right"
              offset={[6, 0]}
            >
              {p.name}
            </Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
      <ul className={styles.legend} aria-label="Map legend">
        {(["green", "amber", "red"] as Band[]).map((b) => (
          <li key={b}>
            <span
              className={styles.swatch}
              style={{ background: BAND_COLOR[b] }}
            />
            {BAND_LABEL[b]}
            {b === "green"
              ? " (road clear)"
              : b === "amber"
                ? " (take care)"
                : " (do not go)"}
          </li>
        ))}
        <li>
          <span className={`${styles.swatch} ${styles.dashed}`} />
          Not scored yet
        </li>
      </ul>
    </div>
  );
}
