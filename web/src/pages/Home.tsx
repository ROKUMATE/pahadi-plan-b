import { Link } from "react-router-dom";
import ui from "../ui.module.css";
import styles from "./Home.module.css";

export default function Home() {
  return (
    <>
      <section className={styles.hero}>
        <h1>Your winter road trip, watched for you.</h1>
        <p className={styles.lead}>
          Paste your itinerary for Delhi → Manali → Atal Tunnel → Sissu. An
          agent reads weather, official alerts and news, scores every stretch of
          road, and sends a Plan B to your Telegram before you set out. Anything
          it wants to ask your hotel waits for your approval.
        </p>
      </section>
      <div className={styles.cards}>
        <div className={ui.card}>
          <h2>Plan a trip</h2>
          <p>
            Paste an itinerary, check the days it understood, and start
            watching.
          </p>
          <Link to="/setup" className={ui.button}>
            Plan a trip
          </Link>
        </div>
        <div className={ui.card}>
          <h2>See it work</h2>
          <p>
            Open the demo family trip and replay the real Dec 5 closure of the
            Atal Tunnel road.
          </p>
          <Link to="/trip/fam-manali-dec26" className={ui.buttonGhost}>
            Open demo trip
          </Link>
        </div>
      </div>
    </>
  );
}
