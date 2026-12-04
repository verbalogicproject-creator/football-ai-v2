import { cp, readdir, rm, mkdir } from "node:fs/promises";
import { join } from "node:path";

for (const license of ["Barlow-LICENSE.txt", "SourceSerif-LICENSE.txt"]) {
  await cp(join("src/assets/fonts", license), join("dist/assets", license));
}

for (const [source, name] of [
  ["dist", "fan_ui"],
  ["dist-pack", "pack_ui"],
]) {
  const target = join("files/pipeline/kg_rag_pipeline", name);
  await mkdir(target, { recursive: true });
  await cp(source, target, { recursive: true });
  const assets = new Set(await readdir(join(source, "assets")));
  for (const file of await readdir(join(target, "assets"))) {
    if (!assets.has(file)) await rm(join(target, "assets", file));
  }
}
