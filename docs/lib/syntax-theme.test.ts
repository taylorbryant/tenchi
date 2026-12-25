import { expect, test } from "bun:test";
import { tenchiDarkTheme, tenchiLightTheme } from "./syntax-theme";

function luminance(hex: string) {
  const [red, green, blue] = [1, 3, 5].map((i) => {
    const channel = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
    return channel <= 0.04045
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return red * 0.2126 + green * 0.7152 + blue * 0.0722;
}
for (const theme of [tenchiLightTheme, tenchiDarkTheme]) {
  test(`${theme.name} tokens have at least 4.5:1 contrast`, () => {
    const background = luminance(theme.bg);
    for (const token of [
      theme.fg,
      ...theme.tokenColors.map((rule) => rule.settings.foreground),
    ]) {
      const foreground = luminance(token);
      expect(
        (Math.max(foreground, background) + 0.05) /
          (Math.min(foreground, background) + 0.05),
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
  test(`${theme.name} styles code and diffs`, () => {
    expect(theme.colors["editor.background"]).toBe(theme.bg);
    const scopes = theme.tokenColors.flatMap((rule) => rule.scope);
    for (const scope of [
      "comment",
      "keyword",
      "entity.name.function",
      "constant.numeric",
      "support.type.property-name.json",
      "markup.inserted",
      "markup.deleted",
    ]) {
      expect(scopes).toContain(scope);
    }
  });
}
