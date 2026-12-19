import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { createTrip, parseItinerary } from "../api";
import { SEGMENTS, toggleSegment } from "../lib/corridor";
import type { ParsedDay, Vehicle } from "../types";
import ui from "../ui.module.css";
import styles from "./Setup.module.css";

export const SAMPLE =
  "Dec 26 drive Delhi to Manali, 27 Sissu snow day, 28 Solang, 29 back to Delhi";

const MAX_DAYS = 30;

function checkDays(days: ParsedDay[]): string | null {
  if (days.length === 0) return "Add at least one day.";
  const dates = days.map((d) => d.date);
  if (dates.some((d) => !d)) return "Every day needs a date.";
  if (new Set(dates).size !== dates.length)
    return "Two days share a date. Each date can be used once.";
  if (days.some((d) => d.segment_ids.length === 0))
    return "Pick at least one road segment for every day.";
  if (days.some((d) => !d.activity.trim()))
    return "Give every day a short activity.";
  return null;
}

export default function Setup() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [parsing, setParsing] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);
  const [days, setDays] = useState<ParsedDay[] | null>(null);
  const [label, setLabel] = useState("");
  const [vehicle, setVehicle] = useState<Vehicle>("2wd");
  const [vehicleKnown, setVehicleKnown] = useState(true);
  const [chatId, setChatId] = useState(import.meta.env.VITE_DEMO_CHAT_ID ?? "");
  const [hotel, setHotel] = useState(
    import.meta.env.VITE_DEMO_HOTEL_EMAIL ?? "",
  );
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const parse = async () => {
    setParsing(true);
    setParseError(null);
    try {
      const result = await parseItinerary(text);
      setDays(result.days);
      setLabel(result.label);
      setVehicle(result.vehicle ?? "2wd");
      setVehicleKnown(result.vehicle !== null);
    } catch (e) {
      setParseError(
        e instanceof Error ? e.message : "Could not read that itinerary.",
      );
    } finally {
      setParsing(false);
    }
  };

  const update = (i: number, patch: Partial<ParsedDay>) =>
    setDays(
      (cur) => cur && cur.map((d, j) => (j === i ? { ...d, ...patch } : d)),
    );

  const problem = days ? checkDays(days) : null;

  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (!days || problem) return;
    setCreating(true);
    setCreateError(null);
    try {
      const sorted = [...days].sort((a, b) => a.date.localeCompare(b.date));
      const { trip } = await createTrip({
        label: label.trim() || "My winter trip",
        vehicle,
        start_date: sorted[0].date,
        days: sorted,
        chat_id: chatId.trim() || undefined,
        hotel_email: hotel.trim() || undefined,
      });
      navigate(`/trip/${trip.trip_id}`);
    } catch (e) {
      setCreateError(
        e instanceof Error ? e.message : "Could not create the trip.",
      );
      setCreating(false);
    }
  };

  return (
    <div className={styles.layout}>
      <section className={ui.card} aria-labelledby="paste-h">
        <h1 id="paste-h">Plan a trip</h1>
        <div className={ui.field}>
          <label htmlFor="itinerary">Paste your itinerary</label>
          <textarea
            id="itinerary"
            className={ui.textarea}
            value={text}
            maxLength={4000}
            placeholder={SAMPLE}
            onChange={(e) => setText(e.target.value)}
          />
          <span className={ui.hint}>
            Dates and places in any format. Nothing is saved yet.
          </span>
        </div>
        {parseError && (
          <p className={ui.error} role="alert">
            {parseError}
          </p>
        )}
        <div className={styles.row}>
          <button
            className={ui.button}
            onClick={() => void parse()}
            disabled={parsing || !text.trim()}
          >
            {parsing ? "Reading…" : "Parse itinerary"}
          </button>
          <button
            className={ui.buttonGhost}
            type="button"
            onClick={() => setText(SAMPLE)}
          >
            Use a sample
          </button>
        </div>
      </section>

      {days && (
        <form className={ui.card} onSubmit={create} aria-labelledby="confirm-h">
          <h2 id="confirm-h">Check what we understood</h2>
          <p className={ui.hint}>
            Fix anything that looks wrong. The road segments are what the agent
            watches each day.
          </p>
          <div className={ui.field}>
            <label htmlFor="label">Trip name</label>
            <input
              id="label"
              className={ui.input}
              value={label}
              maxLength={120}
              onChange={(e) => setLabel(e.target.value)}
            />
          </div>

          {days.map((day, i) => (
            <div className={styles.day} key={i}>
              <div className={styles.dayHead}>
                <label>
                  Date
                  <input
                    type="date"
                    className={ui.input}
                    value={day.date}
                    onChange={(e) => update(i, { date: e.target.value })}
                  />
                </label>
                <label>
                  Activity
                  <input
                    className={ui.input}
                    value={day.activity}
                    maxLength={300}
                    onChange={(e) => update(i, { activity: e.target.value })}
                  />
                </label>
                <button
                  type="button"
                  className={ui.buttonGhost}
                  onClick={() =>
                    setDays((cur) => cur && cur.filter((_, j) => j !== i))
                  }
                  aria-label={`Remove day ${i + 1}`}
                >
                  Remove
                </button>
              </div>
              <fieldset className={styles.chips}>
                <legend>Roads driven this day</legend>
                {SEGMENTS.map((seg) => (
                  <button
                    type="button"
                    key={seg.id}
                    className={styles.chip}
                    aria-pressed={day.segment_ids.includes(seg.id)}
                    onClick={() =>
                      update(i, {
                        segment_ids: toggleSegment(day.segment_ids, seg.id),
                      })
                    }
                  >
                    {seg.name}
                  </button>
                ))}
              </fieldset>
            </div>
          ))}
          <button
            type="button"
            className={ui.buttonGhost}
            disabled={days.length >= MAX_DAYS}
            onClick={() =>
              setDays(
                (cur) =>
                  cur && [...cur, { date: "", segment_ids: [], activity: "" }],
              )
            }
          >
            Add a day
          </button>

          <fieldset className={styles.radios} style={{ marginTop: "1.2rem" }}>
            <legend>Your vehicle</legend>
            {(["2wd", "4x4"] as Vehicle[]).map((v) => (
              <label key={v}>
                <input
                  type="radio"
                  name="vehicle"
                  value={v}
                  checked={vehicle === v}
                  onChange={() => {
                    setVehicle(v);
                    setVehicleKnown(true);
                  }}
                />
                {v === "2wd" ? "2WD car" : "4x4"}
              </label>
            ))}
          </fieldset>
          {!vehicleKnown && (
            <p className={ui.hint}>
              Your text did not say what you drive. 2WD is assumed.
            </p>
          )}

          <div className={styles.two}>
            <div className={ui.field}>
              <label htmlFor="chat">Telegram chat id</label>
              <input
                id="chat"
                className={ui.input}
                value={chatId}
                inputMode="numeric"
                onChange={(e) => setChatId(e.target.value)}
              />
              <span className={ui.hint}>Where alerts are sent. Optional.</span>
            </div>
            <div className={ui.field}>
              <label htmlFor="hotel">Hotel email</label>
              <input
                id="hotel"
                type="email"
                className={ui.input}
                value={hotel}
                onChange={(e) => setHotel(e.target.value)}
              />
              <span className={ui.hint}>
                Requests are only sent after you approve them.
              </span>
            </div>
          </div>

          {problem && (
            <p className={ui.error} role="alert">
              {problem}
            </p>
          )}
          {createError && (
            <p className={ui.error} role="alert">
              {createError}
            </p>
          )}
          <button
            className={ui.button}
            type="submit"
            disabled={creating || !!problem}
          >
            {creating ? "Creating…" : "Create trip"}
          </button>
        </form>
      )}
    </div>
  );
}
