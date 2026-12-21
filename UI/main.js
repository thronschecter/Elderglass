import { getSliderState, getToggleState, getComboBoxState, getNativeFunction } from "./juce/index.js";
import { mountArt } from "./art.js";
import { mountGlass } from "./glass.js";
import { mountFrost } from "./frost.js";
import ART from "./art-data.js";

// Every processor parameter has a relay named after its parameter ID (see
// PluginEditor.cpp), so the UI binds by ID: "<prefix><name>" per pedal.
const PEDALS = [
    {
        prefix: "rev_",
        name: "Reverse",
        cssClass: "pedal--rev",
        // Background figure (art-data.js); the tree glows in two stages.
        art: { figure: "tree", stages: true },
        hints: [
            "Reverse delay into reverse reverb. X: how reversed the trails are (left least, right fully).",
            "Reverse delay into octave-up reverb. Regen: shimmer. X: reverb decay.",
            "Reverse delay into octave-down reverb. Regen: lower octave. X: reverb decay. Tone adds grit.",
            "Reverse reverb into forward reverb. Feedback: octave down. Regen: octave up. X: decay. Time: stretch.",
            "Two dueling pitch delays. X: order of the 4th / 5th / octave steps.",
        ],
        // Knob tooltips: a string applies to every program, an array has one
        // entry per program (I..V).
        tips: {
            feedback: [
                "Repeats of the reverse delay.",
                "Repeats of the reverse delay.",
                "Repeats of the reverse delay.",
                "Adds an octave-down layer to the reverse reverb and feeds it back into it.",
                "Repeats of the upward pitch delay. Every repeat climbs another interval (sequencer).",
            ],
            regen: [
                "Feeds the reverse reverb back into the delay.",
                "Shimmer: feeds the reverb back into itself an octave up.",
                "Feeds the reverb back into itself an octave down.",
                "Adds an octave-up layer from the forward reverb and feeds it back.",
                "Repeats of the downward pitch delay, fed back to the start.",
            ],
            mod: "Pitch modulation depth on the wet signal. The speed is set with Mod Rate.",
            mix: "Dry / wet balance: left fully dry, right fully wet.",
            x: [
                "How reversed the delay is: left plays forward, right fully reversed.",
                "Reverb decay, from 0.8 s (left) to 20 s (right).",
                "Reverb decay, from 0.8 s (left) to 20 s (right).",
                "Decay of the forward reverb, from 0.8 s (left) to 20 s (right).",
                "Interval order: which of 4th / 5th / octave the first delay shifts up (↑) and the second shifts down (↓). Far right: octave up and octave down.",
            ],
            time: [
                "Delay time. Also sets the length of the reverse-reverb swell.",
                "Delay time of the reverse delay.",
                "Delay time of the reverse delay.",
                "Stretch: size of both reverbs and length of the reverse swell.",
                "Time of both pitch delays. Long times act like a sequencer, short times like a harmonizer.",
            ],
            tone: [
                "Band-pass on the output and the feedback loops: sweeps from dark to bright.",
                "Reverb low-pass: darkens the reverb, the shimmer and the loops.",
                "Low-pass in front of the distortion: lower is darker and murkier.",
                "Reverb low-pass: darkens both reverbs and the loops.",
                "Band-pass on the output and the feedback loops: tames the high pitch steps.",
            ],
            modRate: "Speed of the Mod pitch modulation (on the hardware: hold bypass and turn Mod).",
        },
    },
    {
        prefix: "gran_",
        name: "Granular",
        cssClass: "pedal--gran",
        art: { figure: "raven", stages: true },
        hints: [
            "Reverse delay into reverse grains. X: grain size (left long, right choppy). Time: delay and grain buffer.",
            "Forward delay into octave-up grains (double speed). X: grain size. Time: delay and grain buffer.",
            "Warm analog-style delay into octave-down grains (half speed). X: grain size. Time: delay and grain buffer.",
            "Multi-tap granular into multi-tap granular: Grain-Verb. X: grain size. Time: time-stretch.",
            "Delay into grains of random pitch and direction. X: grain size and pitch-change rate.",
        ],
        tips: {
            feedback: [
                "Repeats of the reverse delay.",
                "Repeats of the forward delay.",
                "Repeats of the analog-style delay.",
                "Feedback of the first multi-tap grain stage.",
                "Repeats of the forward delay.",
            ],
            regen: [
                "Feeds the reversed grains back into the delay: grains of grains.",
                "Feeds the octave-up grains back into the delay: climbing shimmer.",
                "Feeds the octave-down grains back into the delay: falling, pulsing lows.",
                "Feeds the second grain-verb back into the first: denser clouds.",
                "Feeds the random grains back into the delay: more chaos with every pass.",
            ],
            mod: "Pitch modulation depth on the wet signal. The speed is set with Mod Rate.",
            mix: "Dry / wet balance: left fully dry, right fully wet.",
            x: [
                "Grain size: left long and smooth, right short and choppy.",
                "Grain size: left long and smooth, right short and choppy.",
                "Grain size: left long and smooth, right short and choppy.",
                "Grain size: left long and smooth (reverb-like), right short and fluttery.",
                "Grain size, and with it how often the random pitch and direction change.",
            ],
            time: [
                "Delay time and the length of the buffer the grains are taken from.",
                "Delay time and the length of the buffer the grains are taken from.",
                "Delay time and the length of the buffer the grains are taken from.",
                "Stretch: how slowly both grain stages scan their buffers and how far apart the taps sit.",
                "Delay time and the length of the buffer the grains are taken from.",
            ],
            tone: "Resonant low-pass on the output and loops. The top quarter also adds a high-pass into the loops for glassy repeats.",
            modRate: "Speed of the Mod pitch modulation (on the hardware: hold bypass and turn Mod).",
        },
    },
];

const tapNative = getNativeFunction("tap");
const HOLD_MS = 350;

// ---------------------------------------------------------------------------
// Tooltip: one shared element, shown after a short hover, hidden while a
// knob is dragged. The text is fetched on show, so it follows the program.
// ---------------------------------------------------------------------------
const tooltip = document.createElement("div");
tooltip.className = "tooltip";
tooltip.innerHTML = `<div class="tooltip__title"></div><div class="tooltip__text"></div>`;
document.body.appendChild(tooltip);

function attachTooltip(el, getTip) {
    let timer = null;
    const hide = () => {
        clearTimeout(timer);
        tooltip.classList.remove("is-visible");
    };
    const show = () => {
        const tip = getTip();
        if (!tip) return;
        tooltip.querySelector(".tooltip__title").textContent = tip.title;
        tooltip.querySelector(".tooltip__text").textContent = tip.text;
        tooltip.classList.add("is-visible");

        // Below the knob, kept inside the window; above it if there's no room.
        const r = el.getBoundingClientRect();
        const t = tooltip.getBoundingClientRect();
        let left = r.left + r.width / 2 - t.width / 2;
        left = Math.max(8, Math.min(window.innerWidth - t.width - 8, left));
        let top = r.bottom + 6;
        if (top + t.height > window.innerHeight - 8) top = r.top - t.height - 6;
        tooltip.style.left = `${left}px`;
        tooltip.style.top = `${top}px`;
    };
    el.addEventListener("pointerenter", () => {
        clearTimeout(timer);
        timer = setTimeout(show, 450);
    });
    el.addEventListener("pointerleave", hide);
    el.addEventListener("pointerdown", hide);
    el.addEventListener("wheel", hide, { passive: true });
}

// ---------------------------------------------------------------------------
// Knobs
// ---------------------------------------------------------------------------
const ANGLE = 135;

function polar(cx, cy, r, deg) {
    const a = ((deg - 90) * Math.PI) / 180;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
}

function arcPath(cx, cy, r, from, to) {
    const [x1, y1] = polar(cx, cy, r, from);
    const [x2, y2] = polar(cx, cy, r, to);
    const large = to - from > 180 ? 1 : 0;
    return `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2}`;
}

function formatValue(paramId, v) {
    if (paramId.endsWith("time") || paramId === "ensembleAttack") return v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`;
    if (paramId.endsWith("modRate")) return `${v.toFixed(2)} Hz`;
    if (paramId === "output") return `${v >= 0 ? "+" : ""}${v.toFixed(1)} dB`;
    if (paramId === "width") return `${Math.round(v)}%`;
    return `${Math.round(v)}%`;
}

function createKnob(el, paramId, { format } = {}) {
    const state = getSliderState(paramId);
    el.innerHTML = `
        <svg viewBox="0 0 60 60">
            <path class="knob__track" d="${arcPath(30, 30, 26, -ANGLE, ANGLE)}"></path>
            <path class="knob__arc"></path>
            <circle class="knob__body" cx="30" cy="30" r="20"></circle>
            <line class="knob__tick" x1="30" y1="30" x2="30" y2="14"></line>
        </svg>
        <span class="knob__label"></span>
        <span class="knob__value"></span>`;

    const arc = el.querySelector(".knob__arc");
    const tick = el.querySelector(".knob__tick");
    const label = el.querySelector(".knob__label");
    const value = el.querySelector(".knob__value");
    label.textContent = el.dataset.label;

    const fmt = format ?? ((v) => formatValue(paramId, v));
    const refresh = () => {
        const n = state.getNormalisedValue();
        const deg = -ANGLE + n * 2 * ANGLE;
        arc.setAttribute("d", n > 0.001 ? arcPath(30, 30, 26, -ANGLE, deg) : "");
        tick.setAttribute("transform", `rotate(${deg} 30 30)`);
        value.textContent = fmt(state.getScaledValue());
    };

    let startY = 0;
    let startValue = 0;
    el.addEventListener("pointerdown", (e) => {
        el.setPointerCapture(e.pointerId);
        el.classList.add("is-dragging");
        startY = e.clientY;
        startValue = state.getNormalisedValue();
        state.sliderDragStarted();
    });
    el.addEventListener("pointermove", (e) => {
        if (!el.hasPointerCapture(e.pointerId)) return;
        const sensitivity = e.shiftKey ? 0.0008 : 0.005;
        const n = Math.min(1, Math.max(0, startValue + (startY - e.clientY) * sensitivity));
        state.setNormalisedValue(n);
        refresh();
    });
    const end = (e) => {
        if (!el.hasPointerCapture(e.pointerId)) return;
        el.releasePointerCapture(e.pointerId);
        el.classList.remove("is-dragging");
        state.sliderDragEnded();
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
    el.addEventListener("wheel", (e) => {
        e.preventDefault();
        const step = (e.shiftKey ? 0.002 : 0.02) * (e.deltaY < 0 ? 1 : -1);
        state.sliderDragStarted();
        state.setNormalisedValue(Math.min(1, Math.max(0, state.getNormalisedValue() + step)));
        state.sliderDragEnded();
        refresh();
    }, { passive: false });

    state.valueChangedEvent.addListener(refresh);
    state.propertiesChangedEvent.addListener(refresh);
    refresh();
    return { state, refresh, setLabel: (t) => (label.textContent = t) };
}

// ---------------------------------------------------------------------------
// Tap footswitch: a short press is a tap (reported on release, with the time
// since the press so the tempo uses the press moment); holding it longer
// than HOLD_MS is Dive/Rise for as long as it is held.
// ---------------------------------------------------------------------------
function bindTapSwitch(button, { onTap, onHold }) {
    let pressedAt = 0;
    let holdTimer = null;
    let holding = false;
    button.addEventListener("pointerdown", (e) => {
        button.setPointerCapture(e.pointerId);
        button.classList.add("is-down");
        pressedAt = performance.now();
        holding = false;
        holdTimer = setTimeout(() => {
            holding = true;
            onHold(true);
        }, HOLD_MS);
    });
    const release = () => {
        if (!button.classList.contains("is-down")) return;
        button.classList.remove("is-down");
        clearTimeout(holdTimer);
        if (holding) onHold(false);
        else onTap(performance.now() - pressedAt);
        holding = false;
    };
    button.addEventListener("pointerup", release);
    button.addEventListener("pointercancel", release);
}

// Per-pedal state the shared footswitch needs (filled by buildPedal).
const pedalControls = {};

// ---------------------------------------------------------------------------
// Small binders
// ---------------------------------------------------------------------------
function bindToggle(button, paramId, onChange) {
    const state = getToggleState(paramId);
    const refresh = () => {
        button.setAttribute("aria-pressed", String(state.getValue()));
        onChange?.(state.getValue());
    };
    button.addEventListener("click", () => state.setValue(!state.getValue()));
    state.valueChangedEvent.addListener(refresh);
    refresh();
    return state;
}

function bindSelect(select, paramId, onChange) {
    const state = getComboBoxState(paramId);
    const fill = () => {
        const choices = state.properties.choices ?? [];
        if (select.options.length !== choices.length) {
            select.innerHTML = "";
            choices.forEach((c, i) => select.add(new Option(c, String(i))));
        }
        select.value = String(state.getChoiceIndex());
        onChange?.(state.getChoiceIndex());
    };
    select.addEventListener("change", () => state.setChoiceIndex(parseInt(select.value, 10)));
    state.valueChangedEvent.addListener(fill);
    state.propertiesChangedEvent.addListener(fill);
    fill();
    return state;
}

// ---------------------------------------------------------------------------
// Pedals
// ---------------------------------------------------------------------------
const rack = document.getElementById("rack");
const template = document.getElementById("pedalTemplate");
const panels = {};

function buildPedal(def) {
    const panel = template.content.firstElementChild.cloneNode(true);
    panel.classList.add(def.cssClass);
    panel.querySelector(".pedal__name").textContent = def.name;
    rack.appendChild(panel);
    panels[def.prefix] = panel;

    const p = (suffix) => def.prefix + suffix;
    // MIDI learn targets (see MidiLearn.h): knobs are named by parameter ID.
    panel.querySelectorAll("[data-midi-suffix]").forEach((el) => (el.dataset.midi = p(el.dataset.midiSuffix)));
    mountArt(panel, ART[def.art.figure], getSliderState(p("mix")), { stages: def.art.stages });
    // Both looks for a frozen pedal; the body class shows one (see the snowflake).
    mountGlass(panel);
    mountFrost(panel);
    const knobs = {};

    // Tempo sync: Time knob shows the division while synced.
    const divisionSelect = panel.querySelector(".division");
    const divisionState = bindSelect(divisionSelect, p("division"), () => knobs.time?.refresh());
    let synced = false;
    let program = 0;
    let oldModel = false; // reverse program II as it was before it was measured
    // Reverse program II has its own Time range, see octaveUpTimeMs() in ReverseModel.h.
    const timeMs = () => {
        const state = getSliderState(p("time"));
        return def.prefix === "rev_" && program === 1 && !oldModel ? 33 + 462 * state.getNormalisedValue() : state.getScaledValue();
    };
    const timeText = () =>
        synced ? `♩ ${divisionState.properties.choices?.[divisionState.getChoiceIndex()] ?? ""}` : formatValue("time", timeMs());
    bindToggle(panel.querySelector('[data-toggle="sync"]'), p("sync"), (on) => {
        synced = on;
        divisionSelect.disabled = !on;
        knobs.time?.refresh();
    });

    const xText = (v) => {
        // Matches the interval orders in ReverseModel.h (program V).
        if (def.prefix !== "rev_" || program !== 4) return formatValue("x", v);
        const orders = [["4th", "5th"], ["4th", "oct"], ["5th", "4th"], ["5th", "oct"], ["oct", "4th"], ["oct", "5th"], ["oct", "oct"]];
        const [up, down] = orders[Math.min(orders.length - 1, Math.floor((v / 100) * orders.length))];
        return `↑${up} ↓${down}`;
    };

    panel.querySelectorAll(".knob[data-suffix]").forEach((el) => {
        const suffix = el.dataset.suffix;
        el.dataset.midi = p(suffix);
        knobs[suffix] = createKnob(el, p(suffix), {
            format: suffix === "time" ? timeText : suffix === "x" ? xText : undefined,
        });
        attachTooltip(el, () => {
            const tip = def.tips[suffix];
            const text = Array.isArray(tip) ? tip[program] : tip;
            return text ? { title: el.querySelector(".knob__label").textContent, text } : null;
        });
    });

    // Program select + per-program hint and knob naming.
    const hint = panel.querySelector(".pedal__hint");
    const modelButton = panel.querySelector(".program-model");
    const updateProgramLabels = () => {
        modelButton.hidden = def.prefix !== "rev_" || program !== 1;
        hint.textContent = def.hints[program] ?? "";
        knobs.time.setLabel(program === 3 ? "Stretch" : "Time");
        knobs.x.refresh();
        knobs.time.refresh();
    };
    bindSelect(panel.querySelector(".program"), p("program"), (i) => {
        program = i;
        updateProgramLabels();
    });
    if (def.prefix === "rev_") {
        bindToggle(modelButton, p("oldOctaveUp"), (old) => {
            oldModel = old;
            modelButton.textContent = old ? "Old model" : "New model";
            knobs.time.refresh();
        });
        attachTooltip(modelButton, () => ({
            title: "program II model",
            text: "New: matched to measurements of the real pedal. Old: as before. "
                + "The Time knob keeps its position, but covers 33-495 ms (new) or 40-2000 ms (old).",
        }));
    }

    bindToggle(panel.querySelector('[data-toggle="trails"]'), p("trails"));

    // Dive / Rise direction (hardware: bypass + tap together).
    const warpDirButton = panel.querySelector("[data-warpdir]");
    const warpDirState = getComboBoxState(p("warpDir"));
    const tapLed = panel.querySelector(".led--tap");
    const refreshWarpDir = () => {
        const rise = warpDirState.getChoiceIndex() === 1;
        warpDirButton.textContent = rise ? "Rise ↑" : "Dive ↓";
        tapLed.classList.toggle("is-rise", rise);
        tapLed.classList.toggle("is-dive", !rise);
    };
    warpDirButton.addEventListener("click", () => warpDirState.setChoiceIndex(warpDirState.getChoiceIndex() === 1 ? 0 : 1));
    warpDirState.valueChangedEvent.addListener(refreshWarpDir);
    refreshWarpDir();

    // Bypass footswitch + LED.
    const enabledState = getToggleState(p("enabled"));
    const bypassLed = panel.querySelector(".led--bypass");
    const refreshEnabled = () => {
        const on = enabledState.getValue();
        bypassLed.classList.toggle("is-on", on);
        panel.classList.toggle("is-bypassed", !on);
    };
    panel.querySelector('[data-stomp="bypass"]').addEventListener("click", () => enabledState.setValue(!enabledState.getValue()));
    enabledState.valueChangedEvent.addListener(refreshEnabled);
    refreshEnabled();

    // Tap footswitch: short press = tap tempo, hold = Dive/Rise while held.
    const warpState = getToggleState(p("warp"));
    bindTapSwitch(panel.querySelector('[data-stomp="tap"]'), {
        onTap: (pressAgeMs) => tapNative(def.prefix, pressAgeMs),
        onHold: (held) => warpState.setValue(held),
    });
    pedalControls[def.prefix] = { warpState, timeState: knobs.time.state, timeMs, isSynced: () => synced };

    // Tap LED blinks at the Time knob's rate (steady while synced: the host
    // tempo isn't visible to the page).
    let blinkStart = performance.now();
    knobs.time.state.valueChangedEvent.addListener(() => (blinkStart = performance.now()));
    const blink = () => {
        const periodMs = timeMs();
        const phase = ((performance.now() - blinkStart) % periodMs) / periodMs;
        // Lit while Dive/Rise is held, from this footswitch or the shared one.
        tapLed.classList.toggle("is-on", synced || warpState.getValue() || phase < 0.18);
        requestAnimationFrame(blink);
    };
    requestAnimationFrame(blink);
}

PEDALS.forEach(buildPedal);

// ---------------------------------------------------------------------------
// Shared footswitch: taps both pedals' tempo, holds Dive/Rise on both (each
// in its own Dive/Rise direction).
// ---------------------------------------------------------------------------
const masterTap = document.getElementById("masterTap");
const masterLed = document.getElementById("masterTapLed");
let masterHeld = false;
bindTapSwitch(masterTap, {
    onTap: (pressAgeMs) => PEDALS.forEach((def) => tapNative(def.prefix, pressAgeMs)),
    onHold: (held) => {
        masterHeld = held;
        Object.values(pedalControls).forEach((c) => c.warpState.setValue(held));
    },
});
// Blinks at the tempo while both pedals share it (e.g. after tapping here).
let masterBlinkStart = performance.now();
Object.values(pedalControls).forEach((c) =>
    c.timeState.valueChangedEvent.addListener(() => (masterBlinkStart = performance.now())));
const masterBlink = () => {
    const controls = Object.values(pedalControls);
    const times = controls.map((c) => c.timeMs());
    const shared = controls.every((c) => !c.isSynced()) && Math.abs(times[0] - times[1]) < 1.5;
    const phase = ((performance.now() - masterBlinkStart) % times[0]) / times[0];
    // Held here, or on both pedals at once (e.g. by MIDI).
    const bothHeld = controls.every((c) => c.warpState.getValue());
    masterLed.classList.toggle("is-on", masterHeld || bothHeld || (shared && phase < 0.18));
    requestAnimationFrame(masterBlink);
};
requestAnimationFrame(masterBlink);
attachTooltip(masterTap, () => ({
    title: "tap · hold both",
    text: "Tap: sets the tempo of both pedals. Hold: Dive/Rise on both pedals, each in its own direction. "
        + "The LED blinks while both pedals share the same time.",
}));

// ---------------------------------------------------------------------------
// Freeze footswitch (labelled "glass", after the plugin): freezes on the press (so it catches that moment); a
// short press latches, a press held past HOLD_MS is momentary and unfreezes
// on release. Pressing it while frozen unfreezes. The toggle below picks the
// pedals (FreezeTarget in Parameters.h: 0 Granular, 1 Both, 2 Reverse).
// Both are plain parameters, so changing the target while frozen only
// releases one pedal and/or freezes the other (each fades on its own).
// ---------------------------------------------------------------------------
const FREEZE_TARGET = { gran_: 0, both: 1, rev_: 2 };
const freezeState = getToggleState("freeze");
const freezeTargetState = getComboBoxState("freezeTarget");
const freezeButton = document.getElementById("freezeButton");
const freezeLed = document.getElementById("freezeLed");
const freezeTargetButtons = [...document.querySelectorAll("#freezeTarget button")];
{
    let pressedAt = 0;
    let froze = false;
    freezeButton.addEventListener("pointerdown", (e) => {
        freezeButton.setPointerCapture(e.pointerId);
        freezeButton.classList.add("is-down");
        pressedAt = performance.now();
        froze = !freezeState.getValue();
        freezeState.setValue(froze);
    });
    const release = () => {
        if (!freezeButton.classList.contains("is-down")) return;
        freezeButton.classList.remove("is-down");
        if (froze && performance.now() - pressedAt >= HOLD_MS) freezeState.setValue(false);
        froze = false;
    };
    freezeButton.addEventListener("pointerup", release);
    freezeButton.addEventListener("pointercancel", release);
}

function refreshFreeze() {
    const frozen = freezeState.getValue();
    const target = freezeTargetState.getChoiceIndex();
    freezeLed.classList.toggle("is-on", frozen);
    freezeTargetButtons.forEach((b) =>
        b.setAttribute("aria-pressed", String(parseInt(b.dataset.freezeTarget, 10) === target)));
    for (const def of PEDALS) {
        const applies = target === FREEZE_TARGET.both || target === FREEZE_TARGET[def.prefix];
        panels[def.prefix].classList.toggle("is-frozen", frozen && applies);
    }
}

freezeTargetButtons.forEach((b) =>
    b.addEventListener("click", () => freezeTargetState.setChoiceIndex(parseInt(b.dataset.freezeTarget, 10))));
freezeState.valueChangedEvent.addListener(refreshFreeze);
freezeTargetState.valueChangedEvent.addListener(refreshFreeze);
freezeTargetState.propertiesChangedEvent.addListener(refreshFreeze);
attachTooltip(freezeButton, () => ({
    title: "glass",
    text: "Freezes the effect into glass: holds the sound of the chosen pedals as an endless pad and fades their live effect out; "
        + "the dry signal plays on top. Short press: freeze on / off. Hold: freezes until you let go.",
}));
attachTooltip(document.getElementById("freezeTarget"), () => ({
    title: "glass applies to",
    text: "Which pedals the Glass footswitch freezes: one of them or both. Can be changed while frozen.",
}));

// ---------------------------------------------------------------------------
// Routing: the panels are laid out in signal order. Series shows the first
// pedal on the left; parallel shows the pedal in the left path on the left.
// ---------------------------------------------------------------------------
const routingState = getComboBoxState("routing");
const swapState = getToggleState("swap");
const swapButton = document.getElementById("swapButton");
const stereoState = getToggleState("stereo");
const stereoButton = document.getElementById("stereoButton");
const flow = document.getElementById("routingFlow");
const routingButtons = [...document.querySelectorAll("#routingButtons button")];

function refreshRouting() {
    const routing = routingState.getChoiceIndex();
    const swapped = swapState.getValue();
    routingButtons.forEach((b) => b.setAttribute("aria-pressed", String(parseInt(b.dataset.routing, 10) === routing)));
    swapButton.setAttribute("aria-pressed", String(swapped));
    // Only the button that applies to the current routing is shown: Swap in
    // parallel, Stereo in series (parallel is stereo by design, one pedal per side).
    swapButton.hidden = routing !== 2;
    stereoButton.setAttribute("aria-pressed", String(stereoState.getValue()));
    stereoButton.hidden = routing === 2;
    stereoButton.textContent = stereoState.getValue() ? "Stereo" : "Mono";

    const granFirst = routing === 1 || (routing === 2 && swapped);
    panels["rev_"].style.order = granFirst ? 3 : 1;
    panels["gran_"].style.order = granFirst ? 1 : 3;
    document.getElementById("routing").style.order = 2;

    // Freeze toggle: the outer buttons name the pedals on that side.
    const sides = granFirst ? ["gran_", "rev_"] : ["rev_", "gran_"];
    freezeTargetButtons.filter((b) => b.dataset.freezeSide).forEach((b) => {
        const prefix = sides[b.dataset.freezeSide === "left" ? 0 : 1];
        b.dataset.freezeTarget = String(FREEZE_TARGET[prefix]);
        b.textContent = prefix === "rev_" ? "Rev" : "Gran";
    });
    refreshFreeze();

    if (routing === 2) {
        flow.innerHTML = swapped ? "L ← Granular<br>Reverse → R" : "L ← Reverse<br>Granular → R";
    } else {
        flow.innerHTML = routing === 0 ? "Reverse<br>↓<br>Granular" : "Granular<br>↓<br>Reverse";
    }
}

routingButtons.forEach((b) => b.addEventListener("click", () => routingState.setChoiceIndex(parseInt(b.dataset.routing, 10))));
swapButton.addEventListener("click", () => swapState.setValue(!swapState.getValue()));
routingState.valueChangedEvent.addListener(refreshRouting);
routingState.propertiesChangedEvent.addListener(refreshRouting);
swapState.valueChangedEvent.addListener(refreshRouting);
stereoButton.addEventListener("click", () => stereoState.setValue(!stereoState.getValue()));
stereoState.valueChangedEvent.addListener(refreshRouting);
refreshRouting();

// Face plates: the pedals' own colours or matte black.
const faceplateState = getToggleState("faceplate");
const faceplateButton = document.getElementById("faceplateButton");
const refreshFaceplate = () => {
    const black = faceplateState.getValue();
    document.body.classList.toggle("faceplate-black", black);
    faceplateButton.setAttribute("aria-pressed", String(black));
};
faceplateButton.addEventListener("click", () => faceplateState.setValue(!faceplateState.getValue()));

// Hidden snowflake (bottom right corner): a frozen pedal frosts over and
// turns to ice instead of glazing over with cracked glass.
const freezeLookState = getToggleState("freezeLook");
const snowflake = document.getElementById("snowflake");
const refreshFreezeLook = () => {
    const frost = freezeLookState.getValue();
    document.body.classList.toggle("look-frost", frost);
    snowflake.setAttribute("aria-pressed", String(frost));
};
snowflake.addEventListener("click", () => freezeLookState.setValue(!freezeLookState.getValue()));
freezeLookState.valueChangedEvent.addListener(refreshFreezeLook);
refreshFreezeLook();
faceplateState.valueChangedEvent.addListener(refreshFaceplate);
refreshFaceplate();

// ---------------------------------------------------------------------------
// Presets: the menu lists Init and the factory presets by category; the
// arrows step through them in menu order. Loading happens in the processor
// (it sets every parameter), the knobs follow through their relays.
// ---------------------------------------------------------------------------
const presetsNative = getNativeFunction("presets");
const loadPresetNative = getNativeFunction("loadPreset");
const presetSelect = document.getElementById("presetSelect");
let presetOrder = [];

function showPreset(name) {
    const match = [...presetSelect.options].find((o) => o.value !== "" && o.textContent === name);
    let unnamed = presetSelect.querySelector('option[value=""]');
    if (match) {
        presetSelect.value = match.value;
        unnamed?.remove();
        return;
    }
    // A session saved before presets existed: no name to show.
    if (!unnamed) {
        unnamed = new Option("Preset", "");
        unnamed.disabled = true;
        unnamed.hidden = true;
        presetSelect.prepend(unnamed);
    }
    presetSelect.value = "";
}

async function loadPreset(index) {
    showPreset(await loadPresetNative(index));
}

presetsNative().then((list) => {
    presetSelect.append(new Option("Init", "-1"));
    presetOrder = [-1];
    for (const category of list.categories) {
        const group = document.createElement("optgroup");
        group.label = category.name;
        for (const preset of category.presets) {
            group.append(new Option(preset.name, String(preset.index)));
            presetOrder.push(preset.index);
        }
        presetSelect.append(group);
    }
    showPreset(list.current);
});

presetSelect.addEventListener("change", () => loadPreset(Number(presetSelect.value)));
const stepPreset = (direction) => {
    if (presetOrder.length === 0) return;
    const at = presetSelect.value === "" ? -1 : presetOrder.indexOf(Number(presetSelect.value));
    const next = at < 0 ? 0 : (at + direction + presetOrder.length) % presetOrder.length;
    loadPreset(presetOrder[next]);
};
document.getElementById("presetPrev").addEventListener("click", () => stepPreset(-1));
document.getElementById("presetNext").addEventListener("click", () => stepPreset(1));
attachTooltip(presetSelect, () => ({
    title: "Presets",
    text: "Factory presets, sorted into bright and dark, with and without the Ensemble strings. "
        + "Loading one sets every control; the face plates and your MIDI mappings stay.",
}));

const outputKnob = document.querySelector('[data-param="output"]');
createKnob(outputKnob, "output");
attachTooltip(outputKnob, () => ({ title: "Output", text: "Overall output level of the plugin." }));

const ensembleKnob = document.querySelector('[data-param="ensemble"]');
createKnob(ensembleKnob, "ensemble");
attachTooltip(ensembleKnob, () => ({
    title: "Ensemble",
    text: "Adds a string-machine pad that follows the notes and chords you play. "
        + "It feeds the effect of the first active pedal (both in parallel), so it follows that pedal's Mix. "
        + "Turning it up also lowers your original playing inside that effect. "
        + "The dry signal stays clean.",
}));

const ensembleAttackKnob = document.querySelector('[data-param="ensembleAttack"]');
createKnob(ensembleAttackKnob, "ensembleAttack");
attachTooltip(ensembleAttackKnob, () => ({
    title: "Ensemble Attack",
    text: "How slowly the Ensemble pad swells in. Fully left as fast as it can. "
        + "At 12 o'clock (70 ms) the bare pad comes in like the Cloudburst's out of its reverb; "
        + "the pedals' own reverbs soften it further. Right: slow swells.",
}));

const ensembleSectionKnob = document.querySelector('[data-param="ensembleSection"]');
createKnob(ensembleSectionKnob, "ensembleSection");
attachTooltip(ensembleSectionKnob, () => ({
    title: "Ensemble Section",
    text: "Turns the string machine into a string section. 0 %: the Cloudburst's sawtooths. "
        + "Towards 100 % two more players join with vibrato and their own slight drift, "
        + "with the resonances of a wooden body and a chorus. Suits piano; for guitar 0 % often sounds better.",
}));

const duckKnob = document.querySelector('[data-param="duck"]');
createKnob(duckKnob, "duck");
attachTooltip(duckKnob, () => ({
    title: "Duck",
    text: "Turns the effect down while you play and lets it swell back in the gaps. "
        + "0 % off, 100 % effect fully muted while playing. The dry signal is never ducked.",
}));

const duckSensKnob = document.querySelector('[data-param="duckSens"]');
createKnob(duckSensKnob, "duckSens");
attachTooltip(duckSensKnob, () => ({
    title: "Duck Sensitivity",
    text: "How quietly you can play and still duck the effect. Low: only hard playing ducks. "
        + "High: even soft notes duck.",
}));

const widthKnob = document.querySelector('[data-param="width"]');
createKnob(widthKnob, "width");
attachTooltip(widthKnob, () => ({
    title: "Width",
    text: "Stereo width of the output (mid/side): 0 % mono, 100 % natural, 200 % extra wide. "
        + "With a mono guitar only the effect gets wider; the dry signal stays centred.",
}));
attachTooltip(faceplateButton, () => ({
    title: "Matte black",
    text: "Switches both pedals between their own colours and matte black face plates.",
}));
attachTooltip(stereoButton, () => ({
    title: "Stereo",
    text: "Mono: like the hardware. Stereo: the reverse pedal runs a left and a right engine, the granular pedal places its grains across the stereo field.",
}));

// ---------------------------------------------------------------------------
// MIDI learn. In learn mode, clicking a control (any [data-midi] element)
// arms it; the next MIDI CC is mapped to it. Clicking it again disarms it,
// right-clicking clears its mapping. The mappings live in the processor
// (MidiLearn), which reports every change with a "midiMap" event.
// ---------------------------------------------------------------------------
const midiLearnNative = getNativeFunction("midiLearn");
const midiClearNative = getNativeFunction("midiClear");
const midiMapNative = getNativeFunction("midiMap");
const midiLearnButton = document.getElementById("midiLearnButton");
let learnMode = false;
let armed = "";
let midiMap = {};

function renderMidi() {
    document.body.classList.toggle("is-midi-learning", learnMode);
    midiLearnButton.setAttribute("aria-pressed", String(learnMode));
    document.querySelectorAll("[data-midi]").forEach((el) => {
        let badge = el.querySelector(":scope > .midi-badge");
        if (!badge) {
            badge = document.createElement("span");
            badge.className = "midi-badge";
            el.appendChild(badge);
        }
        const m = midiMap[el.dataset.midi];
        badge.textContent = m ? `CC ${m.cc}${m.channel !== 1 ? ` ch ${m.channel}` : ""}` : "";
        el.classList.toggle("is-midi-mapped", Boolean(m));
        el.classList.toggle("is-midi-armed", el.dataset.midi === armed);
    });
}

function applyMidiState(state) {
    midiMap = state?.map ?? {};
    armed = state?.learning ?? "";
    renderMidi();
}

function setLearnMode(on) {
    learnMode = on;
    if (!on && armed) midiLearnNative("");
    armed = "";
    tooltip.classList.remove("is-visible");
    renderMidi();
}

// Capture phase: while learning, the controls themselves don't react.
const learnIntercept = (e) => {
    if (!learnMode) return;
    const el = e.target.closest?.("[data-midi]");
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.type !== "pointerdown") return;

    const target = el.dataset.midi;
    if (e.button === 2) {
        midiClearNative(target);
        return;
    }
    armed = armed === target ? "" : target;
    midiLearnNative(armed);
    renderMidi();
};
["pointerdown", "pointerup", "mousedown", "mouseup", "click", "dblclick", "wheel", "contextmenu"].forEach((type) =>
    window.addEventListener(type, learnIntercept, { capture: true, passive: false }));
window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && learnMode) setLearnMode(false);
});

midiLearnButton.addEventListener("click", () => setLearnMode(!learnMode));
window.__JUCE__.backend.addEventListener("midiMap", applyMidiState);
midiMapNative().then(applyMidiState);
attachTooltip(midiLearnButton, () => (learnMode ? null : {
    title: "MIDI Learn",
    text: "Map MIDI CCs to the pedals' knobs, program selectors and footswitches. "
        + "Footswitches want momentary CCs (127 on press, 0 on release): a short press taps, a long press holds Dive/Rise; "
        + "on Glass a short press toggles, a long press freezes until the release. "
        + "While Sync is on, the Time CC picks the note value.",
}));
