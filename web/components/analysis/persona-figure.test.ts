import { describe, expect, test } from "bun:test";
import { traits } from "./persona-figure";

describe("traits", () => {
  test("reads the grandparents", () => {
    expect(traits("👴")).toMatchObject({ gender: "man", age: "old", hair: "sides", hairColor: "white" });
    expect(traits("👵")).toMatchObject({ gender: "woman", age: "old", hair: "bun", hairColor: "white" });
    expect(traits("🧓")).toMatchObject({ age: "old", hairColor: "grey" });
  });

  test("reads hair and beard modifiers", () => {
    expect(traits("🧔‍♂️")).toMatchObject({ gender: "man", beard: true });
    expect(traits("👩‍🦰")).toMatchObject({ gender: "woman", hair: "long", hairColor: "red" });
    expect(traits("🧑‍🦱")).toMatchObject({ hair: "curly" });
    expect(traits("👨‍🦲")).toMatchObject({ gender: "man", hair: "bald", age: "older" });
    expect(traits("👩‍🦳")).toMatchObject({ gender: "woman", hairColor: "white", age: "older" });
    expect(traits("👱‍♀️")).toMatchObject({ gender: "woman", hairColor: "blond", hair: "long" });
    expect(traits("👱‍♂️")).toMatchObject({ gender: "man", hairColor: "blond", hair: "short" });
  });

  test("reads a skin-tone modifier", () => {
    expect(traits("👩🏾").skin).toBe(3);
    expect(traits("👩").skin).toBeNull();
  });

  test("falls back for anything else", () => {
    expect(traits("?")).toMatchObject({ gender: "person", age: "adult", hair: "short" });
  });
});
