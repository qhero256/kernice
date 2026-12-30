<div align="center">

### 🇬🇧 English &nbsp;·&nbsp; [🇪🇸 Español](README.es.md)


<img src="ui/kernice.svg" width="110" alt="Kernice logo">

# Kernice

### Your PC, fast again. One button, plain words, and a way back.

Free memory · games · drivers · blue screens · repairs · uninstall · disks · internet · protection · files

Made by **Qhero** · [qhero.net](https://qhero.net) · [Legal notice](LEGAL.md)

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-2ed573.svg)](LICENSE)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-2ed573.svg)
![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0a6ebd.svg)
![Linux](https://img.shields.io/badge/Linux-any%20distro-f5a524.svg)
![macOS](https://img.shields.io/badge/macOS-11%2B-8892a0.svg)


<img src="docs/img/home-en.png" width="860" alt="Kernice home: what is using the memory, the Optimize button and a list of everyday problems to pick from">

</div>

---

## 🤔 What is Kernice?

A PC gets slow, fills up and starts to fail, and fixing it takes ten different programs that nobody explains. **Kernice does it
all from one window**, and says what each thing is in words anybody understands.

1. You press **Optimize**, or you pick what is wrong: “It is slow”, “I think I have a virus”, “There is no space left”…
2. Kernice looks, explains what it has found and proposes how to fix it.
3. You decide. **Everything it changes is written down**, and one button leaves your PC as it was.

It is free, with no ads, no account and no statistics, and it is in 12 languages.

## 📥 Install (1 minute)

### ⚡ Option 1: one command

**Windows 10 or 11.** Right-click the Start button, open **Terminal** (or **PowerShell**), paste this line and press <kbd>Enter</kbd>:

```powershell
irm https://raw.githubusercontent.com/qhero256/kernice/main/install.ps1 | iex
```

**Linux or Mac.** Open a terminal, paste this line and press <kbd>Enter</kbd>:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/install.sh | sh
```

The system asks for your permission or your password once. Then look for **Kernice** in your menu. 🎉 The same line, run again,
brings the newest version.

> [!TIP]
> Like to read a script before running it? Open [install.ps1](install.ps1) or [install.sh](install.sh). They download the package
> from this page, check that it is the original one (SHA-256) and install it. They do nothing else.

### 📦 Option 2: download the file

Open [**⬇ Downloads**](../../releases/latest) and take the one for your system:

| Your system | File | How to install it |
|---|---|---|
| 🪟 Windows 10 and 11 | `Kernice-…-setup.exe` | Double-click |
| 🍎 macOS 11 or later | `Kernice-….pkg` | Double-click |
| 🐧 Ubuntu, Linux Mint, Debian | `kernice_…_all.deb` | Double-click, or `sudo apt install ./kernice_*.deb` |
| 🐧 Fedora, AlmaLinux, openSUSE | `kernice-….rpm` | Double-click, or `sudo dnf install ./kernice-*.rpm` |
| 🐧 Arch and any other | `kernice-…-linux.tar.gz` | Unpack it and run `sh install.sh` in its folder |

> [!NOTE]
> **If you download the file, Windows or Mac warns you the first time.** Kernice does not have a paid signature yet, and both systems
> warn about what comes through the browser without one. **With the command of option 1 that warning does not appear:** the file is
> checked for you and Windows only asks its usual question, whether you allow it (it says “unknown publisher”).
>
> To go on with the file you downloaded:
> - **Windows:** *More info* → *Run anyway*.
> - **Mac:** close the notice and go to *System Settings* → *Privacy & Security* → *Open Anyway*.

## 🗑️ Uninstall (as if it had never been there)

First Kernice puts back everything it changed, and then it goes away with everything it brought. One line does it all:

**Windows 10 or 11.** In **Terminal** (or **PowerShell**):

```powershell
irm https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.ps1 | iex
```

**Linux or Mac.** In a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.sh | sh
```

They also work if Kernice is broken and does not open. And there are other ways:

| How | Where |
|---|---|
| **With the mouse**, in any system | In Kernice: *Automatic* → *Go back* → *Uninstall Kernice* |
| **With the mouse**, without opening it | *Settings → Apps* in Windows, or the software centre in Linux |
| **With its own command** | `kernice uninstall` |
| **Remove it and keep the improvements** | `kernice uninstall --keep` |

What you asked for as a finished job stays done: drivers installed, repairs, and programs or files you deleted. Do you want the drivers and
the repairs back as well? Press *Leave my PC as it was* first.

## 🖱️ How to use it

| If you want to… | Go to |
|---|---|
| Make the PC faster | **Home** → *Optimize* |
| Know what is wrong with it | **Home** → pick the problem, or write it in the box at the top: “it restarts by itself” |
| Play with all the power | **Make it faster** → *Games* → *Play* |
| Understand a blue screen | **Repair** → *Failures and blue screens* |
| Remove a program completely | **Clean** → *Uninstall programs* |
| Get back a photo you deleted | **Files** → *Recover deleted files*. Stop using that disk first |
| Undo everything | **Automatic** → *Go back* → *Leave my PC as it was* |

<img src="docs/img/faults-en.png" width="860" alt="A blue screen explained: what it is, what usually causes it, what to do and a button to look for the driver">

The **Guide**, at the bottom of the menu, answers the usual questions.

## ↩️ Go back

<img src="docs/img/back-en.png" width="860" alt="Go back: the list of what Kernice has changed, each with a Return button, and the button that leaves the PC as it was">

Before touching anything, Kernice writes down how it was. In **Automatic → Go back** you return one single thing or all of them. What
is cleaned out when a program is uninstalled is kept for 30 days, in case you miss something.

There are things no program can return, and Kernice says so before doing them: memory already freed, cache already deleted, files
you destroyed on purpose, or a repair that Windows makes to its own files.

## ✨ What is inside

| | Module | What it does |
|---|---|---|
| ⚡ | **Make it faster** | Frees memory without closing anything · what starts with the PC · reading, saving or full power · games · every tweak with its own switch · what Windows brought and nobody asked for |
| 💻 | **My PC** | Temperatures, fans, disks and network, live · battery and how to make it last · which memory and disk it admits and what to buy first · a clock that stays right with a dead battery · whether your SSD is a real one |
| 🔧 | **Repair** | Which part is broken · blue screens and sudden restarts, explained · sound, printer, Bluetooth, camera… · health and repair of disks · drivers, also for old devices · the system like new |
| 🌐 | **Internet and safety** | Why the internet is slow, and how to improve it · speed · who is in your network · internet on or off for each program · viruses, spies and open doors · a safe zone for files you do not trust |
| 🧹 | **Clean** | Space · uninstalling without leftovers · remains of old programs · files that refuse to be deleted |
| 📄 | **Files** | Recover deleted ones · fix broken Word, Excel, photos, music, videos, PDF and ZIP · make them smaller · destroy them for good |
| ⏰ | **Automatic** | Your own rules (“when memory runs low, free it”) · turning off by itself · going back |

<details>
<summary><b>📸 See more screens</b></summary>

<img src="docs/img/state-en.png" width="860" alt="How it is now: processor, memory, temperature, disks and network, live">

<img src="docs/img/apps-en.png" width="860" alt="Uninstall programs: what each one is for and whether you will miss it">

<img src="docs/img/guard-en.png" width="860" alt="Protection: look for viruses, doors open to the network and what is fine">

<img src="docs/img/undelete-en.png" width="860" alt="Recover deleted files: pick the disk and what you are looking for">

<img src="docs/img/auto-en.png" width="860" alt="What it does by itself: rules anyone can read, each with its switch">

The pictures carry example data.
</details>

## 📏 Measured, not promised

These figures come from real runs on GitHub's test machines. Your PC will give others.

| What | Before | After |
|---|---|---|
| **Linux without a desktop, 256 MB of memory:** 20 MB programs open at once, all of them answering | 5 | **12** |
| **The same with 192 MB** | 2 | **7** |
| **The same with 128 MB** | 0 | **2** |
| **With 256 MB and 1 GB of reserve on a slow disk, like the ones that spin** | 12 | **16** |
| **Windows 11 with 16 GB:** memory in use, just after *Optimize* | 3.40 GB | **2.06 GB** |
| **Windows 11 with 4 GB:** memory in use after a restart, nothing open (1788 MB again once everything is put back) | 1785 MB | **1578 MB** |
| **Windows Server 2025 with 16 GB:** just after *Optimize* | 2.81 GB | **1.50 GB** |
| **Ubuntu 24.04 with a 1.5 GB program open:** memory in use | 2.66 GB | **1.99 GB** |

- **Kernice itself takes almost nothing:** 10 to 14 MB while its window is open in Linux, 15 to 23 MB in Windows and 12 to 17 MB in Mac, plus the
  browser that draws the window. When you close it, nothing stays running, except the little icon next to the clock if you want it (4 MB in
  Linux, 9 MB in Windows, 9 to 14 MB in Mac).
- **Going back is quick:** between 3 and 8 seconds to return everything.
- **How it is tested:** on Windows 11, Windows Server 2022 and 2025, macOS 15 (Intel and Apple chips) and six Linux distributions
  (Ubuntu, Debian, Fedora, AlmaLinux, Arch and openSUSE), a program installs Kernice, changes everything, presses *Leave my PC as it
  was*, compares the system with how it was before, and uninstalls. If something does not come back, the test fails. You can see it
  in [Actions](../../actions).

Part of the freed memory fills up again as you use your programs: that is normal, it is what memory is for.

## 🧠 How much memory it all needs

We took memory away from each machine, little by little, with Kernice at its maximum, until something stopped working well. "Working well" means
this: the system starts, eight programs open at once, each one shows its window in under a minute and answers, and none closes by itself.

| System | Everything works from | In use, nothing open | In use, all eight open |
|---|---|---|---|
| Windows 10 | **1.5 GB** | 721 MB | 1243 MB |
| Windows 11 | **1.5 GB** | 1078 MB | 1281 MB |
| Mac with an Apple chip | **2 GB** | 1706 MB | 1738 MB |
| Mac with an Intel chip | **3 GB** | 2188 MB | 2438 MB |
| Linux with a desktop (Debian 13, LXQt) | **384 MB** | 185 MB | 281 MB |
| Debian without a desktop (two 20 MB programs) | **128 MB** | 68 MB | – |

- **In Windows and Mac, Kernice does not lower that minimum:** without it, it is practically the same.
- **In Linux it does, if the PC has no reserve on the disk:** with a desktop, from 1 GB to 384 MB; without one, from 192 to 128 MB. With 1 GB of
  reserve on the disk (an SSD), the one with a desktop gets to 384 MB without Kernice too, and programs open equally fast with it and without it.
- **With 384 MB, that Linux desktop is at its limit:** in 8 of 48 starts its file manager did not open. It happened with Kernice and without it.
- **With 1 GB,** Windows opens everything, but LibreOffice takes over a minute. **With 512 MB** it starts and is hardly any use.
- **For Windows 10 we give no figure of what is saved:** from one start to the next, what it uses changes by itself by up to 500 MB. What can be seen is
  that its services go from 150 to 95 MB.
- **With 50 MB** a Debian of today does not start: below 128 MB, Linux itself runs out of room.

**What each program takes** on its own, just opened, on a 4 GB machine:

| Program | Windows 10 | Windows 11 | Mac with an Apple chip | Mac with an Intel chip | Linux |
|---|---|---|---|---|---|
| Notepad · TextEdit · FeatherPad | 1 MB | 9 MB | 45 MB | 28 MB | 13 MB |
| Calculator | 18 MB | 27 MB | 33 MB | 28 MB | 46 MB |
| Paint · Preview · LXImage | 6 MB | 11 MB | 71 MB | 54 MB | 22 MB |
| Edge · Safari · Chromium | 50 MB | 65 MB | 142 MB | 132 MB | 413 MB |
| Firefox | 228 MB | 241 MB | 697 MB | 536 MB | 478 MB |
| LibreOffice Writer | 104 MB | 114 MB | 85 MB | 80 MB | 185 MB |

It is one measurement for each size, on virtual machines, with a disk as fast as a normal SSD and Windows without internet. In the Macs the memory
is not taken out: it is kept busy, without restarting. Each system counts memory its own way, so compare within a column, not across.

## ✅ What it can do and ❌ what it can't

**⚠️ It can, with limits:**

- **256 MB of memory:** in Linux without a desktop, yes (figures above). Windows 10 and 11 do not run with so little, with any program:
  they need 1.5 GB to work well.
- **Protection:** Kernice does not replace your antivirus. It works with the one your system already has, and adds what that one
  does not look at.
- **Making files smaller:** it depends on what is inside. A folder full of repeated things shrinks a lot; a film or a game that
  is already compressed, hardly at all. Nobody can turn any 3 GB game into 3 MB.
- **Recovering deleted files:** it finds what nothing has been written over. In an SSD, what is deleted is usually lost in minutes.
- **Destroying files:** in an SSD no program can be fully sure, because the disk itself decides where it writes.
- **Safe zone:** the program cannot see your files. If you give it internet, it can reach your home network.
- **Who is in your network:** it says which device it is, not which person. To throw someone out, change the password in the router.
- **Mac:** Apple does not let an app cut the internet of another one, nor work before the system starts. Its memory is
  already well managed: with six apps open, *Free memory* gave back between 0 and 510 MB in our tests.

**❌ It can't, or it won't:**

- Bring a dead pixel or a broken part back to life. It tells you which one it is.
- Repair a disk that is dying. First it asks you to copy your files, because repairing it could finish it off.
- Turn off Windows Update, the antivirus or the firewall to gain speed.
- Restart trial periods or skip licences. That is not legal.

**🧪 Tested on virtual machines with emulated parts, and not yet with real ones:** worn batteries, fake SSDs, disks that are dying, power cuts,
a dead battery on the board, installing drivers and the work done before the system starts.

**🧪 Built in, but not tested yet:** the charge limit of each brand of laptop, stuck pixels, tidying up a disk of the ones that spin, real
Bluetooth, cameras and printers, a commercial game, reinstalling the whole of Windows, and *Smart App Control* in Windows 11. If you try any
of it, tell us in an [*Issue*](../../issues).

## ❓ Questions

<details>
<summary><b>Can it break my PC?</b></summary>

It is built so that it does not: it writes down each change before making it, refuses when something does not add up, does not touch what
Microsoft, Apple or your distribution ask not to touch, and is tested by changing everything and putting it back. Even so, no program
can promise it will never fail. **Keep a copy of what matters to you.**
</details>

<details>
<summary><b>Does it send my data anywhere?</b></summary>

No. There is no account, no ads and no statistics. It uses the internet only for what you ask for or what one of your rules says:

- **Drivers and missing pieces:** Windows Update, the Microsoft catalogue (`catalog.update.microsoft.com`, `download.microsoft.com`), or
  the repositories of your distribution.
- **Speed and connection:** `speed.cloudflare.com`, `proof.ovh.net`, `connectivitycheck.gstatic.com` and well-known sites such as
  Wikipedia, to see whether they answer.
- **The right time:** the clocks of Microsoft, Apple, Google, Cloudflare and `pool.ntp.org`.
- **Requirements of a game:** `store.steampowered.com`.
- **A new version of Kernice:** `api.github.com`, only when you press the button.
</details>

<details>
<summary><b>Why does it open in the browser?</b></summary>

The window is drawn by the browser you already have, so that Kernice does not have to bring one of its own of 200 MB. It is not a website:
it only exists inside your PC (`127.0.0.1`), with a key that changes every time, and nobody can enter from outside.
</details>

<details>
<summary><b>My PC has very little memory and the window is slow</b></summary>

Type `kernice menu` in a terminal: it is the same, with no window. With less than 700 MB of memory it opens like that by itself.
</details>

<details>
<summary><b>Who checked the translations?</b></summary>

English and Spanish are the originals. The other ten languages (Portuguese, French, Italian, German, Russian, Arabic, Hindi, Japanese,
Korean and Chinese) were translated with artificial intelligence and no native speaker has gone through them yet. If something sounds odd,
tell us in an [*Issue*](../../issues): each language is a single file in [`ui/lang`](ui/lang).
</details>

## ⌨️ Command line

Everything in the window can also be done by typing. `kernice help` shows the whole list.

```bash
kernice status              # how this PC is
kernice boost               # optimize everything (--max squeezes it to the maximum)
kernice auto on             # let it look after the PC by itself (off turns it off)
kernice squeeze             # free memory
kernice repair              # see failures and repair
kernice remove <program>    # uninstall it with no leftovers
kernice restore             # leave the PC as it was
```

Add `--yes` so that it does not ask, and `--json` for the answer to be read by another program.

## ❤️ Support Kernice

Kernice is free. If it saved your PC, you can [make a donation](https://www.paypal.com/donate/?hosted_button_id=JKCLBWLEKAQ88)
or give the project a ⭐.

Found a failure? Open an [*Issue*](../../issues). A security problem? Read [SECURITY.md](SECURITY.md) first.

## 📜 License

[GPL-3.0-or-later](LICENSE) with [additional terms](LEGAL.md): you can use it, study it, share it and change it, keeping the credit to
**Qhero** ([qhero.net](https://qhero.net)). No warranty.
