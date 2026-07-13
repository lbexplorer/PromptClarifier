import { describe, expect, it } from "vitest";

import { formatElapsedTime } from "./ResultPopover.jsx";


describe("result elapsed time", () => {
  it("formats milliseconds, seconds, and minutes for the result panel", () => {
    expect(formatElapsedTime(842)).toBe("0.8 秒");
    expect(formatElapsedTime(12_400)).toBe("12 秒");
    expect(formatElapsedTime(82_000)).toBe("1 分 22 秒");
  });
});
