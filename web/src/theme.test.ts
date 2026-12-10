import { describe, expect, it } from "vitest";
import { THEME_DEFAULT, themeColour, themed } from "./theme";

describe("theme colours", () => {
  it("replaces theme references anywhere in a layout and leaves other values alone", () => {
    const doc = { elements: [{ id: "a", style: { color: "theme:primary", background: "#000000" }, props: { list: ["theme:accent", "plain"] } }] };
    const out = themed(doc);
    expect(out.elements[0].style.color).toBe(THEME_DEFAULT.primary);
    expect(out.elements[0].style.background).toBe("#000000");
    expect(out.elements[0].props.list).toEqual([THEME_DEFAULT.accent, "plain"]);
    expect(doc.elements[0].style.color).toBe("theme:primary"); // the saved layout is untouched
  });
  it("keeps unknown names as written", () => {
    expect(themeColour("theme:nope")).toBe("theme:nope");
    expect(themeColour("#123456")).toBe("#123456");
  });
});
