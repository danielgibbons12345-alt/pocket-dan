# SOP Builder

A standalone app that turns equipment manuals and task videos into Standard Operating Procedures.

- **Sources:** PDF, Word (.docx), text, pasted notes, and video recordings of the task.
- **Writers:** on-device browser AI (Edge/Chrome), a Copilot copy-and-paste hand-off, a built-in offline writer, or an optional Gemini API key (needed for automatic video analysis and scanned documents).
- **Video editor:** cut a recording into steps, caption them, change speed, mute, and export a training video. Frames become the pictures in the SOP.
- **Export:** Word (.docx) with pictures, knowledge check, training sign-off and revision history; print / PDF; plain text; a `.sop.json` project file to move work between devices.

Everything is stored in the browser on the device. Nothing is sent anywhere unless you choose the Gemini writer.

## Using it

- **Hosted:** open `sop/` on the site (GitHub Pages).
- **Work laptop, no install:** copy the single file `SOP-Builder.html` to the laptop and double-click it. It opens in Edge or Chrome and works without internet.

## Rebuilding the single file

After editing `index.html`, run `node sop/build-portable.mjs` to regenerate `SOP-Builder.html`.
