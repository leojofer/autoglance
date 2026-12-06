import { copyFile, mkdir } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";

const weights = ["Light", "Regular", "Ultrabold"];
const source = join(homedir(), "Library/Fonts");
const target = join(import.meta.dir, "../public/fonts");

await mkdir(target, { recursive: true });
for (const weight of weights) {
  const file = `PPNeueMachina-Inktrap${weight}.otf`;
  await copyFile(join(source, file), join(target, file));
  console.log(`copied ${file}`);
}
