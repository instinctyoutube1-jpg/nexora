# Nexora - safe core (v1.0.0)

A small assistant on your own Windows PC. You type a command, a model turns it into a plan, and the program runs it locally.

**This build is deliberately smaller than the one before it.** Work on your machine's files and programs is switched off, and what remains is the part that was verified: chat, translation, Italian voices and the word notebook, timers, lessons, and role settings. It is not a flag you can flip: the code for the closed paths is not in this build, and a closed tool refuses by itself with a plain Arabic line that says the feature is not ready.

## What works

- **Chat**: the local browser UI, the terminal, and the Telegram bot.
- **Translation**: Arabic / Italian / English, with the option to hear an Italian result.
- **Italian voice**: speak any word or sentence, list the voices, try a voice, and save the chosen one.
- **Italian notebook**: save a word, its meaning in Egyptian Arabic, verb conjugation, and review.
- **Timers**: they survive a restart.
- **Lessons**: save a rule from your correction, and list what is saved.
- **Role and routing edits from chat**, with no restart.
- **Screenshot** (asks first), saved under `nexora_files/screenshots`. Only the newest 20 are kept, and any shot older than an hour is deleted; your own images in that folder are never touched.
- **Summarising a public web page**: you give it a link, it asks you on the device first, then reads the page and summarises it in Egyptian Arabic. `http` and `https` only: a `file://` link to a file on your machine, or a local address such as `localhost` or `192.168.x.x`, is refused before any connection, and a page that redirects to a local address is stopped at the redirect.
- **Listing files inside the `nexora_files` folder** (read-only listing).

**A known limit in page summarising:** the check resolves the site's address (DNS) and vets it before the page opens, and then the fetch resolves the name again. If someone sends you a link and the site's name changes its answer between the check and the fetch, the page that gets read can actually be on a local address. What that reaches is local web services running on your machine, not files from your machine, because this build does not read files. Closing that gap properly needs a design change (pinning the connection to the address that was checked) and is not done yet. It also takes you opening a link someone sent you and approving it.

## What is off, and why

| Feature | Why |
| --- | --- |
| Reading, writing, searching and explaining files; creating projects | The write-approval layer is being rebuilt; this build does not read or write your files. |
| **The engineer** (fixing programs on the machine) | **Paused until it is rebuilt.** It touches files and programs outside the Nexora folder, and there is no single guard that covers it in this build. Its entry is closed in the roles list. |
| Running terminal commands, opening programs, power commands | They act on the whole machine, not on the Nexora folder, and cannot be guarded. |
| Downloads: YouTube, music, books, PDF conversion, and the **downloader role** | They write outside the program folder. The downloader role is paused too. |
| Reading PDF files | It takes a path anywhere on the machine. |
| Backups and restores, Downloads sorting, folder watching | They touch folders outside the program folder. |
| Updating from inside the program | There is no self-update. **Updates are manual only.** |
| The Drive inbox (lesson, config or release import) | No Drive in this build. |
| The outbox ("ask Sara") | Not part of this build. |
| Installing Python libraries from inside the program | No installs from inside the program. If a library is missing, the program prints its name and the command `pip install -r requirements.txt`, and you install it in a terminal. |
| Approving anything from Telegram | The approval buttons are removed. Anything that needs approval is confirmed on the machine only, and Telegram says so plainly. |

## One guard, and declared arguments

Every remaining tool passes one guard before it runs:

- **Any path** that resolves outside the `nexora_files` folder is refused with an Arabic line and the tool does nothing. The boundary is `nexora_files`, not the whole program folder.
- **Any argument the tool does not declare** is refused before execution, and the refusal names the arguments it does take. This is what stops something like `url` from reaching a tool that never asked for it.

A tool that could not be guarded was disabled rather than left open. The 5.10 layers that were closed (inbox, updater, outbox, engineer, downloader, PDF, backups, Downloads sorting, power, folder watching) are **deleted from the program folder itself**, not merely unwired from the run path.

This is checked by a test for every remaining tool, and a test for every closed tool that it is absent from the registry and refuses when called. The suite runs from the unpacked ZIP.

## Approval

- Approving a step takes a whole word: `y`, `yes`, `نعم`, `تمام`, `أيوه` or `ايوه`. Anything longer is treated as a no.
- In the browser UI the approval must be a real `true` or `false` from the button. The string `"false"` is not an approval.

## Updates are manual

1. Close Nexora.
2. Unpack the new ZIP into its own new folder.
3. Run it from there.

The old folder stays untouched if you want to go back. There is no update from chat and nothing updates itself.

## Network and data

- The UI is local and the server listens on `127.0.0.1` only, but **model replies need a provider over the network**, and **the text being spoken is sent** to a speech service (Microsoft Edge TTS, falling back to Google gTTS).
- If you use page summarising, **the page text is sent to the provider** so it can be summarised. Only public pages are read (http/https), and no file from your machine is sent.
- The build runs from empty data. Your keys live in `.env`, and there is no automatic migration from an older install.
- Files the program writes are kept inside `nexora_files`.

## Tests

The suite runs from the unpacked ZIP, including one test per closed tool and one guard test per remaining tool.
