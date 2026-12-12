// Quarto runs this with its bundled Deno before rendering. Use the existing
// environment and let rendering continue if the freshness check cannot run.

const note = (reason: string) =>
  console.log(`Note: freshness check skipped (${reason})`);

try {
  const result = await new Deno.Command("uv", {
    args: ["run", "--no-sync", "--quiet", "doc-check", "--pre-render"],
    env: { PYTHONIOENCODING: "utf-8" },
    stdout: "piped",
    stderr: "piped",
  }).output();
  const out = new TextDecoder().decode(result.stdout).trim();
  if (out) console.log(out);
  if (!result.success) {
    const err = new TextDecoder().decode(result.stderr).trim().split(/\r?\n/)[0];
    note(`uv exited with code ${result.code}${err ? `: ${err}` : ""}`);
  }
} catch (error) {
  note(error instanceof Deno.errors.NotFound ? "uv is not installed" : String(error));
}
