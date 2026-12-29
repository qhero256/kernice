# Security policy

🇬🇧 **English** · 🇪🇸 [Español](SECURITY.es.md)

Kernice changes system settings, and part of it does so as an administrator. The first rule of the project is never to damage
anybody's PC: when in doubt, the safest option wins.

## Reporting a problem

Please **do not open a public issue** for a vulnerability. Use GitHub's *Report a vulnerability* button (Security → Advisories) in
this repository. Say what you did, what happened and, if you can, a proof of concept. Fixes for confirmed problems go first, before
any new feature.

## What someone may try, and what stops them

| Who | What they want | What stops them |
|---|---|---|
| A website you visit | To give orders to Kernice | It only listens on `127.0.0.1`, on a random port; `Host` and `Origin` are checked; every call carries a random key; the address of the window has a key that works only once; no CORS |
| Another program or user of the PC | To use the open window | Without the key there is no answer, and the key does not show in the list of processes |
| Another program of your user | To have the administrator do something for it | The administrator's part only understands actions with a name, checks every piece of data again, does not trust paths or variables of the user, and runs from a folder only the administrator can write to |
| A malicious file, program or device name | To slip in orders or pages | No order is written as shell text; in PowerShell data goes in variables, never pasted; the page only writes text and its CSP is strict (`script-src 'self'`) |
| A link that points outside | To have something else deleted or changed | Deleting and unpacking never follow a link, and nothing leaves its folder |
| A tampered download | To slip in a program or a driver | HTTPS only; on Windows the digital signature is checked, on Linux the distribution signs them; if it does not match, it is deleted |

## Design rules

- **Every change is written down before it is made**, with the value there was, and can be undone. If the book of changes cannot be
  written or is broken, nothing is changed.
- **What another program changed later is not overwritten** when undoing.
- Windows Update, Microsoft Defender, the firewall and the services Microsoft asks not to turn off are never turned off.
- There is no door to run an arbitrary order: the window only sends the name of an action and its data.
- **Nothing stays running** for the automatic part: the task scheduler of the system itself wakes it up. The icon next to the clock is
  the only thing that stays, it has no permissions and it can be removed.
- A disk that is breaking is not repaired: first, the copy.
- Removing a program keeps its leftovers for 30 days before deleting them. System folders are not touched even if a program claims them.
- The **safe zone** uses what each system brings to isolate: Linux namespaces (bubblewrap), AppContainer or Windows Sandbox, and
  `sandbox-exec` on macOS. If it cannot be closed, it opens nothing. It does not protect against a flaw in the core of the system.
- Kernice **does not try to hide from antivirus programs**. Its code is public, it is not obfuscated, and it is scanned with Microsoft
  Defender and ClamAV before it is published.

## Versions with fixes

Security fixes come out in the latest version. Every published file has its fingerprint in `SHA256SUMS`.
