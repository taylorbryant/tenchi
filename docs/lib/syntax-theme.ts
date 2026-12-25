/** Use a short palette so code reads like the rest of the guide. */
const scopes = [
  [
    "comment punctuation.definition.comment string.comment",
    "#606e68",
    "#a1aea8",
  ],
  ["punctuation meta.brace delimiter", "#52605b", "#b9c7bf"],
  ["keyword storage.type storage.modifier", "#705395", "#d6b8ee"],
  ["entity.name.function support.function", "#006c51", "#81dbbc"],
  [
    "entity.name.type entity.name.class support.type support.class",
    "#285b80",
    "#95cae5",
  ],
  ["string attribute.value", "#43644b", "#b5d6ad"],
  [
    "constant.numeric constant.language constant.character variable.language",
    "#915023",
    "#f6bc8d",
  ],
  [
    "meta.property-name support.type.property-name.json entity.name.tag.yaml attribute.name",
    "#285b80",
    "#95cae5",
  ],
  ["keyword.operator variable identifier", "#273c35", "#dce7e1"],
  [
    "markup.inserted meta.diff.header.to-file punctuation.definition.inserted",
    "#006c51",
    "#81dbbc",
  ],
  [
    "markup.deleted meta.diff.header.from-file punctuation.definition.deleted invalid",
    "#9e3839",
    "#fda4af",
  ],
  ["markup.heading meta.diff.range", "#52605b", "#b9c7bf"],
] as const;

function syntaxTheme(type: "light" | "dark", fg: string, bg: string) {
  return {
    name: `tenchi-${type}`,
    type,
    fg,
    bg,
    colors: { "editor.background": bg, "editor.foreground": fg },
    tokenColors: scopes.map(([names, light, dark]) => ({
      scope: names.split(" "),
      settings: { foreground: type === "light" ? light : dark },
    })),
  };
}
export const tenchiDarkTheme = syntaxTheme("dark", "#dce7e1", "#1c2320");
export const tenchiLightTheme = syntaxTheme("light", "#273c35", "#f6f8f7");
