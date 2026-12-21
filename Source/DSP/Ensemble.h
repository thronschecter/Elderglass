#pragma once

#include "DspUtils.h"
#include "Section.h"

//==============================================================================
// Ensemble: a string-machine pad that follows the input, modelled on recordings
// of a Strymon Cloudburst (Measurements/CloudburstEnsemble/PLAN.md, section 7).
//
// 48 band-pass filters, one per semitone from F2 to E6, each drive their own
// sawtooth oscillator with the level and the frequency of what the band holds.
// No pitch detection, so chords work; the oscillators run free, so a note's
// neighbouring bands beat slowly against it.
//
// Section (setSection) turns the pedal's sawtooths into a string section:
// two more players per note with vibrato and drift, body resonances and a
// chorus. Taken over from Elderstrings; at 0 the sound is exactly the pedal's.
//==============================================================================
struct EnsembleTuning
{
    // Measured: 12 bands per octave, centred on the notes of A = 440 Hz.
    static constexpr int numBands = 48;
    static constexpr int lowestNote = 41; // MIDI, F2

    // Pole bandwidth relative to the centre. Sets how well neighbouring
    // semitones are separated and, with it, how fast a note speaks.
    static constexpr float bandwidth = 0.028f;

    // A band's neighbours play its note slightly out of tune.
    static constexpr float detuneCents = 5.0f;

    // Level of the sawtooth's partials (1/n) at 100 %, relative to a quiet
    // input note. Fitted to test tones and a piano piece at once: within about
    // 1 dB of the pedal up to 1.4 kHz, 2-3 dB too strong above 2 kHz.
    static constexpr float sawGain = 1.75f;

    // All bands together are turned down by 1 / (1 + level / this), so
    // chords and hard attacks hardly make the pad louder.
    static constexpr float compression = 0.16f;
    static constexpr float compressionAttackMs = 2.0f, compressionReleaseMs = 150.0f;

    // The pedal's reverb is darker than ours (Tone at noon: -10 dB at 4 kHz,
    // -30 dB at 10 kHz). This low-pass makes up the difference to reverse
    // program II, so the pad sounds as dark as from the pedal.
    static constexpr float lowpassHz = 3200.0f;

    // Knob 0..1 -> level of the pad. 100 % = "forte"; the pedal's two
    // recorded settings differ in level only.
    static float knobGain(float amount) noexcept { return amount * amount; }

    // Attack (Ensemble::setAttackMs) at which the bare strings swell in like
    // the pedal's strings coming out of its reverb.
    static constexpr float pedalAttackMs = 70.0f;

    // Knob 0..1 -> level of the original signal going into the wet path.
    // Measured on "forte": 0.25 (-12 dB). In between evenly in dB; 0 % = 1.
    static float originalGain(float amount) noexcept { return std::pow(0.25f, amount); }
};

class Ensemble
{
public:
    void prepare(float newSampleRate)
    {
        sampleRate = newSampleRate;
        for (int b = 0; b < numBands; ++b)
        {
            const float hz = 440.0f * std::pow(2.0f, (static_cast<float>(EnsembleTuning::lowestNote + b) - 69.0f) / 12.0f);
            centre[b] = hz / sampleRate;
            const float radius = std::exp(-dsp::twoPi * EnsembleTuning::bandwidth * centre[b]);
            poleRe[b] = radius * std::cos(dsp::twoPi * centre[b]);
            poleIm[b] = radius * std::sin(dsp::twoPi * centre[b]);
            inputGain[b] = 1.0f - radius;
            turnAngle[b] = dsp::twoPi * centre[b] * static_cast<float>(controlInterval);
            turnCos[b] = std::cos(turnAngle[b]);
            turnSin[b] = std::sin(turnAngle[b]);
            // pi / 2: the first partial of a sawtooth from -1 to 1 is 2 / pi.
            // 2: half of a real signal's amplitude sits at negative frequencies.
            bandGain[b] = 2.0f * 0.5f * dsp::pi * EnsembleTuning::sawGain;
            // Every player has their own vibrato speed, 5 to 6.4 Hz.
            for (int v = 0; v < numVoices; ++v)
            {
                const float spread = 0.618034f * static_cast<float>(b * numVoices + v);
                vibratoStep[v][b] = (5.0f + 1.4f * (spread - std::floor(spread))) * static_cast<float>(controlInterval) / sampleRate;
            }
        }
        peakAttack  = 1.0f - std::exp(-1.0f / (0.001f * EnsembleTuning::compressionAttackMs * sampleRate));
        peakRelease = 1.0f - std::exp(-1.0f / (0.001f * EnsembleTuning::compressionReleaseMs * sampleRate));
        for (auto* f : { &lowpassLeft, &lowpassRight })
        {
            f->prepare(sampleRate);
            f->setParams(EnsembleTuning::lowpassHz, 0.707f);
        }
        attack = attackMs <= 0.0f ? 1.0f : 1.0f - std::exp(-static_cast<float>(controlInterval) / (0.001f * attackMs * sampleRate));
        smoothing = 1.0f - std::exp(-static_cast<float>(controlInterval) / (0.005f * sampleRate));
        vibratoRise = 1.0f - std::exp(-static_cast<float>(controlInterval) / (0.35f * sampleRate));
        driftStep = std::sqrt(static_cast<float>(controlInterval) / sampleRate);
        driftLeak = std::exp(-static_cast<float>(controlInterval) / (0.8f * sampleRate));
        bodyLeft.prepare(sampleRate);
        bodyRight.prepare(sampleRate);
        chorus.prepare(sampleRate);
        reset();
    }

    // How slowly the strings swell in: the time constant of each band's rise,
    // 0 = as fast as the band filters allow. See EnsembleTuning::pedalAttackMs.
    void setAttackMs(float ms) noexcept
    {
        if (ms == attackMs)
            return;
        attackMs = ms;
        attack = ms <= 0.0f ? 1.0f : 1.0f - std::exp(-static_cast<float>(controlInterval) / (0.001f * ms * sampleRate));
    }

    // Section, 0..1, already smoothed: 0 is the pedal, two sawtooths per note.
    // Towards 1 two more players join, all three with vibrato and their own
    // drift, then body resonances and a chorus. Without `separate` the extra
    // players sit left and right, so the pad turns stereo; with it each side
    // hears both.
    void setSection(float s) noexcept { section = std::clamp(s, 0.0f, 1.0f); }

    void reset() noexcept
    {
        left.reset(centre);
        right.reset(centre);
        lowpassLeft.reset();
        lowpassRight.reset();
        bodyLeft.reset();
        bodyRight.reset();
        chorus.reset();
        rightRunning = false;
        idle = true;
    }

    // amount 0..1, already smoothed. At exactly 0 the output is exactly 0 and
    // nothing is computed. With `separate` off only the left input is used and,
    // at Section 0, both outputs are the same.
    StereoSample process(StereoSample in, float amount, bool separate) noexcept
    {
        if (amount <= 0.0f)
        {
            if (! idle)
                reset();
            return {};
        }
        idle = false;

        if (separate && ! rightRunning)
        {
            right = left; // until now both sides were the same signal
            lowpassRight = lowpassLeft;
        }
        rightRunning = separate;

        const float gain = EnsembleTuning::knobGain(amount);
        if (section <= 0.0f)
        {
            const float l = gain * lowpassLeft.lowpass(tick(left, in.l, false));
            if (separate)
                return { l, gain * lowpassRight.lowpass(tick(right, in.r, false)) };
            lowpassRight = lowpassLeft; // ready for Section
            return { l, l };
        }

        // Same power at any Section: the first player gives way.
        const float main = gain / std::sqrt(1.0f + section * section), side = section * main;
        StereoSample pad;
        if (separate)
        {
            const float l = tick(left, in.l, true), lSide = 0.7071f * (left.sideA + left.sideB);
            const float r = tick(right, in.r, true), rSide = 0.7071f * (right.sideA + right.sideB);
            pad = { main * l + side * lSide, main * r + side * rSide };
        }
        else
        {
            // Each side hears mostly one of the extra players.
            const float m = tick(left, in.l, true);
            pad = { main * m + side * (0.92f * left.sideA + 0.38f * left.sideB),
                    main * m + side * (0.38f * left.sideA + 0.92f * left.sideB) };
        }
        pad = { lowpassLeft.lowpass(pad.l), lowpassRight.lowpass(pad.r) };

        pad.l += section * (bodyLeft.process(pad.l) - pad.l);
        pad.r += section * (bodyRight.process(pad.r) - pad.r);
        const auto wide = chorus.process(pad);
        // The chorus loses a little where its taps meet the direct sound;
        // measured on chords in Elderstrings: 1.9 dB at full Section.
        const float makeUp = 1.0f + 0.25f * section;
        return { makeUp * (pad.l + 0.8f * section * (wide.l - pad.l)),
                 makeUp * (pad.r + 0.8f * section * (wide.r - pad.r)) };
    }

private:
    static constexpr int numBands = EnsembleTuning::numBands;
    static constexpr int controlInterval = 16; // samples between level / pitch updates
    static constexpr int numVoices = 3;        // players per note at full Section

    struct Channel
    {
        float re1[numBands], im1[numBands], re2[numBands], im2[numBands], re3[numBands], im3[numBands];
        float lastRe[numBands], lastIm[numBands]; // stage 3 at the last control update
        float turnRe[numBands], turnIm[numBands]; // smoothed rotation between updates
        float phase[numBands], step[numBands];    // oscillators, in cycles
        float level[numBands], levelStep[numBands];
        float swell[numBands]; // level target after the attack
        float peak; // input level for the compression
        int counter;

        // Section: what the players actually play, the two extra players'
        // oscillators, vibrato phases and depth, and slow drift in cents.
        float play[numVoices][numBands], extraPhase[2][numBands];
        float vibrato[numVoices][numBands], vibratoDepth[numBands], drift[2][numBands];
        float sideA, sideB; // the extra players' output of the last tick
        dsp::Random random { 0x5EC7105u };

        void reset(const float* centre) noexcept
        {
            for (auto* a : { re1, im1, re2, im2, re3, im3, lastRe, lastIm, turnRe, turnIm, level, levelStep, swell })
                std::fill(a, a + numBands, 0.0f);
            for (int b = 0; b < numBands; ++b)
            {
                // Scattered start phases, or all bands would start with a click.
                const float p = 0.618034f * static_cast<float>(b);
                phase[b] = p - std::floor(p);
                step[b] = centre[b];
            }
            peak = 0.0f;
            counter = 0;
            for (int b = 0; b < numBands; ++b)
            {
                for (int v = 0; v < numVoices; ++v)
                {
                    play[v][b] = centre[b];
                    const float p = 0.381966f * static_cast<float>(b + 17 * v);
                    vibrato[v][b] = p - std::floor(p);
                }
                for (int v = 0; v < 2; ++v)
                {
                    const float p = 0.7548777f * static_cast<float>(b + 29 * v + 1);
                    extraPhase[v][b] = p - std::floor(p);
                    drift[v][b] = 0.0f;
                }
                vibratoDepth[b] = 0.0f;
            }
            sideA = sideB = 0.0f;
            random = dsp::Random(0x5EC7105u);
        }
    };

    // Plain loops over arrays, so the compiler can vectorise them.
    float tick(Channel& c, float x, bool players) noexcept
    {
        for (int b = 0; b < numBands; ++b)
        {
            // Three equal complex one-pole stages.
            const float pr = poleRe[b], pi = poleIm[b], g = inputGain[b];
            const float r1 = pr * c.re1[b] - pi * c.im1[b] + g * x;
            const float i1 = pr * c.im1[b] + pi * c.re1[b];
            const float r2 = pr * c.re2[b] - pi * c.im2[b] + g * r1;
            const float i2 = pr * c.im2[b] + pi * c.re2[b] + g * i1;
            const float r3 = pr * c.re3[b] - pi * c.im3[b] + g * r2;
            const float i3 = pr * c.im3[b] + pi * c.re3[b] + g * i2;
            c.re1[b] = r1; c.im1[b] = i1;
            c.re2[b] = r2; c.im2[b] = i2;
            c.re3[b] = r3; c.im3[b] = i3;
        }

        const float size = std::abs(x);
        c.peak += (size > c.peak ? peakAttack : peakRelease) * (size - c.peak);

        if (--c.counter <= 0)
        {
            c.counter = controlInterval;
            update(c);
            if (players)
                updatePlayers(c);
        }

        float out[numBands];
        for (int b = 0; b < numBands; ++b)
        {
            c.level[b] += c.levelStep[b];
            const float dt = players ? c.play[0][b] : c.step[b];
            float p = c.phase[b] + dt;
            p = p >= 1.0f ? p - 1.0f : p;
            c.phase[b] = p;

            // Sawtooth, its jump rounded off over two samples against
            // aliasing (polyBLEP).
            const float after  = std::max(0.0f, 1.0f - p / dt);
            const float before = std::max(0.0f, 1.0f - (1.0f - p) / dt);
            out[b] = c.level[b] * (2.0f * p - 1.0f + after * after - before * before);
        }

        float y = 0.0f;
        for (float v : out)
            y += v;

        if (players)
        {
            float extra[2][numBands];
            for (int v = 0; v < 2; ++v)
                for (int b = 0; b < numBands; ++b)
                {
                    const float dt = c.play[v + 1][b];
                    float p = c.extraPhase[v][b] + dt;
                    p = p >= 1.0f ? p - 1.0f : p;
                    c.extraPhase[v][b] = p;
                    const float after  = std::max(0.0f, 1.0f - p / dt);
                    const float before = std::max(0.0f, 1.0f - (1.0f - p) / dt);
                    extra[v][b] = c.level[b] * (2.0f * p - 1.0f + after * after - before * before);
                }
            c.sideA = c.sideB = 0.0f;
            for (int b = 0; b < numBands; ++b)
            {
                c.sideA += extra[0][b];
                c.sideB += extra[1][b];
            }
        }
        return y;
    }

    // Section: pitch of every player, at the control rate.
    void updatePlayers(Channel& c) noexcept
    {
        constexpr float centsToRatio = 0.00057779f;
        const float depth = section * maxVibratoCents, spread = section * spreadCents;
        for (int b = 0; b < numBands; ++b)
        {
            // Players start a note plain and lean into the vibrato after it
            // has sounded a moment; a silent band starts over.
            c.vibratoDepth[b] = c.swell[b] > 0.0f ? c.vibratoDepth[b] + vibratoRise * (1.0f - c.vibratoDepth[b]) : 0.0f;
            const float vib = depth * c.vibratoDepth[b];
            for (int v = 0; v < numVoices; ++v)
            {
                float ph = c.vibrato[v][b] + vibratoStep[v][b];
                ph = ph >= 1.0f ? ph - 1.0f : ph;
                c.vibrato[v][b] = ph;
            }
            c.play[0][b] = c.step[b] * (1.0f + vib * centsToRatio * std::sin(dsp::twoPi * c.vibrato[0][b]));
            for (int v = 0; v < 2; ++v)
            {
                float& d = c.drift[v][b];
                d = d * driftLeak + section * driftCents * driftStep * c.random.nextBipolar();
                const float cents = (v == 0 ? -spread : spread) + d + vib * std::sin(dsp::twoPi * c.vibrato[v + 1][b]);
                c.play[v + 1][b] = c.step[b] * (1.0f + cents * centsToRatio);
            }
        }
    }

    // Level and frequency of every band, for its oscillator.
    void update(Channel& c) noexcept
    {
        // Sum of all bands' levels. While they are still building up after a
        // hard attack, the input peak counts instead.
        float total = 0.0f;
        for (int b = 0; b < numBands; ++b)
            total += 2.0f * std::sqrt(c.re3[b] * c.re3[b] + c.im3[b] * c.im3[b]);
        const float compressed = 1.0f / (1.0f + std::max(total, 1.3f * c.peak) / EnsembleTuning::compression);
        for (int b = 0; b < numBands; ++b)
        {
            const float re = c.re3[b], im = c.im3[b];

            // How far the band has turned since the last update, minus what
            // its centre frequency turns in that time: the note's offset from
            // the centre. Averaged with the band's power as weight.
            const float cr = turnCos[b], ci = turnSin[b];
            const float dr = re * c.lastRe[b] + im * c.lastIm[b];
            const float di = im * c.lastRe[b] - re * c.lastIm[b];
            c.turnRe[b] += smoothing * (dr * cr + di * ci - c.turnRe[b]);
            c.turnIm[b] += smoothing * (di * cr - dr * ci - c.turnIm[b]);
            c.lastRe[b] = re;
            c.lastIm[b] = im;

            const float power = re * re + im * im;
            float target = 0.0f;
            if (power > 1.0e-14f)
            {
                const float offset = std::atan2(c.turnIm[b], c.turnRe[b]) / turnAngle[b]; // relative to the centre
                const float semitones = std::clamp(offset / 0.0595f, -2.0f, 2.0f);
                const float sign = (b & 1) != 0 ? 1.0f : -1.0f;
                const float detune = sign * EnsembleTuning::detuneCents * std::min(1.0f, std::abs(semitones)) * 0.00057779f;
                c.step[b] = centre[b] * (1.0f + std::clamp(offset, -0.12f, 0.12f)) * (1.0f + detune);

                target = bandGain[b] * compressed * std::sqrt(power);
            }
            // Attack: a band only rises towards its level, it falls at once.
            c.swell[b] = target > c.swell[b] ? c.swell[b] + attack * (target - c.swell[b]) : target;
            c.levelStep[b] = (c.swell[b] - c.level[b]) / static_cast<float>(controlInterval);
        }
    }

    float centre[numBands] {}; // cycles per sample
    float poleRe[numBands] {}, poleIm[numBands] {}, inputGain[numBands] {}, bandGain[numBands] {};
    float turnAngle[numBands] {}, turnCos[numBands] {}, turnSin[numBands] {}; // centre's rotation per update
    float smoothing = 1.0f, peakAttack = 1.0f, peakRelease = 1.0f;
    float sampleRate = 44100.0f, attackMs = 0.0f, attack = 1.0f;

    // Section: vibrato up to +-14 cents, the extra players 7 cents flat and
    // sharp, plus a slow drift of a few cents.
    static constexpr float maxVibratoCents = 14.0f, spreadCents = 7.0f, driftCents = 9.0f;
    float section = 0.0f, vibratoRise = 1.0f, driftStep = 0.0f, driftLeak = 1.0f;
    float vibratoStep[numVoices][numBands] {};

    Channel left {}, right {};
    dsp::Svf lowpassLeft, lowpassRight;
    Body bodyLeft, bodyRight;
    Chorus chorus;
    bool rightRunning = false;
    bool idle = true;
};
