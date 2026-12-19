import { LoaderCircle, Radio } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

/** Bottom-centre status message. ``busy`` adds a spinner and a shimmer until it is replaced. */
export default function Toast({
  message,
  busy = false,
}: {
  message: string | null;
  busy?: boolean;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-x-0 bottom-6 z-[1000] flex justify-center px-4"
    >
      <AnimatePresence>
        {message && (
          <motion.div
            key={message}
            initial={{ opacity: 0, y: 16, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.25, ease: "easeOut" }}
            className="relative overflow-hidden rounded-control border border-line-strong bg-raised/95 py-3 pl-3.5 pr-5 text-sm text-snow shadow-lift backdrop-blur"
          >
            <span className="flex items-center gap-2.5">
              {busy ? (
                <LoaderCircle
                  size={16}
                  className="text-glacier motion-safe:animate-spin"
                  aria-hidden="true"
                />
              ) : (
                <Radio size={16} className="text-glacier" aria-hidden="true" />
              )}
              {message}
            </span>
            {busy && (
              <span className="shimmer absolute inset-x-0 bottom-0 h-0.5 overflow-hidden bg-glacier/10" />
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
