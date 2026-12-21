# Elderglass

A VST3 (and standalone) plugin by **Barking Noise Studios** that combines two
ambient pedals in one box, modelled on the Walrus Audio Lore and Fable:

- **Reverse:** reverse delays and reverbs, octave reverbs, dueling pitch delays
- **Granular:** delays feeding granular engines (reverse, octave up/down,
  Grain-Verb, random pitch)

The two pedals can be routed **Reverse → Granular**, **Granular → Reverse**, or
in **Parallel**. In parallel, each pedal sits in its own channel path, and
**Swap** moves the pedals between the left and right paths.

The series routings can run in **Mono** (like the hardware) or **Stereo** (the
default, also in every preset):
- Reverse pedal: a left and a right engine, the right one a decorrelated twin
  (slightly longer delays, different reverb taps and modulation phases).
- Granular pedal: one engine whose grains are placed semi-randomly across the
  stereo field (alternating sides, random distance from the centre).
- Mod runs 90 degrees apart on left and right.

**Width** (mid/side, 0-200 %) sets the stereo width of the output in every
routing.

**Ensemble** (0-100 %, top bar) adds a string-machine pad that follows your
playing, matched to recordings of the Ensemble switch of a Strymon Cloudburst
(100 % = "forte"): 48 semitone bands, each driving a sawtooth oscillator. It
feeds the wet path of the first active pedal (both pedals in parallel), so that
pedal's Mix sets how much of it you hear. As on the Cloudburst, your original playing steps
back in that wet path as you turn up (-12 dB at 100 %); the dry signal is never
touched. Its **Attack** knob (next to it) sets how slowly the pad swells in;
at 12 o'clock (70 ms) the bare pad comes in like the pedal's out of its
reverb, fully left (the default) as fast as it can. **Section** turns the
sawtooths into a string section, as in Elderstrings: towards 100 % two more
players per note join with vibrato and their own slight drift, with body
resonances and a chorus; the pad turns stereo in series. 0 % (the default) is
exactly the pedal. It tends to suit piano at 100 % and guitar at 0 %.
Measurements and remaining differences:
[Measurements/CloudburstEnsemble](Measurements/CloudburstEnsemble/PLAN.md).

**Presets** (menu in the top bar, arrows step through it): Init plus 40
factory presets in four groups: Bright, Bright + Ensemble, Dark and
Dark + Ensemble. A preset sets every control except the face plates, the
freeze look, Glass and held Dive/Rise; MIDI mappings stay. Their output levels
are trimmed to within about a decibel of the dry signal on piano and guitar.
They live in [Presets/Factory.json](Presets/Factory.json) (values in parameter
units; anything left out loads its default) and are built into the plugin.

**Glass** (freeze; the footswitch below "tap · hold both") holds the granular pedal,
the reverse pedal or both (the toggle below it) as an endless pad and fades
their live effect out; the dry signal plays on top. A short press latches, a
long press freezes until you let go. The target can be changed while frozen.
A frozen pedal is glazed over: cracked glass grows in from its edges like
crystals, and its artwork turns into a glass sculpture.

Research notes are in [Docs/](Docs/).

## Download / install

The current Windows build is in [Builds/](Builds/):

- `Builds/Elderglass.vst3`: copy this folder to `C:\Program Files\Common Files\VST3`
- `Builds/Elderglass.exe`: standalone app, runs without a DAW

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Engine shell, routing + swap, bypass/trails, tap tempo, Dive/Rise, tempo sync, Granular pedal (5 programs), UI | done |
| 2 | Reverse pedal (5 programs) | done |
| 3 | Final UI polish, tuning by ear | open |

## Project layout

```
CMakeLists.txt             Fetches JUCE, defines the plugin and test targets
Source/
  PluginProcessor.*        Routing, swap crossfade, latency, state
  PluginEditor.*           WebView editor; one relay per parameter, named by ID
  Parameters.*             Parameter layout (prefix rev_ / gran_), tap tempo
  MidiLearn.*              MIDI CC control and MIDI learn
  Presets.*                Factory presets: reads Presets/Factory.json, loads one
  DSP/
    PedalCore.h            Shared pedal shell: mix, bypass/trails, mod,
                           program fades, Dive/Rise clock, freeze
    Ensemble.h             Ensemble: string-machine pad (48 semitone bands)
    Section.h              Ensemble's string section: body resonances, chorus
    FreezeStage.h          Freeze: holds the wet sound as a seamless pad
    ClockedResampler.h     Runs a pedal on its own clock (Dive/Rise)
    PedalModel.h           Model interface + analog feedback path
    DelayStage.h           Forward / reverse / analog delay "chip"
    GrainStage.h           Granular "chip"
    GranularModel.h        Granular pedal programs
    ReverseModel.h         Reverse pedal programs
    FdnReverb.h            8-line modulated FDN reverb
    PitchShifter.h         Two-head pitch shifter (octaves, intervals)
Presets/Factory.json       Factory presets, embedded into the binary
Tests/DspTest.cpp          Offline DSP checks (stability, latency, transparency)
UI/                        HTML/CSS/JS, embedded into the binary
Resources/icon.png         App icon (drawn by Tools/make_icon.py)
Docs/                      Research notes
Builds/                    Latest Release build (updated by every Release build)
```

## Building (Windows)

```powershell
cmake --preset vs2022
cmake --build --preset vs2022-release
build\Release\ElderglassDspTest.exe     # offline DSP checks
```

The first configure clones JUCE via `FetchContent`, so it is slow once.

A Release build also copies both outputs to [Builds/](Builds/):
- `Builds/Elderglass.vst3`
- `Builds/Elderglass.exe` (fastest way to try it)

The plugin is not copied into the system VST3 folder automatically, because that
needs admin rights. Copy it to `C:\Program Files\Common Files\VST3`, or add a
custom scan folder in your DAW.

## Building (Linux)

Not built or tested yet. The UI runs in WebKitGTK instead of WebView2. Needs
CMake 3.22+, a C++20 compiler and the development packages.

Debian/Ubuntu (22.04 or newer, for WebKitGTK 4.1):

```bash
sudo apt install build-essential cmake pkg-config git \
    libasound2-dev libjack-jackd2-dev libfreetype-dev libfontconfig1-dev \
    libx11-dev libxcomposite-dev libxcursor-dev libxext-dev libxinerama-dev \
    libxrandr-dev libxrender-dev libgtk-3-dev libwebkit2gtk-4.1-dev
```

Arch/CachyOS (with PipeWire, take `pipewire-jack` instead of `jack2`):

```bash
sudo pacman -S --needed base-devel cmake pkgconf git \
    alsa-lib jack2 freetype2 fontconfig \
    libx11 libxcomposite libxcursor libxext libxinerama libxrandr libxrender \
    gtk3 webkit2gtk-4.1
```

Then:

```bash
cmake --preset linux
cmake --build --preset linux-release -j
build-linux/ElderglassDspTest              # offline DSP checks
```

A Release build copies the standalone app to `Builds/Elderglass` and adds the
Linux binary to the shared `Builds/Elderglass.vst3` bundle; copy the bundle to
`~/.vst3`. The installed system also needs the WebKitGTK runtime
(`libwebkit2gtk-4.1`). A binary only runs on systems with the same or a newer
glibc, so build the one committed to `Builds/` on the older system (an Ubuntu
LTS rather than a rolling release like CachyOS).

## Using the pedals

- **Knobs:** drag up/down; Shift for fine control; mouse wheel works too.
- **Tap footswitch:** tap for tempo, hold for Dive/Rise. Pick Dive or Rise with
  the button above it. The LED is blue for Dive and green for Rise.
- **Sync:** follows the DAW tempo with the chosen note value instead of the Time
  knob.
- **Trails:** echoes fade out naturally after bypass.

## MIDI control

Every knob and program selector on the pedals, both pedals' footswitches and
the shared footswitch can be driven by MIDI CC:

1. Click **MIDI Learn** (top right). Learnable controls get a dashed outline.
2. Click a control (it blinks), then move a knob or press a switch on your
   MIDI controller. The control shows its CC number.
3. Right-click a control to clear its mapping. Click **MIDI Learn** again or
   press Esc to finish.

- A CC drives one control; learning it again moves it to the new control.
- **Footswitches** want a momentary CC (127 on press, 0 on release). Bypass
  toggles on every press. Tap: a short press taps the tempo, holding it longer
  than 350 ms is Dive/Rise until you let go, just like clicking the footswitch.
- **Time** while **Sync** is on picks the note value (1/16 … 1/1) instead.
- The mappings are saved with the plugin state (the DAW session, or the
  standalone app's settings).
- In the standalone app, enable your controller under
  *Options → Audio/MIDI Settings*. In a DAW, route a MIDI track to Elderglass.

## Reverse program II: new and old model

Program II is matched to measurements of the real pedal
(`Measurements/LoreP2/PLAN.md`). The button next to the program list switches to
the model from before and back (parameter "Program II Old Model", automatable).
The Time knob covers 33-495 ms in the new model and 40-2000 ms in the old one. The
old model is also quieter, by about 6 dB on changing notes.

## Memory

At 48 kHz the DSP buffers take about 1.78 M floats (7.1 MB) per plugin instance:
561 k for the granular pedal, 1.22 M for the reverse pedal. All sizes scale with
the host sample rate (twice as much at 96 kHz).

It used to be 3.13 M floats (12.5 MB). These changes, found while porting the
granular pedal to an FPGA, removed 43 % without changing the sound: each buffer is
only as large as the code can actually read, or is shared by stages that never run
at the same time. A program change resets the model (`PedalCore::updateFades` calls
`model->reset()`), so a shared buffer never carries audio from one program into
another.

| # | Where | Change | Saved at 48 kHz |
|---|---|---|---|
| 1 | `FreezeStage.h` | the history is as long as the loop (2 s) plus 8 samples instead of 4 s: grains never read further back | 384 k floats, 1.54 MB (both pedals) |
| 2 | `ReverseModel.h` | `windowA` (program 4 only) uses the memory of `delayA` (programs 1, 2, 3, 5) | 384 k floats, 1.54 MB (both channels) |
| 3 | `ReverseModel.h` | `windowB` (program 1 only) uses the memory of `delayB` (program 5 only) | 384 k floats, 1.54 MB (both channels) |
| 4 | `GranularModel.h` | `grainA` (program 4 only) uses the memory of `delayA` (programs 1, 2, 3, 5) | 173 k floats, 0.69 MB |
| 5 | `ReverseModel.h`, `FdnReverb.h` | `reverbA` / `reverbB` are prepared for size 2.2 instead of 2.5, the largest any program sets (program 4). The delay lines now leave room for the full modulation swing (2x `modDepthMs`); before, only the spare size hid that this was missing | 28 k floats, 0.11 MB |
| | | **Total** | **1.35 M floats, 5.4 MB (43 %)** |

Only the memory is shared (`CircularBuffer::shareStorageOf`); every stage keeps its
own size, write position and smoothing. The output was compared before and after at
44.1, 48 and 96 kHz and is bit-identical, across random program changes, freeze,
Dive/Rise, bypass and stereo, and in reverse program 4 at maximum Time.

Not done: `pitchA` / `pitchB` (program 5 only) could share with `shiftA` / `shiftB`
(programs 2-4), but that would save only 16 k floats (0.06 MB).

Not a memory saving, but CPU: the right `ReverseChannel` always runs, also at
Stereo 0, so its tails are ready when stereo is switched on. That is deliberate
and costs about half of the reverse pedal's CPU in mono use.

## License

Elderglass is licensed under the GNU General Public License v3.0; see
[LICENSE](LICENSE). It builds on JUCE (AGPLv3) and the Steinberg ASIO SDK (used
under its GPLv3 option).
