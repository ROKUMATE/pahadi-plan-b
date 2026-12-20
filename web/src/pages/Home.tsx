import { CorridorGroups, OUTSIDE_NOTE } from "../components/Coverage";
import { ArrowRight, Brain, Check, Radar, Send } from "lucide-react";
import { motion } from "motion/react";
import AlertCard from "../components/AlertCard";
import BandChip from "../components/BandChip";
import { DEMO_TRIP } from "../components/Shell";
import Snow from "../components/Snow";
import { Card, Eyebrow, LinkButton } from "../components/ui";

// Sample data for the preview card: the wording of a real agent run on the Dec 5 replay.
const SAMPLE_ALERT =
  "Sun 20 Dec, Atal Tunnel (N) → Sissu: closed. Tourist traffic towards Sissu has been stopped until the road is cleared (Lahaul-Spiti Police, 10 min ago).";
const SAMPLE_PLAN_B =
  "Stay in Manali on Sunday and keep the Sissu day for later in the trip. Follow police and district administration instructions.";

const STEPS = [
  {
    icon: Radar,
    title: "Watch",
    body: "Every 30 minutes it pulls the weather forecast, official alerts and the news for each stretch of your route.",
  },
  {
    icon: Brain,
    title: "Reason",
    body: "It reads the reports, weighs how fresh they are and how far to trust the source, and scores every segment.",
  },
  {
    icon: Send,
    title: "Act",
    body: "You get a Telegram alert with a Plan B. A message to your hotel goes out only after you tap approve.",
  },
];

const AWS = [
  "Amazon Bedrock AgentCore",
  "Amazon Nova",
  "AWS Lambda",
  "EventBridge Scheduler",
  "DynamoDB",
  "API Gateway",
  "SES",
  "Amplify",
];

const rise = (delay: number) => ({
  initial: { opacity: 0, y: 14 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.6, delay, ease: [0.22, 1, 0.36, 1] as const },
});

function Preview() {
  return (
    <div className="relative w-full max-w-[440px] [perspective:1400px]">
      <div
        className="absolute -inset-10 -z-10 rounded-full bg-[radial-gradient(closest-side,rgb(125_211_252/0.14),transparent)]"
        aria-hidden="true"
      />
      <motion.div
        initial={{ opacity: 0, rotateY: -4, rotateX: 2, y: 24 }}
        animate={{ opacity: 1, rotateY: -11, rotateX: 5, y: 0 }}
        transition={{ duration: 1, delay: 0.25, ease: [0.22, 1, 0.36, 1] }}
        className="origin-left [transform-style:preserve-3d]"
      >
        <Card className="w-full p-4 shadow-lift">
          <div className="mb-3 flex items-center justify-between">
            <span className="font-mono text-[12px] text-muted tabular">
              Sat 19 Dec · 22:43 IST
            </span>
            <span className="rounded-full bg-glacier/10 px-2 py-0.5 text-[11px] font-semibold text-glacier ring-1 ring-inset ring-glacier/25">
              Replay
            </span>
          </div>
          <div className="mb-3 flex flex-wrap gap-1.5">
            <BandChip band="green" size="xs" />
            <BandChip band="amber" size="xs" />
            <BandChip band="red" size="xs" />
          </div>
          <AlertCard
            alert={SAMPLE_ALERT}
            planB={SAMPLE_PLAN_B}
            glow
            className="!rounded-[12px]"
          />
        </Card>
      </motion.div>
      <motion.div
        {...rise(0.9)}
        className="absolute -bottom-5 left-8 flex items-center gap-2 rounded-full border border-line-strong bg-raised px-3 py-1.5 text-[12px] text-snow shadow-lift"
      >
        <span className="grid size-4 place-items-center rounded-full bg-clear/15 text-clear">
          <Check size={11} strokeWidth={3} aria-hidden="true" />
        </span>
        Alert sent on Telegram
        <span className="font-mono text-muted">· 19 s</span>
      </motion.div>
    </div>
  );
}

export default function Home() {
  return (
    <>
      <Snow />
      <section className="relative mx-auto grid max-w-[1280px] items-center gap-14 px-5 pb-16 pt-16 lg:min-h-[calc(100dvh-3rem)] lg:grid-cols-[1.05fr_1fr] lg:pb-24 lg:pt-10">
        <div>
          <motion.div {...rise(0)}>
            <Eyebrow>Winter road-trip guardian</Eyebrow>
          </motion.div>
          <motion.h1
            {...rise(0.08)}
            className="mt-5 font-display text-[64px] leading-[1.02] tracking-[-0.01em] text-snow md:text-[76px]"
          >
            Your hill trip, watched <em className="text-glacier">all night</em>.
          </motion.h1>
          <motion.p
            {...rise(0.16)}
            className="mt-6 max-w-[520px] text-[17px] leading-relaxed text-muted"
          >
            An AI agent watches every stretch of road from Delhi to Manali, the
            Atal Tunnel and Sissu, and messages you a Plan B before snow or a
            closure ruins the day.
          </motion.p>
          <motion.div
            {...rise(0.24)}
            className="mt-9 flex flex-wrap items-center gap-3"
          >
            <LinkButton to={`/trip/${DEMO_TRIP}`} size="lg">
              Open live demo
              <ArrowRight size={16} aria-hidden="true" />
            </LinkButton>
            <LinkButton to="/new" variant="secondary" size="lg">
              Plan a trip
            </LinkButton>
          </motion.div>
          <motion.p {...rise(0.32)} className="mt-7 text-[13px] text-muted">
            Advisory only · nothing reaches your hotel without your tap
          </motion.p>
        </div>
        <div className="flex justify-center lg:justify-end lg:pr-6">
          <Preview />
        </div>
      </section>

      <section
        className="relative mx-auto max-w-[1280px] px-5 pb-20"
        aria-labelledby="how-h"
      >
        <Eyebrow>How it works</Eyebrow>
        <h2
          id="how-h"
          className="mt-3 text-[28px] font-semibold tracking-[-0.02em]"
        >
          Three steps, every half hour, all night.
        </h2>
        <ol className="mt-8 grid gap-4 md:grid-cols-3">
          {STEPS.map((step, i) => (
            <li key={step.title} className="relative">
              <Card className="h-full p-6">
                <div className="flex items-center justify-between">
                  <span className="grid size-10 place-items-center rounded-control border border-line-strong bg-raised text-glacier">
                    <step.icon size={19} aria-hidden="true" />
                  </span>
                  <span className="font-mono text-[12px] text-muted">
                    0{i + 1}
                  </span>
                </div>
                <h3 className="mt-5 text-[17px] font-semibold tracking-tight">
                  {step.title}
                </h3>
                <p className="mt-2 text-[14px] leading-relaxed text-muted">
                  {step.body}
                </p>
              </Card>
              {i < STEPS.length - 1 && (
                <ArrowRight
                  size={16}
                  className="absolute -right-3 top-1/2 z-10 hidden -translate-y-1/2 text-muted md:block"
                  aria-hidden="true"
                />
              )}
            </li>
          ))}
        </ol>
      </section>

      <section
        className="relative mx-auto max-w-[1280px] px-5 pb-20"
        aria-labelledby="routes-h"
      >
        <Eyebrow>Covered routes</Eyebrow>
        <h2
          id="routes-h"
          className="mt-3 text-[28px] font-semibold tracking-[-0.02em]"
        >
          Where Pahadi Plan B watches today.
        </h2>
        <Card className="mt-6 p-6">
          <CorridorGroups wide />
          <p className="mt-5 border-t border-line pt-3 text-[13px] text-muted">
            {OUTSIDE_NOTE}
          </p>
        </Card>
      </section>

      <section
        className="relative mx-auto max-w-[1280px] px-5 pb-24"
        aria-labelledby="aws-h"
      >
        <Card className="flex flex-col gap-4 p-6 md:flex-row md:items-center md:gap-8">
          <h2
            id="aws-h"
            className="shrink-0 text-[13px] font-semibold uppercase tracking-[0.16em] text-muted"
          >
            Built on AWS
          </h2>
          <ul className="flex flex-wrap gap-2">
            {AWS.map((name) => (
              <li
                key={name}
                className="rounded-full border border-line-strong bg-raised px-3 py-1 text-[13px] text-snow/90"
              >
                {name}
              </li>
            ))}
          </ul>
        </Card>
      </section>
    </>
  );
}
