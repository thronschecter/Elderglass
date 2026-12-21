#pragma once

#include "DspUtils.h"

//==============================================================================
// What turns the pedal's sawtooths into a string section, after Ensemble's
// players (Ensemble::setSection): the resonances of a wooden body and the
// width of many players. Both fade in with Section, at 0 the sound passes
// unchanged.
//==============================================================================

// Peaking equaliser (RBJ cookbook biquad).
class Peak
{
public:
    void set(float hz, float q, float gainDb, float sampleRate) noexcept
    {
        const float a = std::pow(10.0f, gainDb / 40.0f);
        const float w = dsp::twoPi * std::min(hz, 0.45f * sampleRate) / sampleRate;
        const float alpha = std::sin(w) / (2.0f * q), c = std::cos(w);
        const float a0 = 1.0f + alpha / a;
        b0 = (1.0f + alpha * a) / a0;
        b1 = -2.0f * c / a0;
        b2 = (1.0f - alpha * a) / a0;
        a1 = b1;
        a2 = (1.0f - alpha / a) / a0;
    }

    float process(float x) noexcept
    {
        const float y = b0 * x + z1;
        z1 = b1 * x - a1 * y + z2;
        z2 = b2 * x - a2 * y;
        return y;
    }

    void reset() noexcept { z1 = z2 = 0.0f; }

private:
    float b0 = 1.0f, b1 = 0.0f, b2 = 0.0f, a1 = 0.0f, a2 = 0.0f, z1 = 0.0f, z2 = 0.0f;
};

// Body resonances, roughly those of violin, viola and cello together: the air
// and first wood modes around 280 and 520 Hz, a dip near 1.3 kHz and the
// bridge's presence around 2.8 kHz. Values from the general literature on
// string instruments, not measured here.
class Body
{
public:
    void prepare(float sampleRate) noexcept
    {
        peaks[0].set(280.0f, 1.8f, 4.0f, sampleRate);
        peaks[1].set(520.0f, 2.2f, 3.0f, sampleRate);
        peaks[2].set(1300.0f, 1.0f, -3.5f, sampleRate);
        peaks[3].set(2800.0f, 1.3f, 3.5f, sampleRate);
        reset();
    }

    void reset() noexcept
    {
        for (auto& p : peaks)
            p.reset();
    }

    float process(float x) noexcept
    {
        for (auto& p : peaks)
            x = p.process(x);
        return x * 0.8f; // about the level the peaks add on a sawtooth
    }

private:
    Peak peaks[4];
};

// String-machine ensemble: three short delays per side, each swept by a slow
// and a fast LFO (0.6 and 6 Hz) a third of a cycle apart, so the sound seems
// to come from many players at once. Left hears the first two phases, right
// the last two: they share one, so the sides stay related.
class Chorus
{
public:
    void prepare(float newSampleRate)
    {
        sampleRate = newSampleRate;
        for (auto& side : lines)
            for (auto& l : side)
                l.allocate(static_cast<int>(0.02f * sampleRate) + 8);
        slow.prepare(sampleRate);
        fast.prepare(sampleRate);
        slow.setRate(0.6f);
        fast.setRate(6.1f);
        reset();
    }

    void reset()
    {
        for (auto& side : lines)
            for (auto& l : side)
                l.clear();
        slow.reset(0.0f);
        fast.reset(0.37f);
    }

    StereoSample process(StereoSample in) noexcept
    {
        const float s = slow.process(), sq = slow.processQuadrature();
        const float f = fast.process(), fq = fast.processQuadrature();
        // Three phases a third of a cycle apart, from sine and cosine.
        const float slowPh[3] = { s, -0.5f * s + 0.8660254f * sq, -0.5f * s - 0.8660254f * sq };
        const float fastPh[3] = { f, -0.5f * f + 0.8660254f * fq, -0.5f * f - 0.8660254f * fq };

        StereoSample out;
        float* side[2] = { &out.l, &out.r };
        const float input[2] = { in.l, in.r };
        for (int c = 0; c < 2; ++c)
        {
            float taps[2];
            for (int i = 0; i < 2; ++i)
            {
                lines[c][i].push(input[c]);
                const int k = c + i;
                const float ms = 8.0f + 2.5f * slowPh[k] + 0.35f * fastPh[k];
                taps[i] = lines[c][i].read(ms * 0.001f * sampleRate);
            }
            *side[c] = gainPerTap * (taps[0] + taps[1]);
        }
        return out;
    }

private:
    float sampleRate = 44100.0f;
    static constexpr float gainPerTap = 0.72f;
    dsp::CircularBuffer lines[2][2];
    dsp::Lfo slow, fast;
};
