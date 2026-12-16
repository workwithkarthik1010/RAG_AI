import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(fileURLToPath(new URL("..", import.meta.url)));
const configuredApiUrl = process.env.RAG_API_BASE_URL;

if (!configuredApiUrl) {
  throw new Error("RAG_API_BASE_URL must be set to the Railway service URL");
}

const apiUrl = new URL(configuredApiUrl);
if (apiUrl.protocol !== "https:" || apiUrl.pathname !== "/" || apiUrl.search || apiUrl.hash) {
  throw new Error("RAG_API_BASE_URL must be an HTTPS origin without a path, query, or fragment");
}

const outputDirectory = resolve(root, "dist");
const marker = 'window.RAG_API_BASE_URL = "__RAG_API_BASE_URL__";';

await mkdir(outputDirectory, { recursive: true });
for (const filename of ["index.html", "public_chat.html"]) {
  const sourcePath = resolve(root, "app", "static", filename);
  const outputPath = resolve(outputDirectory, filename);
  const source = await readFile(sourcePath, "utf8");

  if (!source.includes(marker)) {
    throw new Error(`Frontend API URL marker was not found in app/static/${filename}`);
  }

  await writeFile(
    outputPath,
    source.replace(marker, `window.RAG_API_BASE_URL = ${JSON.stringify(apiUrl.origin)};`),
    "utf8",
  );
}
