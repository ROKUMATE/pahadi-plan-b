import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/coverage", () => ({
  COVERAGE: [
    {
      id: "a",
      name: "Alpha corridor",
      stretches: [
        { id: "DEL-CHD", name: "Delhi → Chandigarh", places: ["Delhi"] },
      ],
      places: ["Delhi"],
    },
    {
      id: "b",
      name: "Beta corridor",
      stretches: [
        { id: "SIS-KEY", name: "Sissu → Keylong", places: ["Keylong"] },
      ],
      places: ["Keylong"],
    },
  ],
}));

import { CorridorGroups } from "./Coverage";

afterEach(cleanup);

describe("CorridorGroups", () => {
  it("lists each exported corridor as its own group", () => {
    render(<CorridorGroups mapped={false} />);
    const alpha = screen.getByRole("region", { name: "Alpha corridor" });
    const beta = screen.getByRole("region", { name: "Beta corridor" });
    expect(within(alpha).getByText("Delhi")).toBeInTheDocument();
    expect(within(alpha).queryByText("Keylong")).not.toBeInTheDocument();
    expect(within(beta).getByText("Keylong")).toBeInTheDocument();
  });
});
