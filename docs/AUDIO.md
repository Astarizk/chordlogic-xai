# Audio: how sound is connected to the website

This guide explains how the guitar sound works, from the MP3 files to the buttons and the fretboard. Use it as the back-end reference when setting up, debugging, or changing audio.

## Files involved

| File | Purpose |
| --- | --- |
| `public/samples/acoustic_guitar_steel/*.mp3` | One MP3 per note (for example `C3.mp3`, `Db3.mp3`, `E4.mp3`) |
| `src/utils/chordAudio.js` | All audio logic: loading, mixing, strumming, events |
| `src/components/ChordPlayer.jsx` | Beginner buttons: Strum down, Strum up, Chuck, Arp, Stop |
| `src/components/Fretboard.jsx` | Lights up strings as they sound, and plays a note on tap |

## Step 1: Store the sound files

- Put the MP3 files in `public/samples/acoustic_guitar_steel/`.
- Vite serves the `public` folder from the site root, so the browser can request them at `/samples/acoustic_guitar_steel/<Name>.mp3`.
- Filenames use flats instead of sharps: `Db`, `Eb`, `Gb`, `Ab`, `Bb`. The `SAMPLE_NAMES` list in `chordAudio.js` maps each semitone to its filename.
- Source and license: Fluid R3 GM soundfont by Frank Wen, via gleitz/midi-js-soundfonts, licensed CC BY 3.0. Credit must stay on the site.

## Step 2: Convert a chord into notes

- Each chord has a `fingers` array with six values, ordered from low E to high e.
  - A number is the fret to press.
  - `-1` means the string is muted.
- `chordNotes()` adds each fret to the open-string MIDI value:
  - `OPEN_STRING_MIDI = [40, 45, 50, 55, 59, 64]` (standard tuning)
- Example: fret 3 on the low E string gives MIDI 43 (G2).

## Step 3: Load and decode the samples

- `loadSample(midi)` fetches the MP3, decodes it with `decodeAudioData`, and caches the result in a `Map`.
- Each file downloads only once per page load.
- If a file is missing or fails, `synthBuffer()` generates a plucked-string sound (Karplus-Strong) instead.
- This fallback is silent. If the sound is wrong, check the browser console for `Sample ... returned 404`.

## Step 4: Create the audio engine on a user click

- `getContext()` creates the `AudioContext` the first time a sound is requested.
- Browsers block audio until the user interacts with the page, so the context is created and resumed inside a click handler.
- Signal chain:
  1. Each note: low-pass filter (brightness depends on the stroke), volume envelope, stereo pan.
  2. Shared dry bus: warmth boost and a softer top end.
  3. Convolution reverb: a short synthetic room, mixed in at a low level.
  4. Compressor and master gain, then the speakers.

## Step 5: Schedule the strum

- `MODES` defines each stroke:
  - `spacing`: delay between strings
  - `jitter`: small random timing variation
  - `level`: volume
- Modes:
  - `strum`: down-strum, low to high
  - `up`: up-strum, high to low, quieter, mostly the top four strings
  - `chuck`: short muted slap with a noise burst
  - `arpeggio`: one note at a time, low to high
- `playChord()` gives each note a start time on the audio clock (`audio.currentTime`). Timing is therefore sample-accurate and does not depend on JavaScript timers.

## Step 6: One voice per string

- `stringVoices` keeps one active note per string.
- Starting a new note on a string damps the previous one, as a finger does on a real guitar.

## Step 7: Connect the buttons

- `ChordPlayer.jsx` imports `playChord`, `stopChord`, and `usePlayback`.
- Each button's `onClick` calls `playChord(chordKey, chord, mode)`. While that chord plays, the button calls `stopChord()` instead.
- `usePlayback()` uses `useSyncExternalStore`, so buttons switch to "Stop" as soon as playback state changes.

## Step 8: Connect the sound to the fretboard

- When a note is scheduled, `emitPluck()` sets a timer for the moment that note actually sounds.
- At that moment it notifies every listener registered with `subscribePlucks()`.
- `Fretboard.jsx` subscribes and highlights the matching string, so visuals stay in step with the audio.
- Tapping a fret calls `playNote()`, which plays one note and sends the same event.

## Step 9: Stop and clean up

- `stopChord()` damps every string, clears pending timers, and sends a stop event so the fretboard clears too.

## Troubleshooting

1. **No sound at all:** Make sure the user has clicked something. Audio is blocked until the first click.
2. **Wrong or thin sound:** Check the console for `returned 404`. A missing MP3 falls back to the synthetic sound.
3. **Fretboard does not light up:** Confirm `Fretboard.jsx` is subscribed through `subscribePlucks()`.
4. **Buttons do not change to Stop:** Confirm `ChordPlayer.jsx` uses `usePlayback()`.

## Cleanup

- `src/components/PlayChordButton.jsx` is still used by `ChordDiagram.jsx` (the mini chord cards). Keep it unless those cards are redesigned to use `ChordPlayer.jsx`.

## Music source and credits

| Item | Details |
| --- | --- |
| Sound | Acoustic Guitar (steel), from the Fluid R3 GM soundfont |
| Creator | Frank Wen |
| Packaged by | Benjamin Gleitzman, [gleitz/midi-js-soundfonts](https://github.com/gleitz/midi-js-soundfonts) |
| License | [Creative Commons Attribution 3.0 (CC BY 3.0)](https://creativecommons.org/licenses/by/3.0/) |
| Files in project | `public/samples/acoustic_guitar_steel/*.mp3` |
| Original location | `https://gleitz.github.io/midi-js-soundfonts/FluidR3_GM/acoustic_guitar_steel-mp3/` |
| Changes made | None. The samples play as they are. |

Required credit line (already shown in the site footer):

> Guitar samples: Fluid R3 GM soundfont by Frank Wen, via gleitz/midi-js-soundfonts, licensed CC BY 3.0.

Notes for publishing:
- CC BY 3.0 allows commercial use and redistribution when the credit is kept.
- The synthetic fallback in `synthBuffer()` is generated in code, so it needs no credit.
- The gleitz repository's own code is MIT licensed. The sample files carry the CC BY 3.0 terms above.
- Keep the credit visible in the deployed app. Removing the footer would break the license condition.

## Adding a new sound

1. Add the MP3 to `public/samples/acoustic_guitar_steel/` with the matching note name.
2. Add its semitone and filename to `SAMPLE_NAMES` if it is not already there.
3. Credit the new source on the site and in the license list.
