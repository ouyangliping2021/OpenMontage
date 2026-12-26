// Trusted local bundle only. Project input is data, never a browser script or URL.
import { build } from "esbuild";
import { chromium } from "playwright-core";
import { createReadStream } from "node:fs";
import { writeFile } from "node:fs/promises";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { once } from "node:events";

export async function openStage(executablePath, runtime = "revideo") {
  if (runtime !== "revideo" && runtime !== "pixijs")
    throw Error("Unknown animation backend");
  const entry = runtime === "pixijs" ? "./src/pixi.ts" : "./src/view.ts";
  const bundle = await build({
    entryPoints: [fileURLToPath(new URL(entry, import.meta.url))],
    write: false,
    bundle: true,
    format: "iife",
    logLevel: "error",
  });
  const browser = await chromium.launch({
    executablePath,
    args:
      runtime === "pixijs"
        ? ["--enable-unsafe-swiftshader"]
        : ["--disable-gpu"],
  });
  try {
    const page = await browser.newPage({ serviceWorkers: "block" });
    let fault;
    page.on("pageerror", (e) => {
      fault = e;
    });
    page.on("console", (message) => {
      if (
        message.type() === "error" ||
        message.text().includes("PixiJS Error:")
      )
        fault = Error(message.text());
    });
    await page.route("**/*", (route) => route.abort());
    await page.addScriptTag({ content: bundle.outputFiles[0].text });
    return {
      async setup(data) {
        await page.evaluate(async (config) => {
          window.paint?.dispose?.();
          window.paint = await window.stage(config);
        }, data);
      },
      async sample(data) {
        const result = await page.evaluate(
          (frame) => window.paint(frame),
          data,
        );
        if (fault) throw fault;
        return result;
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

async function main([chrome, input, mode, runtime]) {
  const stage = await openStage(chrome, runtime);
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
      if (mode === "packed") {
        const alpha = mask ? Buffer.from(mask, "base64") : Buffer.alloc(0);
        const visibility = {};
        for (const focus of data.probes || []) {
          const probe = await stage.sample({ ...data, focus });
          visibility[focus] = {
            pixels: probe.visible,
            centroid: probe.centroid,
            fraction: probe.fraction,
          };
        }
        const header = JSON.stringify({
          bytes: png.length,
          mask: alpha.length,
          stats,
          visibility,
        });
        if (
          !process.stdout.write(
            Buffer.concat([Buffer.from(header + "\n"), png, alpha]),
          )
        ) {
          await once(process.stdout, "drain");
        }
      } else if (mode === "stills") {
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
