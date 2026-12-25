// Trusted local bundle only. Project input is data, never a browser script or URL.
import { build } from "esbuild";
import { chromium } from "playwright-core";
import { createReadStream } from "node:fs";
import { writeFile } from "node:fs/promises";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { once } from "node:events";

export async function openStage(executablePath) {
  const bundle = await build({
    entryPoints: [fileURLToPath(new URL("./src/view.ts", import.meta.url))],
    write: false,
    bundle: true,
    format: "iife",
    logLevel: "error",
  });
  const browser = await chromium.launch({
    executablePath,
    args: ["--disable-gpu"],
  });
  try {
    const page = await browser.newPage({ serviceWorkers: "block" });
    page.on("pageerror", (e) => console.error(e));
    await page.route("**/*", (route) => route.abort());
    await page.addScriptTag({ content: bundle.outputFiles[0].text });
    return {
      async setup(data) {
        await page.evaluate(async (config) => {
          window.paint = await window.stage(config);
        }, data);
      },
      sample(data) {
        return page.evaluate((frame) => window.paint(frame), data);
      },
      close() {
        return browser.close();
      },
    };
  } catch (err) {
    await browser.close();
    throw err;
  }
}

async function main([chrome, input, mode]) {
  const stage = await openStage(chrome);
  let index = 0;
  try {
    for await (const line of createInterface({
      input: createReadStream(input),
    })) {
      const data = JSON.parse(line);
      if (data.setup) {
        await stage.setup(data.setup);
        continue;
      }
      const { image, mask, ...stats } = await stage.sample(data);
      const png = Buffer.from(image, "base64");
      if (mode === "stills") {
        await writeFile(index + ".png", png);
        await writeFile(index + ".mask.png", Buffer.from(mask, "base64"));
        await writeFile(index + ".json", JSON.stringify(stats));
      } else if (!process.stdout.write(png)) {
        await once(process.stdout, "drain");
      }
      index++;
    }
    if (!index) throw Error("Empty film");
  } finally {
    await stage.close();
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url))
  await main(process.argv.slice(2));
