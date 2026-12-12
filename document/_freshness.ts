// Quarto runs this script before every render and preview (`pre-render` in
// _quarto.yml), with the Deno that comes with Quarto, so it works even where
// uv is not installed. It asks `uv run doc-check --pre-render` whether the
// notebooks' outputs are up to date. It never stops the render: if uv is
// missing or fails, it prints a note and the render goes on.

const note = (reason: string) =>
  console.log(`Note: freshness check skipped (${reason})`);

try {
  const result = await new Deno.Command("uv", {
    args: ["run", "--no-sync", "--quiet", "doc-check", "--pre-render"],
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
