/* Windows encrypts the Discord sign-in (DPAPI). Node cannot ask it directly,
 * so PowerShell does; the text goes through its input, never on the command
 * line, where other programs could read it. Each call takes about half a
 * second and there are few: at the start, and when the sign-in changes. */

import { spawnSync } from "child_process";
import path from "path";

const SHELL = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");

function ask(what, b64) {
  if (process.platform !== "win32") return null;
  const script = "$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.Security; "
    + "$b = [Convert]::FromBase64String([Console]::In.ReadToEnd().Trim()); "
    + `[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::${what}($b, $null, 'CurrentUser'))`;
  const r = spawnSync(SHELL, ["-NoProfile", "-NonInteractive", "-Command", script],
    { input: b64, encoding: "utf8", windowsHide: true, timeout: 30000 });
  const out = (r.stdout || "").trim();
  return r.status === 0 && out ? out : null;
}

/* Both give null when Windows cannot (or this is not Windows). */
export function seal(text) {
  return ask("Protect", Buffer.from(text, "utf8").toString("base64"));
}

export function unseal(sealed) {
  const b64 = ask("Unprotect", sealed);
  return b64 === null ? null : Buffer.from(b64, "base64").toString("utf8");
}
