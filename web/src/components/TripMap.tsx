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
import { whyLine } from "../lib/why";
import type { Band, Decision } from "../types";
import BandChip from "./BandChip";

const BOUNDS: LatLngBoundsExpression = [
  [28.4, 76.4],
  [32.7, 77.4],
];
const UNSCORED = "#5b6779";
// Labelled on the whole-route view (Sissu sits on top of Keylong at that zoom).
const MAJOR = new Set(["Delhi", "Chandigarh", "Manali", "Keylong"]);
// CARTO's public basemaps now need an API key (every tile is an "API KEY REQUIRED" watermark),
// so the dark base is Esri"s Dark Gray Canvas (no key), tinted toward the night palette by drawing it half-transparent.
const TILES =
  "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}";
const ATTRIBUTION =
  'Tiles © <a href="https://www.esri.com/">Esri</a> · © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function FitBounds({ bounds }: { bounds: LatLngBoundsExpression }) {
  const map = useMap();
  useEffect(() => {
    map.fitBounds(bounds, { padding: [36, 36] });
  }, [map, bounds]);
  return null;
}

function Legend() {
  return (
    <ul
      aria-label="Map legend"
      className="absolute bottom-3 left-3 z-[500] flex flex-col gap-1.5 rounded-control border border-line-strong bg-night/85 px-3 py-2.5 text-[12px] text-muted shadow-lift backdrop-blur"
    >
      {(["green", "amber", "red"] as Band[]).map((b) => (
        <li key={b} className="flex items-center gap-2">
          <span
            className="h-1.5 w-5 rounded-full"
            style={{
              background: BAND_COLOR[b],
              boxShadow: `0 0 8px ${BAND_COLOR[b]}`,
            }}
          />
          <span className="text-snow/90">{BAND_LABEL[b]}</span>
          <span>
            {b === "green"
              ? "road clear"
              : b === "amber"
                ? "take care"
                : "do not go"}
          </span>
        </li>
      ))}
      <li className="flex items-center gap-2">
        <span className="h-0 w-5 border-t-2 border-dashed border-faint" />
        <span>Not scored yet</span>
      </li>
    </ul>
  );
}

/** The corridor on a dark basemap: each segment a glowing 6px line in its band colour.
 * ``pulse`` makes blocked segments breathe (after a replay lands). */
export default function TripMap({
  decision,
  pulse = false,
  used,
}: {
  decision: Decision | null;
  pulse?: boolean;
  /** Segment ids the trip uses. Others are not drawn. Omit to draw the whole corridor. */
  used?: ReadonlySet<string>;
}) {
  const segments = useMemo(
    () => (used ? SEGMENTS.filter((s) => used.has(s.id)) : SEGMENTS),
    [used],
  );
  const bands = useMemo(() => decision?.bands ?? {}, [decision]);
  const bounds: LatLngBoundsExpression = useMemo(
    () =>
      used && segments.length ? segments.flatMap((s) => s.points) : BOUNDS,
    [used, segments],
  );
  // Zoom to the stretch with trouble (amber/red) when there is one: that is what to look at.
  const trouble = useMemo(
    () => segments.filter((seg) => bands[seg.id] && bands[seg.id] !== "green"),
    [bands, segments],
  );
  const [whole, setWhole] = useState(false);
  const focus = !whole && trouble.length > 0;
  const view: LatLngBoundsExpression = useMemo(
    () => (focus ? trouble.flatMap((s) => s.points) : bounds),
    [focus, trouble, bounds],
  );

  return (
    <div className="relative h-full min-h-[320px] overflow-hidden rounded-card border border-line bg-night shadow-card">
      {trouble.length > 0 && (
        <div
          role="group"
          aria-label="Map view"
          className="absolute right-3 top-3 z-[500] flex rounded-control border border-line-strong bg-night/85 p-0.5 backdrop-blur"
        >
          {[
            ["Problem area", false],
            ["Whole route", true],
          ].map(([text, value]) => (
            <button
              key={text as string}
              type="button"
              aria-pressed={whole === value}
              onClick={() => setWhole(value as boolean)}
              className={`h-7 rounded-[7px] px-2.5 text-[12px] font-medium transition-colors ${
                whole === value
                  ? "bg-raised text-snow ring-1 ring-line-strong"
                  : "text-muted hover:text-snow"
              }`}
            >
              {text as string}
            </button>
          ))}
        </div>
      )}
      <MapContainer
        bounds={bounds}
        className="h-full w-full !bg-night"
        scrollWheelZoom={false}
        // Whole zoom levels only: fractional zoom scales tiles and leaves hairline gaps between them.
        zoomSnap={1}
        attributionControl
        aria-label="Map of the Delhi to Keylong road corridor coloured by risk"
      >
        <FitBounds bounds={view} />
        {/* Half-transparent over the night background: tints the grey canvas navy, no CSS filter. */}
        <TileLayer
          attribution={ATTRIBUTION}
          url={TILES}
          maxZoom={16}
          opacity={0.62}
        />
        {segments.slice(0, -1).map((seg, i) => {
          const next = segments[i + 1];
          // Dashed link only between segments that touch on the corridor.
          if (SEGMENTS.indexOf(next) !== SEGMENTS.indexOf(seg) + 1) return null;
          return (
            <Polyline
              key={`gap-${seg.id}`}
              positions={[seg.points[seg.points.length - 1], next.points[0]]}
              pathOptions={{
                color: UNSCORED,
                weight: 2,
                dashArray: "2 6",
                opacity: 0.7,
              }}
              interactive={false}
            />
          );
        })}
        {segments.map((seg) => {
          const band = bands[seg.id] as Band | undefined;
          const color = band ? BAND_COLOR[band] : UNSCORED;
          const breathe = pulse && band === "red";
          return [
            band && (
              <Polyline
                // className is only read when the layer is created, so remount when it changes.
                key={`glow-${seg.id}-${band}-${breathe}`}
                positions={seg.points}
                pathOptions={{
                  color,
                  weight: 18,
                  opacity: breathe ? 0.45 : 0.18,
                  lineCap: "round",
                  className: breathe ? "seg-pulse" : undefined,
                }}
                interactive={false}
              />
            ),
            <Polyline
              key={seg.id}
              positions={seg.points}
              pathOptions={{
                color,
                weight: 6,
                opacity: band ? 1 : 0.8,
                lineCap: "round",
                dashArray: band ? undefined : "6 8",
              }}
            >
              <Tooltip sticky>
                <div className="flex min-w-[200px] max-w-[260px] flex-col gap-1.5">
                  <div className="flex items-center justify-between gap-3">
                    <strong className="text-[13px] font-semibold text-snow">
                      {seg.name}
                    </strong>
                    <BandChip band={band ?? null} size="xs" />
                  </div>
                  <span className="whitespace-normal text-[12px] leading-snug text-muted">
                    {whyLine(seg.id, decision)}
                  </span>
                </div>
              </Tooltip>
            </Polyline>,
          ];
        })}
        {places(used).map((p) => (
          <CircleMarker
            key={`${p.name}-${focus}`}
            center={p.at}
            radius={MAJOR.has(p.name) ? 4.5 : 3.5}
            pathOptions={{
              color: "#070b14",
              weight: 2,
              fillColor: "#e8eef7",
              fillOpacity: 1,
            }}
          >
            <Tooltip
              permanent={focus || MAJOR.has(p.name)}
              direction="right"
              offset={[6, 0]}
              className="place-label"
            >
              {p.name}
            </Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
      <Legend />
    </div>
  );
}
